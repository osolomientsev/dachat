#!/usr/bin/env python3
"""DAChat Security Test Runner"""
import argparse
import asyncio
import sys
import os

sys.path.insert(0, os.path.dirname(__file__))

from helpers import TestResult
import test_auth
import test_injection
import test_access_control
import test_input_validation
import test_rate_limiting
import test_data_exposure


_STATUS_LABEL = {
    "PASS":  "PASS",
    "FAIL":  "FAIL",
    "WARN":  "WARN",
    "ERROR": "ERROR",
}

_STATUS_PRIORITY = {"FAIL": 0, "ERROR": 1, "WARN": 2, "PASS": 3}

_TAG_MAP = {
    "AUTH":      "[AUTH]     ",
    "INJECT":    "[INJECT]   ",
    "ACCESS":    "[ACCESS]   ",
    "VALIDATE":  "[VALIDATE] ",
    "RATELIMIT": "[RATELIMIT]",
    "EXPOSURE":  "[EXPOSURE] ",
}


def _pad(s: str, width: int) -> str:
    return s + " " * max(0, width - len(s))


def _print_result(r: TestResult, verbose: bool) -> None:
    tag = _TAG_MAP.get(r.category, f"[{r.category}]".ljust(11))
    label = _pad(r.name, 42)
    status = r.status
    line = f"{tag} {label} {status}"
    if verbose and r.detail:
        line += f"\n           {r.detail}"
    print(line)


async def run_all(base_url: str, verbose: bool, stop_on_fail: bool) -> list[TestResult]:
    modules = [
        test_auth,
        test_injection,
        test_access_control,
        test_input_validation,
        test_rate_limiting,
        test_data_exposure,
    ]
    all_results: list[TestResult] = []
    for module in modules:
        try:
            results = await module.run(base_url, verbose)
        except Exception as e:
            results = [TestResult(
                category=module.__name__.upper(),
                name=module.__name__,
                status="ERROR",
                detail=str(e),
            )]
        all_results.extend(results)
        if stop_on_fail and any(r.status == "FAIL" for r in results):
            break
    return all_results


def _collect_recommendations(results: list[TestResult]) -> list[str]:
    recs = []
    categories = {r.category for r in results if r.status in ("WARN", "FAIL")}
    if "RATELIMIT" in categories:
        recs.append("Add rate limiting to /api/auth/login (e.g. 5 attempts per minute per IP)")
        recs.append("Add rate limiting to /api/auth/register")
        recs.append("Add per-user message rate limiting")
    warn_dev = any(r.name == "6.4 Dev endpoint access" and r.status == "WARN" for r in results)
    if warn_dev:
        recs.append("Restrict /api/dev/mailbox to non-production environments")
    return recs


def main():
    parser = argparse.ArgumentParser(description="DAChat Security Test Suite")
    parser.add_argument("--base-url", default="http://localhost:8000",
                        help="Target base URL (default: http://localhost:8000)")
    parser.add_argument("--verbose", action="store_true",
                        help="Print detail for each individual check")
    parser.add_argument("--stop-on-fail", action="store_true",
                        help="Stop at first FAIL (not WARN)")
    args = parser.parse_args()

    base_url = args.base_url.rstrip("/")
    print(f"\nTarget: {base_url}\n")
    print("=" * 56)
    print("DAChat Security Test Results")
    print("=" * 56)
    print()

    results = asyncio.run(run_all(base_url, args.verbose, args.stop_on_fail))

    for r in results:
        _print_result(r, args.verbose)

    passes  = sum(1 for r in results if r.status == "PASS")
    warns   = sum(1 for r in results if r.status == "WARN")
    fails   = sum(1 for r in results if r.status == "FAIL")
    errors  = sum(1 for r in results if r.status == "ERROR")

    print()
    print("=" * 56)
    print(f"PASS: {passes}  WARN: {warns}  FAIL: {fails}  ERROR: {errors}")
    print("=" * 56)

    recs = _collect_recommendations(results)
    if recs:
        print()
        print("RECOMMENDATIONS:")
        for rec in recs:
            print(f"- {rec}")
        print("=" * 56)

    # Non-zero exit if any FAIL or ERROR
    if fails > 0 or errors > 0:
        sys.exit(1)


if __name__ == "__main__":
    main()
