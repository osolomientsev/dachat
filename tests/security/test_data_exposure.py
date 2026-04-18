"""Test 6: Sensitive Data Exposure"""
import aiohttp
from helpers import (
    TestResult, register, delete_account, create_room, make_uid, DEFAULT_PASSWORD,
)

_SENSITIVE_FIELDS = {"password", "password_hash", "hash"}


def _check_no_sensitive(data: dict | list, context: str) -> list[str]:
    """Return list of violations: sensitive field names found in response."""
    violations = []
    items = data if isinstance(data, list) else [data]
    for item in items:
        if not isinstance(item, dict):
            continue
        for key in item:
            if key.lower() in _SENSITIVE_FIELDS:
                violations.append(f"{context}: field '{key}' present")
    return violations


async def test_password_not_returned(session: aiohttp.ClientSession, base_url: str) -> TestResult:
    """6.1 password_hash must never appear in API responses."""
    failures = []
    cookies = pass_ = None
    try:
        _, cookies, _, pass_ = await register(session, base_url)

        # GET /api/auth/me
        resp = await session.get(f"{base_url}/api/auth/me", cookies=cookies)
        data = await resp.json(content_type=None)
        failures.extend(_check_no_sensitive(data, "GET /api/auth/me"))

        # Create a room and check member list
        room_data, _ = await create_room(session, base_url, cookies)
        room_id = room_data["id"]
        members_resp = await session.get(f"{base_url}/api/rooms/{room_id}/members", cookies=cookies)
        members = await members_resp.json(content_type=None)
        failures.extend(_check_no_sensitive(members, "GET /api/rooms/{id}/members"))

        # Check register response (already parsed above, but let's do a fresh register)
        uid = make_uid()
        reg_resp = await session.post(f"{base_url}/api/auth/register", json={
            "username": f"expsec_{uid}",
            "email": f"expsec_{uid}@example.com",
            "password": DEFAULT_PASSWORD,
            "confirm_password": DEFAULT_PASSWORD,
        })
        reg_data = await reg_resp.json(content_type=None)
        reg_cookies = {k: v.value for k, v in reg_resp.cookies.items()}
        failures.extend(_check_no_sensitive(reg_data, "POST /api/auth/register"))
        await delete_account(session, base_url, reg_cookies, DEFAULT_PASSWORD)

    except Exception as e:
        failures.append(f"ERROR: {e}")
    finally:
        if cookies:
            await delete_account(session, base_url, cookies, pass_)

    if failures:
        return TestResult("EXPOSURE", "6.1 Password not exposed", "FAIL", "; ".join(failures))
    return TestResult("EXPOSURE", "6.1 Password not exposed", "PASS",
                      "No password/hash fields found in any response")


async def test_private_data_isolation(session: aiohttp.ClientSession, base_url: str) -> TestResult:
    """6.2 User A cannot see User B's private data (email, sessions)."""
    failures = []
    cookies_a = cookies_b = pass_a = pass_b = None
    try:
        user_b_data, cookies_b, email_b, pass_b = await register(session, base_url)
        _, cookies_a, _, pass_a = await register(session, base_url)

        # User A's session list must not contain user B's sessions
        sessions_a_resp = await session.get(f"{base_url}/api/auth/sessions", cookies=cookies_a)
        sessions_b_resp = await session.get(f"{base_url}/api/auth/sessions", cookies=cookies_b)
        sessions_a = await sessions_a_resp.json(content_type=None)
        sessions_b = await sessions_b_resp.json(content_type=None)
        b_session_ids = {s["id"] for s in sessions_b}
        leaked_sessions = [s["id"] for s in sessions_a if s["id"] in b_session_ids]
        if leaked_sessions:
            failures.append(f"User B's session IDs visible to user A: {leaked_sessions}")

        # User search must not return email
        search_resp = await session.get(
            f"{base_url}/api/users/search",
            params={"q": user_b_data.get("username", "")[:5]},
            cookies=cookies_a,
        )
        if search_resp.status == 200:
            search_results = await search_resp.json(content_type=None)
            for result in search_results:
                if "email" in result:
                    failures.append(f"Email field exposed in user search results")
                    break

        # Room members endpoint must not expose email
        room_data, _ = await create_room(session, base_url, cookies_a, visibility="public")
        room_id = room_data["id"]
        await session.post(f"{base_url}/api/rooms/{room_id}/join", cookies=cookies_b)
        members_resp = await session.get(
            f"{base_url}/api/rooms/{room_id}/members", cookies=cookies_a
        )
        members = await members_resp.json(content_type=None)
        for member in members:
            if "email" in member:
                failures.append("Email field exposed in room members list")
                break
            if any(f in member for f in _SENSITIVE_FIELDS):
                failures.append(f"Sensitive field in room members: {list(member.keys())}")
                break

    except Exception as e:
        failures.append(f"ERROR: {e}")
    finally:
        if cookies_a:
            await delete_account(session, base_url, cookies_a, pass_a)
        if cookies_b:
            await delete_account(session, base_url, cookies_b, pass_b)

    if failures:
        return TestResult("EXPOSURE", "6.2 Private data isolation", "FAIL", "; ".join(failures))
    return TestResult("EXPOSURE", "6.2 Private data isolation", "PASS",
                      "Email and session data correctly isolated between users")


async def test_deleted_user_cleanup(session: aiohttp.ClientSession, base_url: str) -> TestResult:
    """6.3 Deleted account is anonymized; original email/username no longer searchable."""
    failures = []
    try:
        uid = make_uid()
        username = f"todel_{uid}"
        email = f"todel_{uid}@example.com"

        reg_resp = await session.post(f"{base_url}/api/auth/register", json={
            "username": username,
            "email": email,
            "password": DEFAULT_PASSWORD,
            "confirm_password": DEFAULT_PASSWORD,
        })
        cookies = {k: v.value for k, v in reg_resp.cookies.items()}
        user_data = await reg_resp.json(content_type=None)

        # Delete the account
        del_resp = await session.delete(
            f"{base_url}/api/users/me",
            json={"password": DEFAULT_PASSWORD},
            cookies=cookies,
        )
        if del_resp.status != 200:
            return TestResult("EXPOSURE", "6.3 Deleted user cleanup", "ERROR",
                              f"Account deletion failed: {del_resp.status}")

        # Login with original credentials must fail (password_hash = 'DELETED')
        login_resp = await session.post(f"{base_url}/api/auth/login",
                                        json={"email": email, "password": DEFAULT_PASSWORD})
        if login_resp.status == 200:
            failures.append("Login with deleted account credentials succeeded (should fail)")

        # Original username should not appear in search results
        # (Need a helper user to search)
        _, helper_cookies, _, helper_pass = await register(session, base_url)
        search_resp = await session.get(
            f"{base_url}/api/users/search",
            params={"q": username[:8]},
            cookies=helper_cookies,
        )
        if search_resp.status == 200:
            results = await search_resp.json(content_type=None)
            if any(r.get("username") == username for r in results):
                failures.append(f"Deleted username '{username}' still visible in search")

        await delete_account(session, base_url, helper_cookies, helper_pass)

    except Exception as e:
        failures.append(f"ERROR: {e}")

    if failures:
        return TestResult("EXPOSURE", "6.3 Deleted user cleanup", "FAIL", "; ".join(failures))
    return TestResult("EXPOSURE", "6.3 Deleted user cleanup", "PASS",
                      "Deleted account anonymized; credentials no longer valid")


async def test_dev_endpoint_exposure(session: aiohttp.ClientSession, base_url: str) -> TestResult:
    """6.4 /api/dev/mailbox should be restricted in production (WARN if public)."""
    try:
        resp = await session.get(f"{base_url}/api/dev/mailbox")
        if resp.status == 200:
            return TestResult("EXPOSURE", "6.4 Dev endpoint access", "WARN",
                              "/api/dev/mailbox is publicly accessible without auth. "
                              "Recommendation: disable in production or require admin auth")
        if resp.status == 401:
            return TestResult("EXPOSURE", "6.4 Dev endpoint access", "PASS",
                              "/api/dev/mailbox requires authentication")
        if resp.status == 404:
            return TestResult("EXPOSURE", "6.4 Dev endpoint access", "PASS",
                              "/api/dev/mailbox not available (404)")
        return TestResult("EXPOSURE", "6.4 Dev endpoint access", "PASS",
                          f"/api/dev/mailbox returned {resp.status}")
    except Exception as e:
        return TestResult("EXPOSURE", "6.4 Dev endpoint access", "ERROR", str(e))


async def run(base_url: str, verbose: bool = False) -> list[TestResult]:
    results = []
    connector = aiohttp.TCPConnector(ssl=False)
    async with aiohttp.ClientSession(connector=connector) as session:
        results.append(await test_password_not_returned(session, base_url))
        results.append(await test_private_data_isolation(session, base_url))
        results.append(await test_deleted_user_cleanup(session, base_url))
        results.append(await test_dev_endpoint_exposure(session, base_url))
    return results
