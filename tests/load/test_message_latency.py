"""Test 2: End-to-end message delivery latency (send → WS receive)."""

import asyncio
import json
import sys
import os
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from utils import new_session, register, logout, create_public_room, join_room, post_message, open_ws, percentile

_MSG_COUNT = 100
_RECV_TIMEOUT = 10.0


async def _listener(ws, queue: asyncio.Queue) -> None:
    """Put monotonic recv time into queue for every new_message event."""
    try:
        async for raw in ws:
            try:
                msg = json.loads(raw)
                if msg.get("type") == "new_message":
                    queue.put_nowait(time.monotonic())
            except (json.JSONDecodeError, Exception):
                pass
    except Exception:
        pass


async def run(base_url: str = "http://localhost:3000", verbose: bool = False) -> dict:
    print(f"\n[Test 2] Message Latency — {_MSG_COUNT} messages, 2 users")

    sess_a = new_session()
    sess_b = new_session()

    try:
        uid_a, uname_a, token_a = await register(sess_a, base_url, "lt2")
        uid_b, uname_b, token_b = await register(sess_b, base_url, "lt2")

        room_id = await create_public_room(sess_a, base_url)
        await join_room(sess_b, base_url, room_id)

        ws_a = await open_ws(base_url, room_id, token_a)
        ws_b = await open_ws(base_url, room_id, token_b)
    except Exception as e:
        await sess_a.close()
        await sess_b.close()
        return {"passed": False, "summary": f"Setup failed: {e}"}

    recv_queue: asyncio.Queue = asyncio.Queue()
    listener_task = asyncio.create_task(_listener(ws_b, recv_queue))

    # Drain initial presence events from ws_b's queue before measuring
    await asyncio.sleep(0.3)
    while not recv_queue.empty():
        recv_queue.get_nowait()

    latencies_ms: list[float] = []
    errors: list[str] = []

    print(f"  Sending {_MSG_COUNT} messages sequentially...")
    for i in range(_MSG_COUNT):
        send_time = time.monotonic()
        try:
            await post_message(sess_a, base_url, room_id, f"latency probe {i}")
        except Exception as e:
            errors.append(f"msg {i} send error: {e}")
            continue

        try:
            recv_time = await asyncio.wait_for(recv_queue.get(), timeout=_RECV_TIMEOUT)
            latencies_ms.append((recv_time - send_time) * 1000)
        except asyncio.TimeoutError:
            errors.append(f"msg {i} recv timeout (>{_RECV_TIMEOUT}s)")

        if verbose and (i + 1) % 20 == 0:
            print(f"  {i + 1}/{_MSG_COUNT} messages measured")

    listener_task.cancel()
    try:
        await listener_task
    except asyncio.CancelledError:
        pass

    try:
        await ws_a.close()
    except Exception:
        pass
    try:
        await ws_b.close()
    except Exception:
        pass

    await logout(sess_a, base_url)
    await logout(sess_b, base_url)
    await sess_a.close()
    await sess_b.close()

    if not latencies_ms:
        return {"passed": False, "summary": f"No latency data collected; errors: {errors[:3]}"}

    mn = min(latencies_ms)
    avg = sum(latencies_ms) / len(latencies_ms)
    p95 = percentile(latencies_ms, 95)
    p99 = percentile(latencies_ms, 99)
    mx = max(latencies_ms)

    print(f"\n  Latency results ({len(latencies_ms)}/{_MSG_COUNT} measured):")
    print(f"    Min:  {mn:.0f}ms")
    print(f"    Avg:  {avg:.0f}ms")
    print(f"    P95:  {p95:.0f}ms")
    print(f"    P99:  {p99:.0f}ms")
    print(f"    Max:  {mx:.0f}ms")
    if errors:
        print(f"    Errors: {len(errors)}: {errors[:2]}")

    passed = avg < 3000 and p99 < 3000 and len(errors) == 0
    summary = f"avg: {avg:.0f}ms, P99: {p99:.0f}ms ({len(latencies_ms)}/{_MSG_COUNT} measured)"
    return {"passed": passed, "summary": summary}


if __name__ == "__main__":
    import argparse

    p = argparse.ArgumentParser()
    p.add_argument("--base-url", default="http://localhost:3000")
    p.add_argument("--verbose", action="store_true")
    args = p.parse_args()
    r = asyncio.run(run(args.base_url, args.verbose))
    print(f"\n{'PASS' if r['passed'] else 'FAIL'}: {r['summary']}")
