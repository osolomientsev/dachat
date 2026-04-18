"""Test 4: Input Validation"""
import aiohttp
from helpers import (
    TestResult, register, delete_account, create_room, create_message,
    upload_file, make_uid, DEFAULT_PASSWORD,
)

# Actual backend limit from messages.py: len(content) > 3000
MSG_LIMIT = 3000
# From config.py
IMAGE_LIMIT = 3145728   # 3MB
FILE_LIMIT  = 20971520  # 20MB


async def test_message_size_limit(session: aiohttp.ClientSession, base_url: str) -> TestResult:
    """4.1 Message size limits are enforced."""
    failures = []
    cookies = pass_ = None
    try:
        _, cookies, _, pass_ = await register(session, base_url)
        room_data, _ = await create_room(session, base_url, cookies)
        room_id = room_data["id"]

        cases = [
            ("x" * MSG_LIMIT,       [200, 201], f"Exactly {MSG_LIMIT} chars"),
            ("x" * (MSG_LIMIT + 1), [400],      f"{MSG_LIMIT+1} chars (over limit)"),
            ("x" * 100_000,         [400],      "100 000 chars (far over limit)"),
            ("",                    [400, 422], "Empty message"),
            ("   ",                 [400],      "Whitespace-only message"),
        ]
        for content, expected_statuses, label in cases:
            resp = await session.post(
                f"{base_url}/api/messages/{room_id}",
                json={"content": content},
                cookies=cookies,
            )
            if resp.status not in expected_statuses:
                failures.append(f"{label}: got {resp.status}, expected one of {expected_statuses}")

    except Exception as e:
        failures.append(f"ERROR: {e}")
    finally:
        if cookies:
            await delete_account(session, base_url, cookies, pass_)

    if failures:
        return TestResult("VALIDATE", "4.1 Message size limit", "FAIL", "; ".join(failures))
    return TestResult("VALIDATE", "4.1 Message size limit", "PASS",
                      f"Size limits enforced at {MSG_LIMIT} chars")


async def test_file_size_limits(session: aiohttp.ClientSession, base_url: str) -> TestResult:
    """4.2 File size limits: 3MB for images, 20MB for general files."""
    failures = []
    cookies = pass_ = None
    try:
        _, cookies, _, pass_ = await register(session, base_url)
        room_data, _ = await create_room(session, base_url, cookies)
        room_id = room_data["id"]
        msg_data, _ = await create_message(session, base_url, cookies, room_id)
        message_id = msg_data["id"]

        # Image: exactly at limit → 200; one byte over → 400/413
        exact_image = b"\xff\xd8\xff" + b"\x00" * (IMAGE_LIMIT - 3)  # JPEG-ish header
        resp_data, status = await upload_file(
            session, base_url, cookies, room_id, message_id,
            filename="test.jpg", content=exact_image, mime_type="image/jpeg",
        )
        if status not in (200, 201):
            failures.append(f"Image at exactly {IMAGE_LIMIT} bytes → {status} (expected 200/201)")

        over_image = exact_image + b"\x00"
        _, status = await upload_file(
            session, base_url, cookies, room_id, message_id,
            filename="toobig.jpg", content=over_image, mime_type="image/jpeg",
        )
        if status not in (400, 413):
            failures.append(f"Image at {IMAGE_LIMIT+1} bytes → {status} (expected 400/413)")

        # General file: exactly at limit → 200; one byte over → 400/413
        exact_file = b"\x00" * FILE_LIMIT
        _, status = await upload_file(
            session, base_url, cookies, room_id, message_id,
            filename="test.bin", content=exact_file, mime_type="application/octet-stream",
        )
        if status not in (200, 201):
            failures.append(f"File at exactly {FILE_LIMIT} bytes → {status} (expected 200/201)")

        over_file = exact_file + b"\x00"
        _, status = await upload_file(
            session, base_url, cookies, room_id, message_id,
            filename="toobig.bin", content=over_file, mime_type="application/octet-stream",
        )
        if status not in (400, 413):
            failures.append(f"File at {FILE_LIMIT+1} bytes → {status} (expected 400/413)")

    except Exception as e:
        failures.append(f"ERROR: {e}")
    finally:
        if cookies:
            await delete_account(session, base_url, cookies, pass_)

    if failures:
        return TestResult("VALIDATE", "4.2 File size limits", "FAIL", "; ".join(failures))
    return TestResult("VALIDATE", "4.2 File size limits", "PASS",
                      f"Image limit {IMAGE_LIMIT//1024//1024}MB and file limit {FILE_LIMIT//1024//1024}MB enforced")


async def test_registration_validation(session: aiohttp.ClientSession, base_url: str) -> TestResult:
    """4.3 Registration input validation."""
    failures = []
    uid = make_uid()

    async def attempt(payload: dict) -> int:
        resp = await session.post(f"{base_url}/api/auth/register", json=payload)
        return resp.status

    def base(override: dict) -> dict:
        return {
            "username": f"valid_{make_uid()[:8]}",
            "email": f"valid_{make_uid()}@example.com",
            "password": DEFAULT_PASSWORD,
            "confirm_password": DEFAULT_PASSWORD,
            **override,
        }

    try:
        cases = [
            (base({"email": "notanemail"}),                                [400, 422], "Email without @"),
            (base({"username": "has space"}),                              [400, 422], "Username with spaces"),
            (base({"username": ""}),                                       [400, 422], "Empty username"),
            (base({"password": "abc", "confirm_password": "abc"}),         [400],      "Password < 6 chars"),
            (base({"username": f"valid_{uid[:8]}", "email": "dup@t.local",
                   "password": DEFAULT_PASSWORD, "confirm_password": DEFAULT_PASSWORD}), None, "__register_first"),
        ]

        first_email = f"dup_{uid}@example.com"
        first_user = f"dupuser_{uid[:8]}"
        first_password = DEFAULT_PASSWORD

        # Register canonical user for duplicate tests
        dup_resp = await session.post(f"{base_url}/api/auth/register", json={
            "username": first_user,
            "email": first_email,
            "password": first_password,
            "confirm_password": first_password,
        })
        dup_cookies = {k: v.value for k, v in dup_resp.cookies.items()}

        # Duplicate email
        s = await attempt(base({"email": first_email, "username": f"other_{make_uid()[:6]}"}))
        if s != 409:
            failures.append(f"Duplicate email → {s} (expected 409)")

        # Duplicate username
        s = await attempt(base({"username": first_user, "email": f"other_{make_uid()}@example.com"}))
        if s != 409:
            failures.append(f"Duplicate username → {s} (expected 409)")

        # Clean up duplicate user
        await delete_account(session, base_url, dup_cookies, first_password)

        # Validate all other bad inputs
        for payload, expected, label in cases:
            if expected is None:
                continue
            s = await attempt(payload)
            if s not in expected:
                failures.append(f"{label} → {s} (expected one of {expected})")

    except Exception as e:
        failures.append(f"ERROR: {e}")

    if failures:
        return TestResult("VALIDATE", "4.3 Registration validation", "FAIL", "; ".join(failures))
    return TestResult("VALIDATE", "4.3 Registration validation", "PASS",
                      "All registration validation rules enforced")


async def test_room_name_validation(session: aiohttp.ClientSession, base_url: str) -> TestResult:
    """4.4 Room name validation."""
    failures = []
    cookies = pass_ = None
    try:
        _, cookies, _, pass_ = await register(session, base_url)

        # Create one room for duplicate name test
        existing_name = f"sec_room_{make_uid()}"
        await session.post(
            f"{base_url}/api/rooms",
            json={"name": existing_name, "description": "", "visibility": "public"},
            cookies=cookies,
        )

        cases = [
            ({"name": "",                       "visibility": "public"}, [400, 422], "Empty room name"),
            ({"name": "x" * 51,                 "visibility": "public"}, [400],      "Room name > 50 chars"),
            ({"name": existing_name,             "visibility": "public"}, [409],      "Duplicate room name"),
            ({"name": "   ",                     "visibility": "public"}, [400],      "Whitespace-only name"),
            ({"name": "a",                       "visibility": "public"}, [400],      "Room name too short (1 char)"),
        ]
        for body, expected, label in cases:
            resp = await session.post(
                f"{base_url}/api/rooms",
                json={**body, "description": ""},
                cookies=cookies,
            )
            if resp.status not in expected:
                failures.append(f"{label} → {resp.status} (expected one of {expected})")

    except Exception as e:
        failures.append(f"ERROR: {e}")
    finally:
        if cookies:
            await delete_account(session, base_url, cookies, pass_)

    if failures:
        return TestResult("VALIDATE", "4.4 Room name validation", "FAIL", "; ".join(failures))
    return TestResult("VALIDATE", "4.4 Room name validation", "PASS",
                      "All room name validation rules enforced")


async def run(base_url: str, verbose: bool = False) -> list[TestResult]:
    results = []
    connector = aiohttp.TCPConnector(ssl=False)
    async with aiohttp.ClientSession(connector=connector) as session:
        results.append(await test_message_size_limit(session, base_url))
        results.append(await test_file_size_limits(session, base_url))
        results.append(await test_registration_validation(session, base_url))
        results.append(await test_room_name_validation(session, base_url))
    return results
