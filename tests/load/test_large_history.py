"""Test 4: Page load performance with 10,000 messages in a room."""

import asyncio
import sys
import os
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from utils import new_session, register, logout, create_public_room, post_message

_TOTAL_MESSAGES = 10_000
_INSERT_BATCH = 50
_PAGE_SIZE = 50
_TARGET_MS = 2000.0


async def _insert_batch(session, base_url: str, room_id: int, start: int, n: int) -> list[int]:
    """Insert n messages starting at index `start`. Returns list of message IDs."""
    results = await asyncio.gather(
        *(post_message(session, base_url, room_id, f"history msg {start + i}") for i in range(n)),
        return_exceptions=True,
    )
    ids = []
    for r in results:
        if isinstance(r, dict):
            ids.append(r["id"])
    return ids


async def _measure_page(session, base_url: str, room_id: int, before_id: int | None = None) -> float:
    """Fetch one page and return elapsed milliseconds."""
    url = f"{base_url}/api/messages/{room_id}?limit={_PAGE_SIZE}"
    if before_id is not None:
        url += f"&before_id={before_id}"
    start = time.monotonic()
    async with session.get(url) as resp:
        await resp.json()
    return (time.monotonic() - start) * 1000


async def run(base_url: str = "http://localhost:3000", verbose: bool = False) -> dict:
    print(f"\n[Test 4] Large History — inserting {_TOTAL_MESSAGES:,} messages")

    sess = new_session()

    try:
        _, _, _ = await register(sess, base_url, "lt4")
        room_id = await create_public_room(sess, base_url)
    except Exception as e:
        await sess.close()
        return {"passed": False, "summary": f"Setup failed: {e}"}

    all_ids: list[int] = []
    errors = 0

    for batch_start in range(0, _TOTAL_MESSAGES, _INSERT_BATCH):
        n = min(_INSERT_BATCH, _TOTAL_MESSAGES - batch_start)
        ids = await _insert_batch(sess, base_url, room_id, batch_start, n)
        all_ids.extend(ids)
        errors += n - len(ids)

        done = batch_start + n
        if done % 1000 == 0 or done == _TOTAL_MESSAGES:
            print(f"  Inserted {done:,}/{_TOTAL_MESSAGES:,} messages...")
        await asyncio.sleep(0.05)

    inserted = len(all_ids)
    print(f"  {inserted:,} messages inserted ({errors} errors). Measuring page loads...")

    if inserted < _PAGE_SIZE:
        await logout(sess, base_url)
        await sess.close()
        return {"passed": False, "summary": f"Too few messages inserted: {inserted}"}

    sorted_ids = sorted(all_ids)

    # Page 1: latest 50 (no before_id)
    ms_page1 = await _measure_page(sess, base_url, room_id, before_id=None)

    # Page 100: 50 messages around the midpoint
    # before_id = sorted_ids[inserted - 99 * _PAGE_SIZE] to return messages before that point
    page100_idx = inserted - 99 * _PAGE_SIZE
    ms_page100 = None
    if page100_idx > 0:
        ms_page100 = await _measure_page(sess, base_url, room_id, before_id=sorted_ids[page100_idx])

    # Page 200: the oldest 50 messages
    page200_idx = _PAGE_SIZE
    ms_page200 = None
    if page200_idx < inserted:
        ms_page200 = await _measure_page(sess, base_url, room_id, before_id=sorted_ids[page200_idx])

    await logout(sess, base_url)
    await sess.close()

    results_table = [
        ("Page 1  (latest)", ms_page1),
        ("Page 100 (mid)",    ms_page100),
        ("Page 200 (oldest)", ms_page200),
    ]

    print(f"\n  Page load times ({inserted:,} messages in room):")
    all_ok = True
    for label, ms in results_table:
        if ms is None:
            print(f"    {label}: skipped (not enough messages)")
        else:
            ok = ms < _TARGET_MS
            all_ok = all_ok and ok
            print(f"    {label}: {ms:.0f}ms {'✓' if ok else f'✗ (>{_TARGET_MS:.0f}ms)'}")

    valid_times = [ms for _, ms in results_table if ms is not None]
    max_ms = max(valid_times) if valid_times else 0.0
    passed = all_ok and max_ms < _TARGET_MS
    summary = (
        f"page1 {ms_page1:.0f}ms, "
        f"page100 {f'{ms_page100:.0f}ms' if ms_page100 else 'N/A'}, "
        f"page200 {f'{ms_page200:.0f}ms' if ms_page200 else 'N/A'}, "
        f"{inserted:,} msgs inserted"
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
