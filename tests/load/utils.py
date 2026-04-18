"""Shared helpers for DAChat load tests."""

import uuid
import json
import time

import aiohttp
import websockets


def new_session() -> aiohttp.ClientSession:
    return aiohttp.ClientSession(cookie_jar=aiohttp.CookieJar(unsafe=True))


def make_ws_url(base_url: str, path: str) -> str:
    return base_url.replace("https://", "wss://").replace("http://", "ws://") + path


async def register(session: aiohttp.ClientSession, base_url: str, prefix: str = "lt") -> tuple[int, str, str]:
    """Register a new user. Returns (user_id, username, session_token)."""
    uid = uuid.uuid4().hex[:8]
    username = f"{prefix}_{uid}"
    email = f"{username}@example.com"
    password = "Test1234!"
    async with session.post(
        f"{base_url}/api/auth/register",
        json={
            "username": username,
            "email": email,
            "password": password,
            "confirm_password": password,
        },
    ) as resp:
        if resp.status not in (200, 201):
            raise RuntimeError(f"register {username}: HTTP {resp.status} — {await resp.text()}")
        cookie = resp.cookies.get("session_token")
        if not cookie:
            raise RuntimeError(f"register {username}: no session_token in response")
        data = await resp.json()
        return data["id"], username, cookie.value


async def logout(session: aiohttp.ClientSession, base_url: str) -> None:
    try:
        async with session.post(f"{base_url}/api/auth/logout"):
            pass
    except Exception:
        pass


async def create_public_room(session: aiohttp.ClientSession, base_url: str) -> int:
    name = f"lt_{uuid.uuid4().hex[:10]}"
    async with session.post(
        f"{base_url}/api/rooms",
        json={"name": name, "description": "", "visibility": "public"},
    ) as resp:
        if resp.status not in (200, 201):
            raise RuntimeError(f"create_room: HTTP {resp.status} — {await resp.text()}")
        return (await resp.json())["id"]


async def join_room(session: aiohttp.ClientSession, base_url: str, room_id: int) -> None:
    async with session.post(f"{base_url}/api/rooms/{room_id}/join") as resp:
        if resp.status not in (200, 201):
            raise RuntimeError(f"join_room {room_id}: HTTP {resp.status} — {await resp.text()}")


async def post_message(session: aiohttp.ClientSession, base_url: str, room_id: int, content: str) -> dict:
    async with session.post(
        f"{base_url}/api/messages/{room_id}",
        json={"content": content},
    ) as resp:
        if resp.status not in (200, 201):
            raise RuntimeError(f"post_message: HTTP {resp.status} — {await resp.text()}")
        return await resp.json()


async def open_ws(base_url: str, room_id: int, token: str):
    """Open a WebSocket to /ws/{room_id}. Caller must close explicitly."""
    url = make_ws_url(base_url, f"/ws/{room_id}")
    return await websockets.connect(
        url,
        extra_headers={"Cookie": f"session_token={token}"},
        ping_interval=None,
    )


def percentile(values: list[float], p: float) -> float:
    if not values:
        return 0.0
    s = sorted(values)
    k = (len(s) - 1) * p / 100
    lo = int(k)
    hi = min(lo + 1, len(s) - 1)
    return s[lo] + (s[hi] - s[lo]) * (k - lo)
