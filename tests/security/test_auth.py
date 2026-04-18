"""Test 1: Authentication & Authorization"""
import aiohttp
from helpers import TestResult, register, delete_account, DEFAULT_PASSWORD, make_uid


PROTECTED_ENDPOINTS = [
    ("GET",    "/api/auth/me",     None),
    ("GET",    "/api/rooms/my",    None),
    ("GET",    "/api/friends",     None),
    ("GET",    "/api/auth/sessions", None),
    # Body-requiring endpoints: FastAPI validates body before auth, so send a valid body
    ("POST",   "/api/rooms",       {"name": "ab", "description": "", "visibility": "public"}),
    ("DELETE", "/api/users/me",    {"password": "x"}),
]


async def _req(session, method, url, **kwargs):
    async with getattr(session, method.lower())(url, **kwargs) as resp:
        return resp.status


async def test_unauthenticated_access(session: aiohttp.ClientSession, base_url: str) -> TestResult:
    """1.1 Every protected endpoint without auth must return 401."""
    failures = []
    for method, path, body in PROTECTED_ENDPOINTS:
        try:
            kwargs = {"json": body} if body else {}
            status = await _req(session, method, f"{base_url}{path}", **kwargs)
            if status != 401:
                failures.append(f"{method} {path} → {status}")
        except Exception as e:
            failures.append(f"{method} {path} → ERROR: {e}")

    if failures:
        return TestResult("AUTH", "1.1 Unauthenticated access", "FAIL",
                          "Non-401 responses: " + "; ".join(failures))
    return TestResult("AUTH", "1.1 Unauthenticated access", "PASS",
                      f"All {len(PROTECTED_ENDPOINTS)} endpoints return 401")


async def test_invalid_token(session: aiohttp.ClientSession, base_url: str) -> TestResult:
    """1.2 Invalid session cookies must return 401, never 200/500."""
    bad_cookies = [
        {"session_token": "invalidtoken123"},
        {"session_token": ""},
        {"session_token": "null"},
        {"session_token": "Bearer faketoken"},
    ]
    failures = []
    url = f"{base_url}/api/auth/me"

    for cookies in bad_cookies:
        try:
            status = await _req(session, "GET", url, cookies=cookies)
            if status not in (401, 403):
                failures.append(f"cookie={cookies['session_token']!r} → {status}")
        except Exception as e:
            failures.append(f"cookie={cookies['session_token']!r} → ERROR: {e}")

    # Modified valid token: register, tamper last 3 chars
    try:
        user_data, cookies, email, password = await register(session, base_url)
        valid_token = cookies.get("session_token", "")
        if valid_token and len(valid_token) >= 4:
            tampered = valid_token[:-3] + "XYZ"
            status = await _req(session, "GET", url, cookies={"session_token": tampered})
            if status not in (401, 403):
                failures.append(f"tampered token → {status}")
        await delete_account(session, base_url, cookies)
    except Exception as e:
        failures.append(f"tampered token → ERROR: {e}")

    if failures:
        return TestResult("AUTH", "1.2 Invalid token", "FAIL",
                          "Non-401/403 responses: " + "; ".join(failures))
    return TestResult("AUTH", "1.2 Invalid token", "PASS",
                      "All invalid tokens return 401/403")


async def test_expired_session(session: aiohttp.ClientSession, base_url: str) -> TestResult:
    """1.3 Revoked session token must return 401."""
    try:
        user_data, cookies, email, password = await register(session, base_url)

        # Get session list to find session id
        resp = await session.get(f"{base_url}/api/auth/sessions", cookies=cookies)
        sessions = await resp.json(content_type=None)
        if not sessions:
            await delete_account(session, base_url, cookies)
            return TestResult("AUTH", "1.3 Expired session", "ERROR", "No sessions found after login")

        # Find the current session
        current = next((s for s in sessions if s.get("is_current")), sessions[0])
        session_id = current["id"]

        # Revoke it
        del_resp = await session.delete(
            f"{base_url}/api/auth/sessions/{session_id}",
            cookies=cookies,
        )
        if del_resp.status != 200:
            return TestResult("AUTH", "1.3 Expired session", "ERROR",
                              f"Failed to revoke session: {del_resp.status}")

        # Now the same cookie should be rejected
        status = await _req(session, "GET", f"{base_url}/api/auth/me", cookies=cookies)
        if status == 401:
            return TestResult("AUTH", "1.3 Expired session", "PASS",
                              "Revoked token correctly returns 401")
        return TestResult("AUTH", "1.3 Expired session", "FAIL",
                          f"Revoked token returns {status} instead of 401")
    except Exception as e:
        return TestResult("AUTH", "1.3 Expired session", "ERROR", str(e))


async def test_cross_user_access(session: aiohttp.ClientSession, base_url: str) -> TestResult:
    """1.4 User A cannot access or modify User B's sessions."""
    user_a_data, cookies_a, email_a, pass_a = None, None, None, None
    user_b_data, cookies_b, email_b, pass_b = None, None, None, None
    failures = []
    try:
        user_a_data, cookies_a, email_a, pass_a = await register(session, base_url)
        user_b_data, cookies_b, email_b, pass_b = await register(session, base_url)

        # Get user B's session id
        sessions_b_resp = await session.get(f"{base_url}/api/auth/sessions", cookies=cookies_b)
        sessions_b = await sessions_b_resp.json(content_type=None)
        if not sessions_b:
            return TestResult("AUTH", "1.4 Cross-user data access", "ERROR", "Could not get user B sessions")

        b_session_id = sessions_b[0]["id"]

        # User A tries to revoke user B's session — should get 404 (not found for this user)
        resp = await session.delete(
            f"{base_url}/api/auth/sessions/{b_session_id}",
            cookies=cookies_a,
        )
        if resp.status == 200:
            failures.append(f"User A deleted user B's session (session_id={b_session_id})")
        # 404 is expected (session not found for user A) — that's correct access control

        # User A's own sessions list should not include User B's sessions
        sessions_a_resp = await session.get(f"{base_url}/api/auth/sessions", cookies=cookies_a)
        sessions_a = await sessions_a_resp.json(content_type=None)
        b_session_ids = {s["id"] for s in sessions_b}
        leaked = [s["id"] for s in sessions_a if s["id"] in b_session_ids]
        if leaked:
            failures.append(f"User B's session IDs visible in user A's session list: {leaked}")

    except Exception as e:
        failures.append(f"ERROR: {e}")
    finally:
        if cookies_a:
            await delete_account(session, base_url, cookies_a, pass_a)
        if cookies_b:
            await delete_account(session, base_url, cookies_b, pass_b)

    if failures:
        return TestResult("AUTH", "1.4 Cross-user data access", "FAIL", "; ".join(failures))
    return TestResult("AUTH", "1.4 Cross-user data access", "PASS",
                      "Session isolation verified")


async def run(base_url: str, verbose: bool = False) -> list[TestResult]:
    results = []
    connector = aiohttp.TCPConnector(ssl=False)
    async with aiohttp.ClientSession(connector=connector) as session:
        results.append(await test_unauthenticated_access(session, base_url))
        results.append(await test_invalid_token(session, base_url))
        results.append(await test_expired_session(session, base_url))
        results.append(await test_cross_user_access(session, base_url))
    return results
