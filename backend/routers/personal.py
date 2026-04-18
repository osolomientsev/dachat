from typing import Optional

from fastapi import APIRouter, HTTPException, Query, Request

from database import get_pool
from models import MessageCreate
from services.auth import get_current_user
from routers.ws import manager
from routers.messages import _MSG_SELECT, _fetch_message_by_id, _fetch_messages_bulk

router = APIRouter()


async def _get_or_create_personal_room(db, user_id_a: int, user_id_b: int) -> dict:
    min_id = min(user_id_a, user_id_b)
    max_id = max(user_id_a, user_id_b)
    room_name = f"personal_{min_id}_{max_id}"

    room = await db.fetchrow("SELECT * FROM rooms WHERE name = $1", room_name)
    if room:
        return dict(room)

    async with db.acquire() as conn:
        async with conn.transaction():
            room = await conn.fetchrow(
                "INSERT INTO rooms (name, visibility, owner_id) VALUES ($1, 'personal', NULL) RETURNING *",
                room_name,
            )
            await conn.execute(
                "INSERT INTO room_members (room_id, user_id, role) VALUES ($1, $2, 'member'), ($1, $3, 'member')",
                room["id"], user_id_a, user_id_b,
            )
    return dict(room)


async def _check_friendship(db, user_id: int, target_id: int):
    f = await db.fetchrow(
        """
        SELECT id FROM friendships
        WHERE ((requester_id = $1 AND receiver_id = $2)
            OR (requester_id = $2 AND receiver_id = $1))
          AND status = 'accepted'
        """,
        user_id, target_id,
    )
    return f is not None


async def _check_banned(db, user_id: int, target_id: int) -> bool:
    row = await db.fetchrow(
        """
        SELECT id FROM user_bans
        WHERE (banner_id = $1 AND banned_id = $2)
           OR (banner_id = $2 AND banned_id = $1)
        """,
        user_id, target_id,
    )
    return row is not None


@router.get("/personal")
async def list_personal_conversations(request: Request):
    db = await get_pool()
    user = await get_current_user(request, db)

    rows = await db.fetch(
        """
        SELECT r.id AS room_id,
               rm2.user_id AS other_user_id,
               u.username AS other_username
        FROM rooms r
        JOIN room_members rm ON rm.room_id = r.id AND rm.user_id = $1
        JOIN room_members rm2 ON rm2.room_id = r.id AND rm2.user_id != $1
        JOIN users u ON u.id = rm2.user_id
        WHERE r.visibility = 'personal'
        ORDER BY r.created_at DESC
        """,
        user["id"],
    )

    result = []
    for row in rows:
        other_id = row["other_user_id"]
        presence = manager.presence.get(other_id, {})

        last_msg_row = await db.fetchrow(
            """
            SELECT m.id, m.content, m.user_id, u.username, m.created_at
            FROM messages m
            LEFT JOIN users u ON u.id = m.user_id
            WHERE m.room_id = $1 AND m.is_deleted = FALSE
            ORDER BY m.id DESC LIMIT 1
            """,
            row["room_id"],
        )
        last_message = dict(last_msg_row) if last_msg_row else None

        read_row = await db.fetchrow(
            "SELECT last_read_message_id FROM message_reads WHERE user_id = $1 AND room_id = $2",
            user["id"], row["room_id"],
        )
        if read_row and read_row["last_read_message_id"]:
            unread = await db.fetchval(
                "SELECT COUNT(*) FROM messages WHERE room_id = $1 AND id > $2 AND is_deleted = FALSE",
                row["room_id"], read_row["last_read_message_id"],
            )
        else:
            unread = await db.fetchval(
                "SELECT COUNT(*) FROM messages WHERE room_id = $1 AND is_deleted = FALSE",
                row["room_id"],
            )

        result.append({
            "user_id": other_id,
            "username": row["other_username"],
            "status": presence.get("status", "offline"),
            "last_message": last_message,
            "unread_count": unread or 0,
        })

    return result


@router.get("/personal/{user_id}/info")
async def get_personal_room_info(user_id: int, request: Request):
    db = await get_pool()
    user = await get_current_user(request, db)

    if user_id == user["id"]:
        raise HTTPException(status_code=400, detail="Cannot message yourself")

    is_friends = await _check_friendship(db, user["id"], user_id)
    if not is_friends:
        min_id = min(user["id"], user_id)
        max_id = max(user["id"], user_id)
        room = await db.fetchrow(
            "SELECT id FROM rooms WHERE name = $1 AND visibility = 'personal'",
            f"personal_{min_id}_{max_id}",
        )
        if not room:
            raise HTTPException(status_code=403, detail="You are not friends with this user")
        return {"room_id": room["id"]}

    room = await _get_or_create_personal_room(db, user["id"], user_id)
    return {"room_id": room["id"]}


@router.get("/personal/{user_id}/messages")
async def get_personal_messages(
    user_id: int,
    request: Request,
    before_id: Optional[int] = Query(None),
    limit: int = Query(50),
):
    limit = max(1, min(limit, 100))
    db = await get_pool()
    user = await get_current_user(request, db)

    if user_id == user["id"]:
        raise HTTPException(status_code=400, detail="Cannot message yourself")

    is_friends = await _check_friendship(db, user["id"], user_id)
    if not is_friends:
        # Allow reading if personal room already exists (existing conversation)
        min_id = min(user["id"], user_id)
        max_id = max(user["id"], user_id)
        room = await db.fetchrow(
            "SELECT id FROM rooms WHERE name = $1 AND visibility = 'personal'",
            f"personal_{min_id}_{max_id}",
        )
        if not room:
            raise HTTPException(status_code=403, detail="You are not friends with this user")

    room = await _get_or_create_personal_room(db, user["id"], user_id)
    room_id = room["id"]

    if before_id is not None:
        rows = await db.fetch(
            _MSG_SELECT + " WHERE m.room_id = $1 AND m.id < $2 ORDER BY m.id DESC LIMIT $3",
            room_id, before_id, limit,
        )
    else:
        rows = await db.fetch(
            _MSG_SELECT + " WHERE m.room_id = $1 ORDER BY m.id DESC LIMIT $2",
            room_id, limit,
        )

    return await _fetch_messages_bulk(db, list(reversed(rows)))


@router.post("/personal/{user_id}/messages")
async def send_personal_message(user_id: int, body: MessageCreate, request: Request):
    if not body.content.strip():
        raise HTTPException(status_code=400, detail="Content cannot be empty")
    if len(body.content) > 3000:
        raise HTTPException(status_code=400, detail="Content too long (max 3000 chars)")

    db = await get_pool()
    user = await get_current_user(request, db)

    if user_id == user["id"]:
        raise HTTPException(status_code=400, detail="Cannot message yourself")

    if not await _check_friendship(db, user["id"], user_id):
        raise HTTPException(status_code=403, detail="You are not friends with this user")

    if await _check_banned(db, user["id"], user_id):
        raise HTTPException(status_code=403, detail="Cannot send message to this user")

    target = await db.fetchrow("SELECT id FROM users WHERE id = $1", user_id)
    if not target:
        raise HTTPException(status_code=404, detail="User not found")

    room = await _get_or_create_personal_room(db, user["id"], user_id)
    room_id = room["id"]

    if body.reply_to_id is not None:
        reply = await db.fetchrow(
            "SELECT id FROM messages WHERE id = $1 AND room_id = $2",
            body.reply_to_id, room_id,
        )
        if not reply:
            raise HTTPException(status_code=400, detail="Reply target not found")

    new_row = await db.fetchrow(
        "INSERT INTO messages (room_id, user_id, content, reply_to_id) VALUES ($1, $2, $3, $4) RETURNING id",
        room_id, user["id"], body.content, body.reply_to_id,
    )
    msg = await _fetch_message_by_id(db, new_row["id"])

    await manager.send_to_user(user["id"], {"type": "personal_message", "message": msg})
    await manager.send_to_user(user_id, {"type": "personal_message", "message": msg})

    new_count = await db.fetchval(
        """
        INSERT INTO user_unread_counts (user_id, room_id, count)
        VALUES ($1, $2, 1)
        ON CONFLICT (user_id, room_id)
        DO UPDATE SET count = user_unread_counts.count + 1
        RETURNING count
        """,
        user_id, room_id,
    )
    await manager.send_to_user(user_id, {
        "type": "unread_count_update",
        "data": {"room_id": room_id, "count": new_count, "user_id": user["id"]},
    })

    return msg
