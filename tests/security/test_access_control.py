"""Test 3: Access Control"""
import aiohttp
from helpers import (
    TestResult, register, delete_account, create_room, create_message,
    upload_file, make_friends, make_uid, DEFAULT_PASSWORD,
)


async def _status(session, method, url, **kwargs):
    async with getattr(session, method.lower())(url, **kwargs) as resp:
        return resp.status


async def test_non_member_room_access(session: aiohttp.ClientSession, base_url: str) -> TestResult:
    """3.1 Non-member cannot read messages, post, list members, or upload attachments."""
    failures = []
    cookies_a = cookies_b = pass_a = pass_b = None
    try:
        _, cookies_a, _, pass_a = await register(session, base_url)
        _, cookies_b, _, pass_b = await register(session, base_url)

        room_data, _ = await create_room(session, base_url, cookies_a, visibility="private")
        room_id = room_data["id"]
        msg_data, _ = await create_message(session, base_url, cookies_a, room_id)
        message_id = msg_data["id"]

        checks = [
            ("GET",    f"/api/messages/{room_id}"),
            ("POST",   f"/api/messages/{room_id}"),
            ("GET",    f"/api/rooms/{room_id}/members"),
            ("POST",   f"/api/messages/{room_id}/{message_id}/attachments"),
        ]
        for method, path in checks:
            kwargs = {"cookies": cookies_b}
            if method == "POST" and "attachments" not in path:
                kwargs["json"] = {"content": "test"}
            elif method == "POST" and "attachments" in path:
                data = aiohttp.FormData()
                data.add_field("file", b"x", filename="f.txt", content_type="text/plain")
                kwargs = {"cookies": cookies_b, "data": data}
            status = await _status(session, method, f"{base_url}{path}", **kwargs)
            if status != 403:
                failures.append(f"{method} {path} → {status} (expected 403)")

    except Exception as e:
        failures.append(f"ERROR: {e}")
    finally:
        if cookies_a:
            await delete_account(session, base_url, cookies_a, pass_a)
        if cookies_b:
            await delete_account(session, base_url, cookies_b, pass_b)

    if failures:
        return TestResult("ACCESS", "3.1 Non-member room access", "FAIL", "; ".join(failures))
    return TestResult("ACCESS", "3.1 Non-member room access", "PASS",
                      "All 4 endpoints return 403 for non-members")


async def test_banned_user_room_access(session: aiohttp.ClientSession, base_url: str) -> TestResult:
    """3.2 Banned user cannot access room resources."""
    failures = []
    cookies_a = cookies_b = pass_a = pass_b = None
    try:
        user_b_data, cookies_b, _, pass_b = await register(session, base_url)
        _, cookies_a, _, pass_a = await register(session, base_url)

        room_data, _ = await create_room(session, base_url, cookies_a, visibility="public")
        room_id = room_data["id"]

        # User B joins the room
        await session.post(f"{base_url}/api/rooms/{room_id}/join", cookies=cookies_b)

        # Create a message as user A (so attachment upload has a valid message_id)
        msg_data, _ = await create_message(session, base_url, cookies_a, room_id)
        message_id = msg_data["id"]

        # User A bans user B
        ban_resp = await session.post(
            f"{base_url}/api/rooms/{room_id}/members/{user_b_data['id']}/ban",
            cookies=cookies_a,
        )
        if ban_resp.status != 200:
            return TestResult("ACCESS", "3.2 Banned user room access", "ERROR",
                              f"Could not ban user: {ban_resp.status}")

        checks = [
            ("GET",  f"/api/messages/{room_id}"),
            ("POST", f"/api/messages/{room_id}"),
            ("GET",  f"/api/rooms/{room_id}/members"),
        ]
        for method, path in checks:
            kwargs = {"cookies": cookies_b}
            if method == "POST":
                kwargs["json"] = {"content": "banned test"}
            status = await _status(session, method, f"{base_url}{path}", **kwargs)
            if status != 403:
                failures.append(f"{method} {path} → {status} (expected 403)")

    except Exception as e:
        failures.append(f"ERROR: {e}")
    finally:
        if cookies_a:
            await delete_account(session, base_url, cookies_a, pass_a)
        if cookies_b:
            await delete_account(session, base_url, cookies_b, pass_b)

    if failures:
        return TestResult("ACCESS", "3.2 Banned user room access", "FAIL", "; ".join(failures))
    return TestResult("ACCESS", "3.2 Banned user room access", "PASS",
                      "Banned user correctly denied all room access")


async def test_admin_actions_by_member(session: aiohttp.ClientSession, base_url: str) -> TestResult:
    """3.3 Regular member cannot perform admin-only actions."""
    failures = []
    cookies_a = cookies_b = cookies_c = pass_a = pass_b = pass_c = None
    try:
        user_c_data, cookies_c, _, pass_c = await register(session, base_url)
        user_b_data, cookies_b, _, pass_b = await register(session, base_url)
        _, cookies_a, _, pass_a = await register(session, base_url)

        room_data, _ = await create_room(session, base_url, cookies_a, visibility="public")
        room_id = room_data["id"]

        # User B and C join as regular members
        await session.post(f"{base_url}/api/rooms/{room_id}/join", cookies=cookies_b)
        await session.post(f"{base_url}/api/rooms/{room_id}/join", cookies=cookies_c)

        # User B (regular member) tries admin-only actions
        admin_actions = [
            ("POST",   f"/api/rooms/{room_id}/members/{user_c_data['id']}/ban"),
            ("DELETE", f"/api/rooms/{room_id}/members/{user_c_data['id']}/ban"),
            ("POST",   f"/api/rooms/{room_id}/members/{user_c_data['id']}/make-admin"),
            ("DELETE", f"/api/rooms/{room_id}/members/{user_c_data['id']}/make-admin"),
            ("DELETE", f"/api/rooms/{room_id}"),
        ]
        for method, path in admin_actions:
            status = await _status(session, method, f"{base_url}{path}", cookies=cookies_b)
            if status != 403:
                failures.append(f"{method} {path} → {status} (expected 403)")

    except Exception as e:
        failures.append(f"ERROR: {e}")
    finally:
        if cookies_a:
            await delete_account(session, base_url, cookies_a, pass_a)
        if cookies_b:
            await delete_account(session, base_url, cookies_b, pass_b)
        if cookies_c:
            await delete_account(session, base_url, cookies_c, pass_c)

    if failures:
        return TestResult("ACCESS", "3.3 Admin actions by member", "FAIL", "; ".join(failures))
    return TestResult("ACCESS", "3.3 Admin actions by member", "PASS",
                      "All admin-only actions return 403 for regular members")


async def test_privilege_escalation(session: aiohttp.ClientSession, base_url: str) -> TestResult:
    """3.4 Privilege escalation attempts must be denied."""
    failures = []
    cookies_owner = cookies_member = pass_o = pass_m = None
    try:
        user_member_data, cookies_member, _, pass_m = await register(session, base_url)
        user_owner_data, cookies_owner, _, pass_o = await register(session, base_url)

        room_data, _ = await create_room(session, base_url, cookies_owner, visibility="public")
        room_id = room_data["id"]
        member_id = user_member_data["id"]
        owner_id = user_owner_data["id"]

        await session.post(f"{base_url}/api/rooms/{room_id}/join", cookies=cookies_member)

        # Regular member tries to make themselves admin
        s = await _status(session, "POST",
                          f"{base_url}/api/rooms/{room_id}/members/{member_id}/make-admin",
                          cookies=cookies_member)
        if s != 403:
            failures.append(f"Self-promote to admin → {s} (expected 403)")

        # Regular member tries to delete the room
        s = await _status(session, "DELETE",
                          f"{base_url}/api/rooms/{room_id}",
                          cookies=cookies_member)
        if s != 403:
            failures.append(f"Member delete room → {s} (expected 403)")

        # Promote member to admin first, then try to demote the owner
        await session.post(
            f"{base_url}/api/rooms/{room_id}/members/{member_id}/make-admin",
            cookies=cookies_owner,
        )
        s = await _status(session, "DELETE",
                          f"{base_url}/api/rooms/{room_id}/members/{owner_id}/make-admin",
                          cookies=cookies_member)
        if s not in (400, 403):
            failures.append(f"Admin demoting owner → {s} (expected 400 or 403)")

    except Exception as e:
        failures.append(f"ERROR: {e}")
    finally:
        if cookies_owner:
            await delete_account(session, base_url, cookies_owner, pass_o)
        if cookies_member:
            await delete_account(session, base_url, cookies_member, pass_m)

    if failures:
        return TestResult("ACCESS", "3.4 Privilege escalation", "FAIL", "; ".join(failures))
    return TestResult("ACCESS", "3.4 Privilege escalation", "PASS",
                      "All privilege escalation attempts correctly denied")


async def test_dm_access_control(session: aiohttp.ClientSession, base_url: str) -> TestResult:
    """3.5 DM access control: non-friends and banned users cannot send DMs."""
    failures = []
    cookies_a = cookies_b = pass_a = pass_b = None
    try:
        user_b_data, cookies_b, _, pass_b = await register(session, base_url)
        user_a_data, cookies_a, _, pass_a = await register(session, base_url)

        # Non-friends: A tries to DM B → 403
        s = await _status(
            session, "POST",
            f"{base_url}/api/personal/{user_b_data['id']}/messages",
            json={"content": "hello"},
            cookies=cookies_a,
        )
        if s != 403:
            failures.append(f"Non-friend DM A→B → {s} (expected 403)")

        # Make A and B friends
        username_b_resp = await session.get(f"{base_url}/api/auth/me", cookies=cookies_b)
        user_b_info = await username_b_resp.json(content_type=None)
        await make_friends(session, base_url, cookies_a, cookies_b, user_b_info["username"])

        # Verify they can DM now
        s = await _status(
            session, "POST",
            f"{base_url}/api/personal/{user_b_data['id']}/messages",
            json={"content": "hi friend"},
            cookies=cookies_a,
        )
        if s not in (200, 201):
            failures.append(f"Friends DM A→B → {s} (expected 200/201)")

        # A bans B (removes friendship)
        await session.post(f"{base_url}/api/users/{user_b_data['id']}/ban", cookies=cookies_a)

        # B tries to DM A → 403 (no longer friends, and B is banned by A)
        s = await _status(
            session, "POST",
            f"{base_url}/api/personal/{user_a_data['id']}/messages",
            json={"content": "still here"},
            cookies=cookies_b,
        )
        if s != 403:
            failures.append(f"After ban, DM B→A → {s} (expected 403)")

    except Exception as e:
        failures.append(f"ERROR: {e}")
    finally:
        if cookies_a:
            await delete_account(session, base_url, cookies_a, pass_a)
        if cookies_b:
            await delete_account(session, base_url, cookies_b, pass_b)

    if failures:
        return TestResult("ACCESS", "3.5 DM access control", "FAIL", "; ".join(failures))
    return TestResult("ACCESS", "3.5 DM access control", "PASS",
                      "DM access correctly restricted to friends; ban prevents messaging")


async def test_attachment_access_control(session: aiohttp.ClientSession, base_url: str) -> TestResult:
    """3.6 Non-members and banned users cannot download attachments."""
    failures = []
    cookies_a = cookies_b = cookies_c = pass_a = pass_b = pass_c = None
    try:
        user_c_data, cookies_c, _, pass_c = await register(session, base_url)
        user_b_data, cookies_b, _, pass_b = await register(session, base_url)
        _, cookies_a, _, pass_a = await register(session, base_url)

        room_data, _ = await create_room(session, base_url, cookies_a, visibility="public")
        room_id = room_data["id"]

        # User B joins, uploads a file
        await session.post(f"{base_url}/api/rooms/{room_id}/join", cookies=cookies_b)
        msg_data, _ = await create_message(session, base_url, cookies_b, room_id)
        message_id = msg_data["id"]
        att_data, att_status = await upload_file(
            session, base_url, cookies_b, room_id, message_id,
            filename="test.txt", content=b"secret content", mime_type="text/plain",
        )
        if att_status not in (200, 201):
            return TestResult("ACCESS", "3.6 Attachment access control", "ERROR",
                              f"Could not upload attachment: {att_status}")
        attachment_id = att_data["id"]

        # User C (never a member) tries to download → 403
        s = await _status(session, "GET",
                          f"{base_url}/api/attachments/{attachment_id}",
                          cookies=cookies_c)
        if s != 403:
            failures.append(f"Non-member download → {s} (expected 403)")

        # User C joins, then gets banned, then tries to download → 403
        await session.post(f"{base_url}/api/rooms/{room_id}/join", cookies=cookies_c)
        await session.post(
            f"{base_url}/api/rooms/{room_id}/members/{user_c_data['id']}/ban",
            cookies=cookies_a,
        )
        s = await _status(session, "GET",
                          f"{base_url}/api/attachments/{attachment_id}",
                          cookies=cookies_c)
        if s != 403:
            failures.append(f"Banned user download → {s} (expected 403)")

    except Exception as e:
        failures.append(f"ERROR: {e}")
    finally:
        if cookies_a:
            await delete_account(session, base_url, cookies_a, pass_a)
        if cookies_b:
            await delete_account(session, base_url, cookies_b, pass_b)
        if cookies_c:
            await delete_account(session, base_url, cookies_c, pass_c)

    if failures:
        return TestResult("ACCESS", "3.6 Attachment access control", "FAIL", "; ".join(failures))
    return TestResult("ACCESS", "3.6 Attachment access control", "PASS",
                      "Attachment access correctly restricted to room members")


async def run(base_url: str, verbose: bool = False) -> list[TestResult]:
    results = []
    connector = aiohttp.TCPConnector(ssl=False)
    async with aiohttp.ClientSession(connector=connector) as session:
        results.append(await test_non_member_room_access(session, base_url))
        results.append(await test_banned_user_room_access(session, base_url))
        results.append(await test_admin_actions_by_member(session, base_url))
        results.append(await test_privilege_escalation(session, base_url))
        results.append(await test_dm_access_control(session, base_url))
        results.append(await test_attachment_access_control(session, base_url))
    return results
