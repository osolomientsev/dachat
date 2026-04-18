"""Test 5: 1000-member room — 100 active WebSocket users receive 10 messages."""

import asyncio
import json
import sys
import os
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from utils import new_session, register, logout, create_public_room, join_room, post_message, open_ws, percentile

_TOTAL_USERS = 1000
_ACTIVE_WS = 100
_MSG_COUNT = 10
_BATCH = 50
_WS_BATCH = 20
_DELIVERY_TIMEOUT = 10.0
_TARGET_DELIVERY_MS = 3000.0


async def _ws_listener(ws, msg_receipts: dict, stop_event: asyncio.Event) -> None:
    """Record recv timestamps for new_message events."""
    try:
        while not stop_event.is_set():
            try:
                raw = await asyncio.wait_for(ws.recv(), timeout=0.2)
                msg = json.loads(raw)
                if msg.get("type") == "new_message":
                    recv_time = time.monotonic()
                    msg_id = msg["message"]["id"]
                    if msg_id not in msg_receipts:
                        msg_receipts[msg_id] = []
                    msg_receipts[msg_id].append(recv_time)
            except asyncio.TimeoutError:
                pass
            except (json.JSONDecodeError, KeyError):
                pass
            except Exception:
                break
    except Exception:
        pass


async def run(base_url: str = "http://localhost:3000", verbose: bool = False) -> dict:
    print(f"\n[Test 5] Large Room — {_TOTAL_USERS} members, {_ACTIVE_WS} active WS, {_MSG_COUNT} messages")

    sessions: list = []
    tokens: list[str] = []

    # Register TOTAL_USERS users in batches
    print(f"  Registering {_TOTAL_USERS} users...")
    for batch_start in range(0, _TOTAL_USERS, _BATCH):
        n = min(_BATCH, _TOTAL_USERS - batch_start)
        batch_sess = [new_session() for _ in range(n)]
        results = await asyncio.gather(
            *(register(s, base_url, "lt5") for s in batch_sess),
            return_exceptions=True,
        )
        for s, r in zip(batch_sess, results):
            if isinstance(r, Exception):
                await s.close()
            else:
                _, _, token = r
                sessions.append(s)
                tokens.append(token)
        done = min(batch_start + _BATCH, _TOTAL_USERS)
        if done % 200 == 0 or done == _TOTAL_USERS:
            print(f"  Registered {done}/{_TOTAL_USERS}...")
        await asyncio.sleep(0.1)

    n_reg = len(sessions)
    if n_reg < _ACTIVE_WS:
        for s in sessions:
            await s.close()
        return {"passed": False, "summary": f"Only {n_reg} users registered, need {_ACTIVE_WS}"}

    print(f"  {n_reg} users registered. Creating room and joining all...")
    try:
        room_id = await create_public_room(sessions[0], base_url)
    except Exception as e:
        for s in sessions:
            await s.close()
        return {"passed": False, "summary": f"Room creation failed: {e}"}

    join_coros = [join_room(sessions[i], base_url, room_id) for i in range(1, n_reg)]
    for i in range(0, len(join_coros), _BATCH):
        await asyncio.gather(*join_coros[i : i + _BATCH], return_exceptions=True)
        await asyncio.sleep(0.05)
    print(f"  All {n_reg} members joined room {room_id}.")

    # Open ACTIVE_WS WebSocket connections
    print(f"  Connecting {_ACTIVE_WS} WebSocket listeners...")
    ws_connections: list = []
    for batch_start in range(0, _ACTIVE_WS, _WS_BATCH):
        n = min(_WS_BATCH, _ACTIVE_WS - batch_start)
        batch_ws = await asyncio.gather(
            *(open_ws(base_url, room_id, tokens[batch_start + j]) for j in range(n)),
            return_exceptions=True,
        )
        for ws in batch_ws:
            ws_connections.append(ws if not isinstance(ws, Exception) else None)
        await asyncio.sleep(0.05)

    active_ws = [ws for ws in ws_connections if ws is not None]
    print(f"  {len(active_ws)}/{_ACTIVE_WS} WebSocket connections established.")

    # Let connections settle
    await asyncio.sleep(0.5)

    # Start listener tasks
    msg_receipts: dict[int, list[float]] = {}
    stop_event = asyncio.Event()
    listener_tasks = [
        asyncio.create_task(_ws_listener(ws, msg_receipts, stop_event))
        for ws in active_ws
    ]

    n_active = len(active_ws)
    send_times: dict[int, float] = {}
    delivery_ms_list: list[float] = []
    errors: list[str] = []

    print(f"  Sending {_MSG_COUNT} messages from user 0...")
    for i in range(_MSG_COUNT):
        try:
            send_time = time.monotonic()
            msg = await post_message(sessions[0], base_url, room_id, f"lt5 broadcast {i}")
            msg_id = msg["id"]
            send_times[msg_id] = send_time

            # Wait until all active WS listeners have received this message
            deadline = time.monotonic() + _DELIVERY_TIMEOUT
            while time.monotonic() < deadline:
                receipts = msg_receipts.get(msg_id, [])
                if len(receipts) >= n_active:
                    break
                await asyncio.sleep(0.01)

            receipts = msg_receipts.get(msg_id, [])
            if not receipts:
                errors.append(f"msg {i}: no receipts")
            else:
                last_recv = max(receipts)
                delivery_ms = (last_recv - send_time) * 1000
                delivery_ms_list.append(delivery_ms)
                if verbose:
                    print(f"  msg {i+1}/{_MSG_COUNT}: {len(receipts)}/{n_active} received in {delivery_ms:.0f}ms")
                if len(receipts) < n_active:
                    errors.append(
                        f"msg {i}: only {len(receipts)}/{n_active} received within {_DELIVERY_TIMEOUT}s"
                    )
        except Exception as e:
            errors.append(f"msg {i}: send error: {e}")

    stop_event.set()
    await asyncio.gather(*listener_tasks, return_exceptions=True)

    # Close WebSocket connections
    for ws in active_ws:
        try:
            await ws.close()
        except Exception:
            pass

    # Cleanup sessions
    print(f"  Cleaning up {n_reg} sessions...")
    await asyncio.gather(*(logout(s, base_url) for s in sessions), return_exceptions=True)
    for s in sessions:
        await s.close()

    if not delivery_ms_list:
        return {"passed": False, "summary": f"No delivery data. Errors: {errors[:3]}"}

    avg_ms = sum(delivery_ms_list) / len(delivery_ms_list)
    max_ms = max(delivery_ms_list)
    p99_ms = percentile(delivery_ms_list, 99)

    print(f"\n  Delivery results ({_MSG_COUNT} messages, {n_active} listeners):")
    print(f"    Avg last-listener: {avg_ms:.0f}ms")
    print(f"    Max last-listener: {max_ms:.0f}ms")
    print(f"    P99:               {p99_ms:.0f}ms")
    if errors:
        print(f"    Errors ({len(errors)}): {errors[:3]}")

    passed = max_ms < _TARGET_DELIVERY_MS and len(errors) == 0
    summary = (
        f"avg delivery {avg_ms:.0f}ms, max {max_ms:.0f}ms, "
        f"{n_active} listeners, {len(errors)} errors"
    )
    return {"passed": passed, "summary": summary}


if __name__ == "__main__":
    import argparse

    p = argparse.ArgumentParser()
    p.add_argument("--base-url", default="http://localhost:3000")
    p.add_argument("--verbose", action="store_true")
    args = p.parse_args()
    r = asyncio.run(run(args.base_url, args.verbose))
    print(f"\n{'PASS' if r['passed'] else 'FAIL'}: {r['summary']}")
