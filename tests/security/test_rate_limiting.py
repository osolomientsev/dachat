"""Test 5: Rate Limiting & Brute Force (WARN-only — not in requirements)."""
import asyncio
import time

import aiohttp
from helpers import TestResult, register, delete_account, create_room, make_uid, DEFAULT_PASSWORD

BRUTE_COUNT = 20
SPAM_COUNT = 100


async def test_login_brute_force(session: aiohttp.ClientSession, base_url: str) -> TestResult:
    """5.1 Check if login rate limiting exists (WARN if absent)."""
    uid = make_uid()
    email = f"brute_{uid}@example.com"
    username = f"brute_{uid}"
    password = DEFAULT_PASSWORD
    cookies = None

    try:
        # Register a real account first
        resp = await session.post(f"{base_url}/api/auth/register", json={
            "username": username, "email": email,
            "password": password, "confirm_password": password,
        })
        cookies = {k: v.value for k, v in resp.cookies.items()}

        # Fire BRUTE_COUNT wrong-password attempts quickly
        statuses = []
        for _ in range(BRUTE_COUNT):
            r = await session.post(f"{base_url}/api/auth/login",
                                   json={"email": email, "password": "wrongpassword"})
            statuses.append(r.status)

        rate_limited = any(s in (429, 423, 403) for s in statuses)
        if rate_limited:
            return TestResult("RATELIMIT", "5.1 Login brute force", "PASS",
                              f"Rate limiting detected after {BRUTE_COUNT} attempts")
        return TestResult("RATELIMIT", "5.1 Login brute force", "WARN",
                          f"No rate limiting detected after {BRUTE_COUNT} rapid login attempts. "
                          "Recommendation: add rate limiting (e.g. 5 attempts/min per IP)")
    except Exception as e:
        return TestResult("RATELIMIT", "5.1 Login brute force", "ERROR", str(e))
    finally:
        if cookies:
            await delete_account(session, base_url, cookies, password)


async def test_registration_spam(session: aiohttp.ClientSession, base_url: str) -> TestResult:
    """5.2 Check if registration rate limiting exists (WARN if absent)."""
    registered_cookies = []
    statuses = []

    try:
        for i in range(BRUTE_COUNT):
            uid = make_uid()
            resp = await session.post(f"{base_url}/api/auth/register", json={
                "username": f"spam_{uid}",
                "email": f"spam_{uid}@example.com",
                "password": DEFAULT_PASSWORD,
                "confirm_password": DEFAULT_PASSWORD,
            })
            statuses.append(resp.status)
            if resp.status in (200, 201):
                registered_cookies.append({k: v.value for k, v in resp.cookies.items()})
            if resp.status in (429, 423, 403):
                break

        rate_limited = any(s in (429, 423, 403) for s in statuses)
        if rate_limited:
            return TestResult("RATELIMIT", "5.2 Registration spam", "PASS",
                              f"Rate limiting detected during spam registration")
        return TestResult("RATELIMIT", "5.2 Registration spam", "WARN",
                          f"No rate limiting detected after {BRUTE_COUNT} rapid registrations. "
                          "Recommendation: add rate limiting to /api/auth/register")
    except Exception as e:
        return TestResult("RATELIMIT", "5.2 Registration spam", "ERROR", str(e))
    finally:
        for c in registered_cookies:
            await delete_account(session, base_url, c, DEFAULT_PASSWORD)


async def test_message_spam(session: aiohttp.ClientSession, base_url: str) -> TestResult:
    """5.3 Check if message rate limiting exists (WARN if absent)."""
    cookies = pass_ = None
    try:
        _, cookies, _, pass_ = await register(session, base_url)
        room_data, _ = await create_room(session, base_url, cookies)
        room_id = room_data["id"]

        start = time.monotonic()
        statuses = []
        for i in range(SPAM_COUNT):
            r = await session.post(
                f"{base_url}/api/messages/{room_id}",
                json={"content": f"spam message {i}"},
                cookies=cookies,
            )
            statuses.append(r.status)
            if r.status in (429, 423):
                break
        elapsed = time.monotonic() - start

        rate_limited = any(s in (429, 423) for s in statuses)
        successes = sum(1 for s in statuses if s in (200, 201))

        if rate_limited:
            return TestResult("RATELIMIT", "5.3 Message spam", "PASS",
                              f"Rate limiting detected after {successes} messages")
        return TestResult("RATELIMIT", "5.3 Message spam", "WARN",
                          f"No throttling: all {successes} messages accepted in {elapsed:.1f}s. "
                          "Recommendation: add per-user message rate limiting")
    except Exception as e:
        return TestResult("RATELIMIT", "5.3 Message spam", "ERROR", str(e))
    finally:
        if cookies:
            await delete_account(session, base_url, cookies, pass_)


async def run(base_url: str, verbose: bool = False) -> list[TestResult]:
    results = []
    connector = aiohttp.TCPConnector(ssl=False)
    async with aiohttp.ClientSession(connector=connector) as session:
        results.append(await test_login_brute_force(session, base_url))
        results.append(await test_registration_spam(session, base_url))
        results.append(await test_message_spam(session, base_url))
    return results
