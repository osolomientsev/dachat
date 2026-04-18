from typing import Optional

from fastapi import APIRouter, HTTPException, Query, Request

from database import get_pool
from models import InviteRequest, ReadRequest, RoomCreate, RoomResponse, RoomUpdate
from routers.ws import manager
from services.auth import get_current_user
from services.rooms import get_room_or_404, is_admin, is_banned, is_member

router = APIRouter()


# ── static-path routes first to avoid shadowing by /{room_id} ─────────────────

@router.get("/rooms/public")
async def list_public_rooms(search: Optional[str] = Query(None)):
    db = await get_pool()
    if search:
        rows = await db.fetch(
            """
            SELECT r.*, COUNT(rm.id) AS member_count
            FROM rooms r
            LEFT JOIN room_members rm ON rm.room_id = r.id
            WHERE r.visibility = 'public'
              AND (r.name ILIKE $1 OR r.description ILIKE $1)
            GROUP BY r.id
            ORDER BY member_count DESC, r.created_at DESC
            """,
            f"%{search}%",
        )
    else:
        rows = await db.fetch(
            """
            SELECT r.*, COUNT(rm.id) AS member_count
            FROM rooms r
            LEFT JOIN room_members rm ON rm.room_id = r.id
            WHERE r.visibility = 'public'
            GROUP BY r.id
            ORDER BY member_count DESC, r.created_at DESC
            """
        )
    return [dict(r) for r in rows]


@router.get("/rooms/my")
async def my_rooms(request: Request):
    db = await get_pool()
    user = await get_current_user(request, db)

    rows = await db.fetch(
        """
        SELECT r.*, COUNT(rm2.id) AS member_count
        FROM rooms r
        JOIN room_members rm ON rm.room_id = r.id AND rm.user_id = $1
        LEFT JOIN room_members rm2 ON rm2.room_id = r.id
        GROUP BY r.id
        ORDER BY r.created_at DESC
        """,
        user["id"],
    )
    return [dict(r) for r in rows]


@router.get("/rooms/invitations")
async def list_invitations(request: Request):
    db = await get_pool()
    user = await get_current_user(request, db)

    rows = await db.fetch(
        """
        SELECT ri.id, ri.room_id, r.name AS room_name, r.description,
               u.username AS inviter_username, ri.status, ri.created_at
        FROM room_invitations ri
        JOIN rooms r ON r.id = ri.room_id
        JOIN users u ON u.id = ri.inviter_id
        WHERE ri.invitee_id = $1 AND ri.status = 'pending'
        ORDER BY ri.created_at DESC
        """,
        user["id"],
    )
    return [dict(r) for r in rows]


@router.post("/rooms/invitations/{invitation_id}/accept")
async def accept_invitation(invitation_id: int, request: Request):
    db = await get_pool()
    user = await get_current_user(request, db)

    inv = await db.fetchrow(
        """
        SELECT * FROM room_invitations
        WHERE id = $1 AND invitee_id = $2 AND status = 'pending'
        """,
        invitation_id,
        user["id"],
    )
    if not inv:
        raise HTTPException(status_code=404, detail="Invitation not found")

    async with db.acquire() as conn:
        async with conn.transaction():
            await conn.execute(
                """
                INSERT INTO room_members (room_id, user_id, role)
                VALUES ($1, $2, 'member')
                ON CONFLICT (room_id, user_id) DO NOTHING
                """,
                inv["room_id"],
                user["id"],
            )
            await conn.execute(
                "UPDATE room_invitations SET status = 'accepted' WHERE id = $1",
                invitation_id,
            )
    return {"ok": True}


@router.post("/rooms/invitations/{invitation_id}/reject")
async def reject_invitation(invitation_id: int, request: Request):
    db = await get_pool()
    user = await get_current_user(request, db)

    inv = await db.fetchrow(
        """
        SELECT id FROM room_invitations
        WHERE id = $1 AND invitee_id = $2 AND status = 'pending'
        """,
        invitation_id,
        user["id"],
    )
    if not inv:
        raise HTTPException(status_code=404, detail="Invitation not found")

    await db.execute(
        "UPDATE room_invitations SET status = 'rejected' WHERE id = $1",
        invitation_id,
    )
    return {"ok": True}


@router.get("/rooms/unread")
async def get_unread_counts(request: Request):
    db = await get_pool()
    user = await get_current_user(request, db)

    rows = await db.fetch(
        """
        SELECT
            uc.room_id,
            uc.count,
            CASE WHEN r.visibility = 'personal' THEN
                (SELECT rm.user_id FROM room_members rm
                 WHERE rm.room_id = uc.room_id AND rm.user_id != $1 LIMIT 1)
            ELSE NULL END AS other_user_id
        FROM user_unread_counts uc
        JOIN rooms r ON r.id = uc.room_id
        WHERE uc.user_id = $1 AND uc.count > 0
        """,
        user["id"],
    )
    return [
        {"room_id": row["room_id"], "count": row["count"], "user_id": row["other_user_id"]}
        for row in rows
    ]


# ── room CRUD ──────────────────────────────────────────────────────────────────

@router.post("/rooms", response_model=RoomResponse)
async def create_room(body: RoomCreate, request: Request):
    if body.visibility not in ("public", "private"):
        raise HTTPException(status_code=400, detail="visibility must be 'public' or 'private'")
    if not (2 <= len(body.name) <= 50):
        raise HTTPException(status_code=400, detail="Room name must be 2–50 characters")

    db = await get_pool()
    user = await get_current_user(request, db)

    if await db.fetchrow("SELECT id FROM rooms WHERE name = $1", body.name):
        raise HTTPException(status_code=409, detail="Room name already taken")

    async with db.acquire() as conn:
        async with conn.transaction():
            room = await conn.fetchrow(
                """
                INSERT INTO rooms (name, description, visibility, owner_id)
                VALUES ($1, $2, $3, $4) RETURNING *
                """,
                body.name,
                body.description,
                body.visibility,
                user["id"],
            )
            await conn.execute(
                "INSERT INTO room_members (room_id, user_id, role) VALUES ($1, $2, 'admin')",
                room["id"],
                user["id"],
            )

    result = dict(room)
    result["member_count"] = 1
    return result


@router.get("/rooms/{room_id}")
async def get_room(room_id: int, request: Request):
    db = await get_pool()
    user = await get_current_user(request, db)

    room = await get_room_or_404(db, room_id)
    member = await is_member(db, room_id, user["id"])

    if room["visibility"] == "private" and not member:
        raise HTTPException(status_code=403, detail="Access denied")

    room["is_member"] = member
    room["is_admin"] = await is_admin(db, room_id, user["id"])
    room["is_owner"] = room["owner_id"] == user["id"]
    return room


@router.put("/rooms/{room_id}")
async def update_room(room_id: int, body: RoomUpdate, request: Request):
    db = await get_pool()
    user = await get_current_user(request, db)

    room = await db.fetchrow("SELECT * FROM rooms WHERE id = $1", room_id)
    if not room:
        raise HTTPException(status_code=404, detail="Room not found")
    if room["owner_id"] != user["id"]:
        raise HTTPException(status_code=403, detail="Only the room owner can edit this room")

    new_name = body.name if body.name is not None else room["name"]
    new_desc = body.description if body.description is not None else room["description"]
    new_vis = body.visibility if body.visibility is not None else room["visibility"]

    if new_vis not in ("public", "private"):
        raise HTTPException(status_code=400, detail="visibility must be 'public' or 'private'")
    if not (2 <= len(new_name) <= 50):
        raise HTTPException(status_code=400, detail="Room name must be 2–50 characters")
    if new_name != room["name"] and await db.fetchrow(
        "SELECT id FROM rooms WHERE name = $1 AND id != $2", new_name, room_id
    ):
        raise HTTPException(status_code=409, detail="Room name already taken")

    updated = await db.fetchrow(
        """
        UPDATE rooms SET name = $1, description = $2, visibility = $3, updated_at = NOW()
        WHERE id = $4 RETURNING *
        """,
        new_name,
        new_desc,
        new_vis,
        room_id,
    )
    member_count = await db.fetchval(
        "SELECT COUNT(*) FROM room_members WHERE room_id = $1", room_id
    )
    result = dict(updated)
    result["member_count"] = member_count
    return result


@router.delete("/rooms/{room_id}")
async def delete_room(room_id: int, request: Request):
    db = await get_pool()
    user = await get_current_user(request, db)

    room = await db.fetchrow("SELECT owner_id FROM rooms WHERE id = $1", room_id)
    if not room:
        raise HTTPException(status_code=404, detail="Room not found")
    if room["owner_id"] != user["id"]:
        raise HTTPException(status_code=403, detail="Only the room owner can delete this room")

    await db.execute("DELETE FROM rooms WHERE id = $1", room_id)
    return {"ok": True}


# ── membership ─────────────────────────────────────────────────────────────────

@router.post("/rooms/{room_id}/join")
async def join_room(room_id: int, request: Request):
    db = await get_pool()
    user = await get_current_user(request, db)

    room = await db.fetchrow("SELECT visibility FROM rooms WHERE id = $1", room_id)
    if not room:
        raise HTTPException(status_code=404, detail="Room not found")
    if room["visibility"] != "public":
        raise HTTPException(status_code=403, detail="This room is private")
    if await is_banned(db, room_id, user["id"]):
        raise HTTPException(status_code=403, detail="You are banned from this room")

    await db.execute(
        """
        INSERT INTO room_members (room_id, user_id, role)
        VALUES ($1, $2, 'member')
        ON CONFLICT (room_id, user_id) DO NOTHING
        """,
        room_id,
        user["id"],
    )
    return {"ok": True}


@router.post("/rooms/{room_id}/leave")
async def leave_room(room_id: int, request: Request):
    db = await get_pool()
    user = await get_current_user(request, db)

    room = await db.fetchrow("SELECT owner_id FROM rooms WHERE id = $1", room_id)
    if not room:
        raise HTTPException(status_code=404, detail="Room not found")
    if room["owner_id"] == user["id"]:
        raise HTTPException(status_code=400, detail="Room owner cannot leave the room")

    await db.execute(
        "DELETE FROM room_members WHERE room_id = $1 AND user_id = $2",
        room_id,
        user["id"],
    )
    return {"ok": True}


@router.post("/rooms/{room_id}/read")
async def mark_room_read(room_id: int, body: ReadRequest, request: Request):
    db = await get_pool()
    user = await get_current_user(request, db)

    if not await is_member(db, room_id, user["id"]):
        raise HTTPException(status_code=403, detail="Not a member of this room")

    await db.execute(
        "DELETE FROM user_unread_counts WHERE user_id = $1 AND room_id = $2",
        user["id"], room_id,
    )

    if body.message_id is not None:
        await db.execute(
            """
            INSERT INTO message_reads (user_id, room_id, last_read_message_id)
            VALUES ($1, $2, $3)
            ON CONFLICT (user_id, room_id) DO UPDATE
                SET last_read_message_id = GREATEST(
                    message_reads.last_read_message_id,
                    EXCLUDED.last_read_message_id
                )
            """,
            user["id"], room_id, body.message_id,
        )
    return {"ok": True}


@router.get("/rooms/{room_id}/members")
async def list_members(room_id: int, request: Request):
    db = await get_pool()
    user = await get_current_user(request, db)

    if not await is_member(db, room_id, user["id"]):
        raise HTTPException(status_code=403, detail="You are not a member of this room")

    rows = await db.fetch(
        """
        SELECT u.id, u.username, rm.role, rm.joined_at
        FROM room_members rm
        JOIN users u ON u.id = rm.user_id
        WHERE rm.room_id = $1
        ORDER BY rm.joined_at ASC
        """,
        room_id,
    )
    return [dict(r) for r in rows]


# ── bans ───────────────────────────────────────────────────────────────────────

@router.post("/rooms/{room_id}/members/{user_id}/ban")
async def ban_member(room_id: int, user_id: int, request: Request):
    db = await get_pool()
    user = await get_current_user(request, db)

    if not await is_admin(db, room_id, user["id"]):
        raise HTTPException(status_code=403, detail="Admin privileges required")

    room = await db.fetchrow("SELECT id, name, owner_id FROM rooms WHERE id = $1", room_id)
    if not room:
        raise HTTPException(status_code=404, detail="Room not found")
    if room["owner_id"] == user_id:
        raise HTTPException(status_code=400, detail="Cannot ban the room owner")

    banned_user = await db.fetchrow("SELECT username FROM users WHERE id = $1", user_id)
    if not banned_user:
        raise HTTPException(status_code=404, detail="User not found")

    async with db.acquire() as conn:
        async with conn.transaction():
            await conn.execute(
                """
                INSERT INTO room_bans (room_id, user_id, banned_by)
                VALUES ($1, $2, $3)
                ON CONFLICT (room_id, user_id) DO NOTHING
                """,
                room_id,
                user_id,
                user["id"],
            )
            await conn.execute(
                "DELETE FROM room_members WHERE room_id = $1 AND user_id = $2",
                room_id,
                user_id,
            )

    await manager.broadcast_to_room(room_id, {
        "type": "room_member_banned",
        "data": {
            "room_id": room_id,
            "user_id": user_id,
            "username": banned_user["username"],
            "banned_by": user["username"],
        },
    })
    await manager.send_to_user(user_id, {
        "type": "you_were_banned",
        "data": {
            "room_id": room_id,
            "room_name": room["name"],
        },
    })

    return {"ok": True}


@router.delete("/rooms/{room_id}/members/{user_id}/ban")
async def unban_member(room_id: int, user_id: int, request: Request):
    db = await get_pool()
    user = await get_current_user(request, db)

    if not await is_admin(db, room_id, user["id"]):
        raise HTTPException(status_code=403, detail="Admin privileges required")

    await db.execute(
        "DELETE FROM room_bans WHERE room_id = $1 AND user_id = $2",
        room_id,
        user_id,
    )
    return {"ok": True}


@router.get("/rooms/{room_id}/bans")
async def list_bans(room_id: int, request: Request):
    db = await get_pool()
    user = await get_current_user(request, db)

    if not await is_admin(db, room_id, user["id"]):
        raise HTTPException(status_code=403, detail="Admin privileges required")

    rows = await db.fetch(
        """
        SELECT rb.user_id, u.username,
               b.username AS banned_by_username, rb.created_at
        FROM room_bans rb
        JOIN users u ON u.id = rb.user_id
        LEFT JOIN users b ON b.id = rb.banned_by
        WHERE rb.room_id = $1
        ORDER BY rb.created_at DESC
        """,
        room_id,
    )
    return [dict(r) for r in rows]


# ── admin role management ──────────────────────────────────────────────────────

@router.post("/rooms/{room_id}/members/{user_id}/make-admin")
async def promote_admin(room_id: int, user_id: int, request: Request):
    db = await get_pool()
    user = await get_current_user(request, db)

    room = await db.fetchrow("SELECT owner_id FROM rooms WHERE id = $1", room_id)
    if not room:
        raise HTTPException(status_code=404, detail="Room not found")
    if room["owner_id"] != user["id"]:
        raise HTTPException(status_code=403, detail="Only the owner can promote admins")

    result = await db.execute(
        "UPDATE room_members SET role = 'admin' WHERE room_id = $1 AND user_id = $2",
        room_id,
        user_id,
    )
    if result == "UPDATE 0":
        raise HTTPException(status_code=404, detail="User is not a member of this room")
    return {"ok": True}


@router.delete("/rooms/{room_id}/members/{user_id}/make-admin")
async def demote_admin(room_id: int, user_id: int, request: Request):
    db = await get_pool()
    user = await get_current_user(request, db)

    room = await db.fetchrow("SELECT owner_id FROM rooms WHERE id = $1", room_id)
    if not room:
        raise HTTPException(status_code=404, detail="Room not found")
    if room["owner_id"] != user["id"]:
        raise HTTPException(status_code=403, detail="Only the owner can demote admins")
    if room["owner_id"] == user_id:
        raise HTTPException(status_code=400, detail="Cannot remove admin role from the owner")

    await db.execute(
        "UPDATE room_members SET role = 'member' WHERE room_id = $1 AND user_id = $2",
        room_id,
        user_id,
    )
    return {"ok": True}


# ── invitations ────────────────────────────────────────────────────────────────

@router.post("/rooms/{room_id}/invite")
async def invite_to_room(room_id: int, body: InviteRequest, request: Request):
    db = await get_pool()
    user = await get_current_user(request, db)

    if not await is_member(db, room_id, user["id"]):
        raise HTTPException(status_code=403, detail="You must be a member to invite others")

    if not await db.fetchrow("SELECT id FROM rooms WHERE id = $1", room_id):
        raise HTTPException(status_code=404, detail="Room not found")

    invitee = await db.fetchrow("SELECT id FROM users WHERE username = $1", body.username)
    if not invitee:
        raise HTTPException(status_code=404, detail="User not found")
    if await is_member(db, room_id, invitee["id"]):
        raise HTTPException(status_code=400, detail="User is already a member")
    if await is_banned(db, room_id, invitee["id"]):
        raise HTTPException(status_code=400, detail="User is banned from this room")

    await db.execute(
        """
        INSERT INTO room_members (room_id, user_id, role)
        VALUES ($1, $2, 'member')
        ON CONFLICT (room_id, user_id) DO NOTHING
        """,
        room_id,
        invitee["id"],
    )
    room_row = await db.fetchrow(
        """
        SELECT r.*, COUNT(rm.id) AS member_count
        FROM rooms r
        LEFT JOIN room_members rm ON rm.room_id = r.id
        WHERE r.id = $1
        GROUP BY r.id
        """,
        room_id,
    )
    await manager.send_to_user(invitee["id"], {
        "type": "room_added",
        "room": dict(room_row),
        "invited_by": user["username"],
    })
    return {"ok": True}
