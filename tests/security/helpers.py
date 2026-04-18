"""Shared helpers for security tests."""
import uuid
from dataclasses import dataclass, field
from typing import Optional

import aiohttp

DEFAULT_PASSWORD = "SecurePass123!"


@dataclass
class TestResult:
    category: str
    name: str
    status: str  # PASS | FAIL | WARN | ERROR
    detail: str = ""


def make_uid() -> str:
    return uuid.uuid4().hex[:10]


def cookie_jar(cookies: dict) -> aiohttp.CookieJar:
    jar = aiohttp.CookieJar(unsafe=True)
    return jar


def cookies_to_dict(resp: aiohttp.ClientResponse) -> dict:
    return {k: v.value for k, v in resp.cookies.items()}


async def register(
    session: aiohttp.ClientSession,
    base_url: str,
    username: Optional[str] = None,
    password: str = DEFAULT_PASSWORD,
) -> tuple:
    """Register a new test user. Returns (user_data, cookies, email, password)."""
    uid = make_uid()
    if username is None:
        username = f"sec_{uid}"
    email = f"sec_{uid}@example.com"
    resp = await session.post(
        f"{base_url}/api/auth/register",
        json={
            "username": username,
            "email": email,
            "password": password,
            "confirm_password": password,
        },
    )
    data = await resp.json(content_type=None)
    cookies = cookies_to_dict(resp)
    return data, cookies, email, password


async def login(
    session: aiohttp.ClientSession,
    base_url: str,
    email: str,
    password: str,
) -> tuple:
    """Login. Returns (status_code, cookies)."""
    resp = await session.post(
        f"{base_url}/api/auth/login",
        json={"email": email, "password": password},
    )
    return resp.status, cookies_to_dict(resp)


async def delete_account(
    session: aiohttp.ClientSession,
    base_url: str,
    cookies: dict,
    password: str = DEFAULT_PASSWORD,
) -> None:
    """Delete account (best-effort cleanup)."""
    try:
        await session.delete(
            f"{base_url}/api/users/me",
            json={"password": password},
            cookies=cookies,
        )
    except Exception:
        pass


async def create_room(
    session: aiohttp.ClientSession,
    base_url: str,
    cookies: dict,
    name: Optional[str] = None,
    visibility: str = "public",
) -> tuple:
    """Create a room. Returns (room_data, status_code)."""
    if name is None:
        name = f"sec_room_{make_uid()}"
    resp = await session.post(
        f"{base_url}/api/rooms",
        json={"name": name, "description": "security test", "visibility": visibility},
        cookies=cookies,
    )
    return await resp.json(content_type=None), resp.status


async def create_message(
    session: aiohttp.ClientSession,
    base_url: str,
    cookies: dict,
    room_id: int,
    content: str = "security test message",
) -> tuple:
    """Post a message. Returns (msg_data, status_code)."""
    resp = await session.post(
        f"{base_url}/api/messages/{room_id}",
        json={"content": content},
        cookies=cookies,
    )
    return await resp.json(content_type=None), resp.status


async def make_friends(
    session: aiohttp.ClientSession,
    base_url: str,
    cookies_a: dict,
    cookies_b: dict,
    username_b: str,
) -> None:
    """Make users A and B friends (A sends request, B accepts)."""
    resp = await session.post(
        f"{base_url}/api/friends/request",
        json={"username": username_b},
        cookies=cookies_a,
    )
    requests_resp = await session.get(
        f"{base_url}/api/friends/requests",
        cookies=cookies_b,
    )
    requests = await requests_resp.json(content_type=None)
    if requests:
        fid = requests[0]["id"]
        await session.post(
            f"{base_url}/api/friends/requests/{fid}/accept",
            cookies=cookies_b,
        )


async def upload_file(
    session: aiohttp.ClientSession,
    base_url: str,
    cookies: dict,
    room_id: int,
    message_id: int,
    filename: str,
    content: bytes,
    mime_type: str = "application/octet-stream",
) -> tuple:
    """Upload an attachment. Returns (response_data, status_code)."""
    data = aiohttp.FormData()
    data.add_field("file", content, filename=filename, content_type=mime_type)
    resp = await session.post(
        f"{base_url}/api/messages/{room_id}/{message_id}/attachments",
        data=data,
        cookies=cookies,
    )
    return await resp.json(content_type=None), resp.status
