import asyncio
import json
from datetime import datetime

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from database import get_pool
from services.rooms import is_member

router = APIRouter()


def _json_default(obj):
    if isinstance(obj, datetime):
        return obj.isoformat()
    return str(obj)


class ConnectionManager:
    def __init__(self):
        # room_id -> user_id -> list[WebSocket]
        self.connections: dict[int, dict[int, list[WebSocket]]] = {}
        # user_id -> {status, last_active, tab_count, username}
        self.presence: dict[int, dict] = {}

    def _count_user_connections(self, user_id: int) -> int:
        return sum(
            len(wsl)
            for room_conns in self.connections.values()
            for uid, wsl in room_conns.items()
            if uid == user_id
        )

    async def connect(self, websocket: WebSocket, room_id: int, user_id: int, username: str):
        room_conns = self.connections.setdefault(room_id, {})
        room_conns.setdefault(user_id, []).append(websocket)

        self.presence[user_id] = {
            "status": "online",
            "last_active": datetime.utcnow(),
            "tab_count": self._count_user_connections(user_id),
            "username": username,
        }

        await self.broadcast_to_room(room_id, {
            "type": "presence_update",
            "user_id": user_id,
            "username": username,
            "status": "online",
        })

        # Send current status of all other room members to the new connection
        # so the joining tab doesn't show everyone as offline until next event.
        for uid, wsl in list(self.connections.get(room_id, {}).items()):
            if uid == user_id or not wsl:
                continue
            info = self.presence.get(uid)
            if not info:
                continue
            try:
                await websocket.send_text(json.dumps({
                    "type": "presence_update",
                    "user_id": uid,
                    "username": info.get("username", ""),
                    "status": info.get("status", "online"),
                }, default=_json_default))
            except Exception:
                pass

    async def disconnect(self, websocket: WebSocket, room_id: int, user_id: int):
        room_conns = self.connections.get(room_id, {})
        user_wsl = room_conns.get(user_id, [])
        if websocket in user_wsl:
            user_wsl.remove(websocket)
        if not user_wsl:
            room_conns.pop(user_id, None)
        if not room_conns:
            self.connections.pop(room_id, None)

        total = self._count_user_connections(user_id)
        info = self.presence.get(user_id, {})
        status = "offline" if total == 0 else info.get("status", "online")
        username = info.get("username", "")

        if total == 0:
            self.presence.pop(user_id, None)
        else:
            info["tab_count"] = total

        await self.broadcast_to_room(room_id, {
            "type": "presence_update",
            "user_id": user_id,
            "username": username,
            "status": status,
        })

    async def broadcast_to_room(self, room_id: int, message: dict):
        room_conns = self.connections.get(room_id, {})
        text = json.dumps(message, default=_json_default)
        for wsl in list(room_conns.values()):
            for ws in list(wsl):
                try:
                    await ws.send_text(text)
                except Exception:
                    pass

    async def send_to_user(self, user_id: int, message: dict):
        text = json.dumps(message, default=_json_default)
        for room_conns in self.connections.values():
            for ws in list(room_conns.get(user_id, [])):
                try:
                    await ws.send_text(text)
                except Exception:
                    pass


manager = ConnectionManager()


async def _ping_loop(ws: WebSocket):
    try:
        while True:
            await asyncio.sleep(30)
            await ws.send_text(json.dumps({"type": "ping"}))
    except Exception:
        pass


_GLOBAL_ROOM = 0  # sentinel room id for non-room user connections


@router.websocket("/ws/global")
async def websocket_global(websocket: WebSocket):
    await websocket.accept()

    db = await get_pool()

    token = websocket.cookies.get("session_token")
    if not token:
        await websocket.close(code=4003, reason="Unauthorized")
        return

    user = await db.fetchrow(
        """
        SELECT u.* FROM users u
        JOIN sessions s ON s.user_id = u.id
        WHERE s.token = $1 AND s.is_active = TRUE
        """,
        token,
    )
    if not user:
        await websocket.close(code=4003, reason="Unauthorized")
        return

    # Register in the manager so send_to_user works even outside a room.
    # Skip presence broadcast — this connection is invisible to rooms.
    room_conns = manager.connections.setdefault(_GLOBAL_ROOM, {})
    room_conns.setdefault(user["id"], []).append(websocket)

    ping_task = asyncio.create_task(_ping_loop(websocket))
    try:
        while True:
            text = await websocket.receive_text()
            try:
                msg = json.loads(text)
                if msg.get("type") == "ping":
                    await websocket.send_text(json.dumps({"type": "pong"}))
            except json.JSONDecodeError:
                pass
    except (WebSocketDisconnect, RuntimeError):
        pass
    finally:
        ping_task.cancel()
        try:
            await ping_task
        except asyncio.CancelledError:
            pass
        conns = manager.connections.get(_GLOBAL_ROOM, {})
        wsl = conns.get(user["id"], [])
        if websocket in wsl:
            wsl.remove(websocket)
        if not wsl:
            conns.pop(user["id"], None)
        if not conns:
            manager.connections.pop(_GLOBAL_ROOM, None)


@router.websocket("/ws/{room_id}")
async def websocket_endpoint(websocket: WebSocket, room_id: int):
    await websocket.accept()

    db = await get_pool()

    token = websocket.cookies.get("session_token")
    if not token:
        await websocket.close(code=4003, reason="Unauthorized")
        return

    user = await db.fetchrow(
        """
        SELECT u.* FROM users u
        JOIN sessions s ON s.user_id = u.id
        WHERE s.token = $1 AND s.is_active = TRUE
        """,
        token,
    )
    if not user:
        await websocket.close(code=4003, reason="Unauthorized")
        return

    if not await is_member(db, room_id, user["id"]):
        await websocket.close(code=4003, reason="Not a member")
        return

    await manager.connect(websocket, room_id, user["id"], user["username"])
    ping_task = asyncio.create_task(_ping_loop(websocket))

    try:
        while True:
            text = await websocket.receive_text()
            try:
                msg = json.loads(text)
            except json.JSONDecodeError:
                continue

            msg_type = msg.get("type")

            if msg_type == "ping":
                await websocket.send_text(json.dumps({"type": "pong"}))

            elif msg_type == "typing":
                await manager.broadcast_to_room(room_id, {
                    "type": "typing",
                    "user_id": user["id"],
                    "username": user["username"],
                })

            elif msg_type == "afk":
                if user["id"] in manager.presence:
                    manager.presence[user["id"]]["status"] = "afk"
                await manager.broadcast_to_room(room_id, {
                    "type": "presence_update",
                    "user_id": user["id"],
                    "username": user["username"],
                    "status": "afk",
                })

            elif msg_type == "active":
                if user["id"] in manager.presence:
                    manager.presence[user["id"]]["status"] = "online"
                await manager.broadcast_to_room(room_id, {
                    "type": "presence_update",
                    "user_id": user["id"],
                    "username": user["username"],
                    "status": "online",
                })

    except (WebSocketDisconnect, RuntimeError):
        pass
    finally:
        ping_task.cancel()
        try:
            await ping_task
        except asyncio.CancelledError:
            pass
        await manager.disconnect(websocket, room_id, user["id"])
