"""DAChat load test runner — executes all 5 tests sequentially and prints summary."""

import argparse
import asyncio
import sys
import os
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from test_concurrent_users import run as run_test1
from test_message_latency import run as run_test2
from test_presence_latency import run as run_test3
from test_large_history import run as run_test4
from test_large_room import run as run_test5


def _header(text: str) -> None:
    print(f"\n{'=' * 56}")
    print(f"  {text}")
    print(f"{'=' * 56}")


def _banner(title: str) -> None:
    print(f"\n{'─' * 56}")
    print(f"  {title}")
    print(f"{'─' * 56}")


async def _run_one(name: str, coro) -> dict:
    start = time.monotonic()
    try:
        result = await coro
    except Exception as e:
        result = {"passed": False, "summary": f"Unhandled exception: {e}"}
    result["elapsed_s"] = time.monotonic() - start
    result["name"] = name
    return result


async def main(base_url: str, user_count: int, verbose: bool) -> None:
    _header("DAChat Load Test Suite")
    print(f"  Target: {base_url}")
    print(f"  Test 1 user count: {user_count}")

    tests = [
        ("Test 1: 300 Concurrent Users",    run_test1(base_url, user_count, verbose)),
        ("Test 2: Message Latency",          run_test2(base_url, verbose)),
        ("Test 3: Presence Latency",         run_test3(base_url, verbose)),
        ("Test 4: Large History (10k msgs)", run_test4(base_url, verbose)),
        ("Test 5: 1000-user Room",           run_test5(base_url, verbose)),
    ]

    results = []
    for name, coro in tests:
        _banner(name)
        r = await _run_one(name, coro)
        results.append(r)
        status = "PASS" if r["passed"] else "FAIL"
        print(f"\n  → {status} ({r['elapsed_s']:.1f}s): {r['summary']}")

    # Summary table
    _header("DAChat Load Test Results")
    passed_count = 0
    for r in results:
        status = "PASS" if r["passed"] else "FAIL"
        if r["passed"]:
            passed_count += 1
        label = r["name"].ljust(36)
        print(f"  {label}  {status}  ({r['summary'][:50]})")

    print(f"{'=' * 56}")
    print(f"  Overall: {passed_count}/{len(results)} PASS")
    print(f"{'=' * 56}\n")

    sys.exit(0 if passed_count == len(results) else 1)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="DAChat load tests")
    parser.add_argument("--base-url", default="http://localhost:3000", help="Target base URL")
    parser.add_argument("--users", type=int, default=300, help="User count for Test 1 (default: 300)")
    parser.add_argument("--verbose", action="store_true", help="Print per-message/per-iteration detail")
    args = parser.parse_args()

    asyncio.run(main(args.base_url, args.users, args.verbose))
