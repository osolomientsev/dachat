"""Test 3: Presence update propagation latency (connect/disconnect → WS event)."""

import asyncio
import json
import sys
import os
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from utils import new_session, register, logout, create_public_room, join_room, open_ws, percentile

_ITERATIONS = 20
_EVENT_TIMEOUT = 5.0


async def _presence_listener(ws, target_user_id: int, queue: asyncio.Queue) -> None:
    """Forward presence_update events for target_user_id into queue."""
    try:
        async for raw in ws:
            try:
                msg = json.loads(raw)
                if msg.get("type") == "presence_update" and msg.get("user_id") == target_user_id:
                    queue.put_nowait((msg.get("status"), time.monotonic()))
            except Exception:
                pass
    except Exception:
        pass


async def _make_friends(sess_a, sess_b, base_url: str, username_b: str) -> None:
    """A sends friend request, B accepts."""
    async with sess_a.post(
        f"{base_url}/api/friends/request",
        json={"username": username_b, "message": ""},
    ) as resp:
        if resp.status not in (200, 201):
            raise RuntimeError(f"friend request failed: HTTP {resp.status} — {await resp.text()}")

    async with sess_b.get(f"{base_url}/api/friends/requests") as resp:
        if resp.status != 200:
            raise RuntimeError(f"get friend requests failed: HTTP {resp.status}")
        requests = await resp.json()

    friendship_id = next((r["id"] for r in requests), None)
    if friendship_id is None:
        raise RuntimeError("No pending friend request found for user B")

    async with sess_b.post(f"{base_url}/api/friends/requests/{friendship_id}/accept") as resp:
        if resp.status not in (200, 201):
            raise RuntimeError(f"accept friend request failed: HTTP {resp.status}")


async def run(base_url: str = "http://localhost:3000", verbose: bool = False) -> dict:
    print(f"\n[Test 3] Presence Latency — {_ITERATIONS} connect/disconnect cycles")

    sess_a = new_session()
    sess_b = new_session()

    try:
        uid_a, uname_a, token_a = await register(sess_a, base_url, "lt3")
        uid_b, uname_b, token_b = await register(sess_b, base_url, "lt3")

        await _make_friends(sess_a, sess_b, base_url, uname_b)

        room_id = await create_public_room(sess_a, base_url)
        await join_room(sess_b, base_url, room_id)

        ws_b = await open_ws(base_url, room_id, token_b)
    except Exception as e:
        await sess_a.close()
        await sess_b.close()
        return {"passed": False, "summary": f"Setup failed: {e}"}

    presence_queue: asyncio.Queue = asyncio.Queue()
    listener_task = asyncio.create_task(_presence_listener(ws_b, uid_a, presence_queue))

    # Let B's connection settle and drain any initial events
    await asyncio.sleep(0.3)
    while not presence_queue.empty():
        presence_queue.get_nowait()

    online_latencies: list[float] = []
    offline_latencies: list[float] = []
    errors: list[str] = []

    for i in range(_ITERATIONS):
        # Connect A and measure how long until B sees "online"
        connect_time = time.monotonic()
        try:
            ws_a = await open_ws(base_url, room_id, token_a)
        except Exception as e:
            errors.append(f"iter {i}: ws_a connect error: {e}")
            continue

        try:
            status, recv_time = await asyncio.wait_for(presence_queue.get(), timeout=_EVENT_TIMEOUT)
            if status == "online":
                online_latencies.append((recv_time - connect_time) * 1000)
            else:
                errors.append(f"iter {i}: expected online, got {status!r}")
        except asyncio.TimeoutError:
            errors.append(f"iter {i}: timeout waiting for online event")

        await asyncio.sleep(0.1)

        # Disconnect A and measure until B sees "offline"
        disconnect_time = time.monotonic()
        try:
            await ws_a.close()
        except Exception:
            pass

        try:
            status, recv_time = await asyncio.wait_for(presence_queue.get(), timeout=_EVENT_TIMEOUT)
            if status == "offline":
                offline_latencies.append((recv_time - disconnect_time) * 1000)
            else:
                errors.append(f"iter {i}: expected offline, got {status!r}")
        except asyncio.TimeoutError:
            errors.append(f"iter {i}: timeout waiting for offline event")

        await asyncio.sleep(0.1)

        if verbose:
            print(f"  Iteration {i + 1}/{_ITERATIONS} done")

    listener_task.cancel()
    try:
        await listener_task
    except asyncio.CancelledError:
        pass

    try:
        await ws_b.close()
    except Exception:
        pass

    await logout(sess_a, base_url)
    await logout(sess_b, base_url)
    await sess_a.close()
    await sess_b.close()

    if not online_latencies and not offline_latencies:
        return {"passed": False, "summary": f"No data; errors: {errors[:3]}"}

    def stats(data: list[float]) -> str:
        if not data:
            return "no data"
        avg = sum(data) / len(data)
        p99 = percentile(data, 99)
        return f"avg {avg:.0f}ms, P99 {p99:.0f}ms, n={len(data)}"

    online_avg = sum(online_latencies) / len(online_latencies) if online_latencies else float("inf")
    offline_avg = sum(offline_latencies) / len(offline_latencies) if offline_latencies else float("inf")

    print(f"\n  Online  propagation: {stats(online_latencies)}")
    print(f"  Offline propagation: {stats(offline_latencies)}")
    if errors:
        print(f"  Errors ({len(errors)}): {errors[:3]}")

    passed = online_avg < 2000 and offline_avg < 2000 and len(errors) == 0
    summary = f"online avg {online_avg:.0f}ms, offline avg {offline_avg:.0f}ms"
    return {"passed": passed, "summary": summary}


if __name__ == "__main__":
    import argparse

    p = argparse.ArgumentParser()
    p.add_argument("--base-url", default="http://localhost:3000")
    p.add_argument("--verbose", action="store_true")
    args = p.parse_args()
    r = asyncio.run(run(args.base_url, args.verbose))
    print(f"\n{'PASS' if r['passed'] else 'FAIL'}: {r['summary']}")
