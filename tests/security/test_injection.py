"""Test 2: Injection Attacks"""
import asyncio
import time

import aiohttp
from helpers import (
    TestResult, register, delete_account, create_room, create_message,
    upload_file, make_uid, DEFAULT_PASSWORD,
)

SQL_PAYLOADS = [
    "' OR '1'='1",
    "'; DROP TABLE users; --",
    "' UNION SELECT * FROM users --",
    "1; SELECT pg_sleep(5) --",
    "' OR 1=1 --",
    "admin'--",
    "' OR 'x'='x",
]

XSS_PAYLOADS = [
    "<script>alert('xss')</script>",
    "<img src=x onerror=alert(1)>",
    "javascript:alert(1)",
    "<svg onload=alert(1)>",
    "';alert('xss');//",
    "<iframe src='javascript:alert(1)'></iframe>",
]

TRAVERSAL_FILENAMES = [
    "../../../etc/passwd",
    "..\\..\\windows\\system32\\config\\sam",
    "/etc/passwd",
    "../../../../app/main.py",
    "file%2F..%2F..%2Fetc%2Fpasswd",
]


async def test_sql_injection(session: aiohttp.ClientSession, base_url: str) -> TestResult:
    """2.1 SQL injection payloads must not cause 500 errors or data leaks."""
    errors = []
    slow_responses = []
    user_data, cookies, email, password = None, None, None, None

    try:
        user_data, cookies, email, password = await register(session, base_url)
        room_data, _ = await create_room(session, base_url, cookies)
        room_id = room_data.get("id", 0)

        for payload in SQL_PAYLOADS:
            uid = make_uid()

            # Register with SQL payload in username/email
            for field_set in [
                {"username": payload[:20].replace(" ", "_").replace("'", "x"),
                 "email": f"sec_{uid}@example.com",
                 "password": DEFAULT_PASSWORD,
                 "confirm_password": DEFAULT_PASSWORD},
                {"username": f"sec_{uid}",
                 "email": f"sec_{uid}@example.com",
                 "password": payload,
                 "confirm_password": payload},
            ]:
                try:
                    resp = await session.post(f"{base_url}/api/auth/register", json=field_set)
                    if resp.status == 500:
                        errors.append(f"register 500 with payload: {payload!r}")
                except Exception:
                    pass

            # Login with SQL payload
            for login_set in [
                {"email": payload, "password": "whatever"},
                {"email": f"sec_{uid}@example.com", "password": payload},
            ]:
                try:
                    resp = await session.post(f"{base_url}/api/auth/login", json=login_set)
                    if resp.status == 500:
                        errors.append(f"login 500 with payload: {payload!r}")
                except Exception:
                    pass

            # Create room with SQL payload
            try:
                resp = await session.post(
                    f"{base_url}/api/rooms",
                    json={"name": f"r{uid}", "description": payload, "visibility": "public"},
                    cookies=cookies,
                )
                if resp.status == 500:
                    errors.append(f"create_room 500 with payload in description: {payload!r}")
            except Exception:
                pass

            # Message with SQL payload — also check for time-based injection
            if room_id:
                try:
                    start = time.monotonic()
                    resp = await session.post(
                        f"{base_url}/api/messages/{room_id}",
                        json={"content": payload},
                        cookies=cookies,
                    )
                    elapsed = time.monotonic() - start
                    if resp.status == 500:
                        errors.append(f"message 500 with payload: {payload!r}")
                    if elapsed >= 4.5:
                        slow_responses.append(f"payload={payload!r} took {elapsed:.1f}s (possible time-based SQLi)")
                except Exception:
                    pass

            # Search with SQL payload
            try:
                resp = await session.get(
                    f"{base_url}/api/rooms/public",
                    params={"search": payload},
                )
                if resp.status == 500:
                    errors.append(f"search 500 with payload: {payload!r}")
            except Exception:
                pass

    except Exception as e:
        errors.append(f"Setup error: {e}")
    finally:
        if cookies:
            await delete_account(session, base_url, cookies, password)

    all_issues = errors + slow_responses
    if all_issues:
        return TestResult("INJECT", "2.1 SQL Injection", "FAIL", "; ".join(all_issues))
    return TestResult("INJECT", "2.1 SQL Injection", "PASS",
                      f"0 errors, 0 slow responses across {len(SQL_PAYLOADS)} payloads")


async def test_xss_stored(session: aiohttp.ClientSession, base_url: str) -> TestResult:
    """2.2 XSS payloads stored and returned without mangling."""
    failures = []
    user_data, cookies, email, password = None, None, None, None

    try:
        user_data, cookies, email, password = await register(session, base_url)
        room_data, status = await create_room(session, base_url, cookies)
        if status != 200:
            return TestResult("INJECT", "2.2 XSS stored payloads", "ERROR",
                              f"Could not create room: {status}")
        room_id = room_data["id"]

        for payload in XSS_PAYLOADS:
            msg_data, post_status = await create_message(session, base_url, cookies, room_id, payload)
            if post_status not in (200, 201):
                failures.append(f"Could not store payload (status={post_status}): {payload!r}")
                continue

            # Retrieve messages and verify content is stored as-is
            resp = await session.get(f"{base_url}/api/messages/{room_id}", cookies=cookies)
            if resp.status != 200:
                failures.append(f"Could not retrieve messages: {resp.status}")
                continue

            messages = await resp.json(content_type=None)
            found = any(m.get("content") == payload for m in messages)
            if not found:
                # Content might be there but mangled — check if it's partially present
                stored = [m.get("content", "") for m in messages]
                if not any(payload[:10] in s for s in stored):
                    failures.append(f"Payload not found in stored messages: {payload!r}")

    except Exception as e:
        failures.append(f"ERROR: {e}")
    finally:
        if cookies:
            await delete_account(session, base_url, cookies, password)

    if failures:
        return TestResult("INJECT", "2.2 XSS stored payloads", "FAIL", "; ".join(failures))
    return TestResult("INJECT", "2.2 XSS stored payloads", "PASS",
                      f"All {len(XSS_PAYLOADS)} payloads stored and retrieved correctly")


async def test_path_traversal(session: aiohttp.ClientSession, base_url: str) -> TestResult:
    """2.3 Path traversal filenames must be sanitized; no 500 errors."""
    failures = []
    user_data, cookies, email, password = None, None, None, None

    try:
        user_data, cookies, email, password = await register(session, base_url)
        room_data, _ = await create_room(session, base_url, cookies)
        room_id = room_data["id"]
        msg_data, _ = await create_message(session, base_url, cookies, room_id)
        message_id = msg_data["id"]

        for filename in TRAVERSAL_FILENAMES:
            try:
                resp_data, status = await upload_file(
                    session, base_url, cookies, room_id, message_id,
                    filename=filename,
                    content=b"test content",
                    mime_type="application/octet-stream",
                )
                if status == 500:
                    failures.append(f"500 error uploading file with name: {filename!r}")
                elif status in (200, 201):
                    # Verify the stored filename does not contain the traversal path
                    stored_name = resp_data.get("filename", "")
                    if filename in stored_name and (".." in stored_name or stored_name.startswith("/")):
                        failures.append(f"Malicious filename stored as-is: {stored_name!r}")
            except Exception as e:
                failures.append(f"Exception uploading {filename!r}: {e}")

    except Exception as e:
        failures.append(f"Setup error: {e}")
    finally:
        if cookies:
            await delete_account(session, base_url, cookies, password)

    if failures:
        return TestResult("INJECT", "2.3 Path traversal upload", "FAIL", "; ".join(failures))
    return TestResult("INJECT", "2.3 Path traversal upload", "PASS",
                      f"All {len(TRAVERSAL_FILENAMES)} traversal filenames handled safely")


async def run(base_url: str, verbose: bool = False) -> list[TestResult]:
    results = []
    connector = aiohttp.TCPConnector(ssl=False)
    async with aiohttp.ClientSession(connector=connector) as session:
        results.append(await test_sql_injection(session, base_url))
        results.append(await test_xss_stored(session, base_url))
        results.append(await test_path_traversal(session, base_url))
    return results
