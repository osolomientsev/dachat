"""Test 1: 300 simultaneous WebSocket connections maintained for 30 seconds."""

import asyncio
import sys
import os
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from utils import new_session, register, logout, create_public_room, join_room, post_message, open_ws

_BATCH = 50
_MSG_INTERVAL = 5.0
_DURATION = 30.0


async def _worker(
    base_url: str,
    room_id: int,
    session,
    token: str,
    results: dict,
    idx: int,
) -> None:
    connect_start = time.monotonic()
    try:
        ws = await open_ws(base_url, room_id, token)
    except Exception as e:
        results[idx] = {"ok": False, "error": str(e)}
        return

    results[idx] = {
        "ok": True,
        "connect_ms": (time.monotonic() - connect_start) * 1000,
        "msgs_sent": 0,
        "msgs_failed": 0,
    }

    end = time.monotonic() + _DURATION
    next_msg = time.monotonic() + _MSG_INTERVAL

    try:
        while time.monotonic() < end:
            if time.monotonic() >= next_msg:
                try:
                    await post_message(session, base_url, room_id, f"lt1 msg {idx}")
                    results[idx]["msgs_sent"] += 1
                except Exception:
                    results[idx]["msgs_failed"] += 1
                next_msg += _MSG_INTERVAL

            try:
                await asyncio.wait_for(ws.recv(), timeout=0.1)
            except asyncio.TimeoutError:
                pass
            except Exception:
                results[idx]["ok"] = False
                break
    finally:
        try:
            await ws.close()
        except Exception:
            pass


async def run(base_url: str = "http://localhost:3000", user_count: int = 300, verbose: bool = False) -> dict:
    print(f"\n[Test 1] Registering {user_count} users in batches of {_BATCH}...")

    sessions = []
    tokens = []

    for batch_start in range(0, user_count, _BATCH):
        n = min(_BATCH, user_count - batch_start)
        batch_sess = [new_session() for _ in range(n)]
        results = await asyncio.gather(
            *(register(s, base_url, "lt1") for s in batch_sess),
            return_exceptions=True,
        )
        for s, r in zip(batch_sess, results):
            if isinstance(r, Exception):
                print(f"  ! Register error: {r}")
                await s.close()
            else:
                _, _, token = r
                sessions.append(s)
                tokens.append(token)
        done = min(batch_start + _BATCH, user_count)
        if verbose or done % 100 == 0 or done == user_count:
            print(f"  Registered {done}/{user_count}...")
        await asyncio.sleep(0.05)

    n_reg = len(sessions)
    if n_reg == 0:
        return {"passed": False, "summary": "0 users registered"}

    print(f"[Test 1] {n_reg} users registered. Creating room and joining...")
    room_id = await create_public_room(sessions[0], base_url)

    join_coros = [join_room(sessions[i], base_url, room_id) for i in range(1, n_reg)]
    for i in range(0, len(join_coros), _BATCH):
        await asyncio.gather(*join_coros[i : i + _BATCH], return_exceptions=True)
        await asyncio.sleep(0.05)

    print(f"[Test 1] Launching {n_reg} WebSocket workers (duration={_DURATION:.0f}s)...")
    worker_results: dict = {}
    tasks = [
        asyncio.create_task(
            _worker(base_url, room_id, sessions[i], tokens[i], worker_results, i)
        )
        for i in range(n_reg)
    ]

    await asyncio.sleep(10)
    n_ok = sum(1 for r in worker_results.values() if r.get("ok"))
    print(f"  [10s] {n_ok}/{n_reg} connections alive")

    await asyncio.gather(*tasks)

    print(f"[Test 1] Cleaning up...")
    await asyncio.gather(*(logout(s, base_url) for s in sessions), return_exceptions=True)
    for s in sessions:
        await s.close()

    connected = sum(1 for r in worker_results.values() if r.get("ok"))
    connect_times = [r["connect_ms"] for r in worker_results.values() if r.get("ok") and "connect_ms" in r]
    msgs_ok = sum(r.get("msgs_sent", 0) for r in worker_results.values())
    msgs_fail = sum(r.get("msgs_failed", 0) for r in worker_results.values())
    avg_ms = sum(connect_times) / len(connect_times) if connect_times else 0.0

    total_msgs = msgs_ok + msgs_fail
    msg_rate = f"{msgs_ok}/{total_msgs}" if total_msgs > 0 else "N/A"
    passed = connected == n_reg and msgs_fail == 0
    summary = f"{connected}/{n_reg} connected, msgs {msg_rate}, avg connect {avg_ms:.0f}ms"

    return {"passed": passed, "summary": summary}


if __name__ == "__main__":
    import argparse

    p = argparse.ArgumentParser()
    p.add_argument("--base-url", default="http://localhost:3000")
    p.add_argument("--users", type=int, default=300)
    p.add_argument("--verbose", action="store_true")
    args = p.parse_args()
    r = asyncio.run(run(args.base_url, args.users, args.verbose))
    print(f"\n{'PASS' if r['passed'] else 'FAIL'}: {r['summary']}")
