from typing import Optional

from fastapi import APIRouter, HTTPException, Query, Request

from database import get_pool
from models import FriendRequest
from services.auth import get_current_user
from routers.ws import manager

router = APIRouter()


@router.get("/friends")
async def get_friends(request: Request):
    db = await get_pool()
    user = await get_current_user(request, db)

    rows = await db.fetch(
        """
        SELECT f.id, f.created_at,
               CASE WHEN f.requester_id = $1 THEN f.receiver_id ELSE f.requester_id END AS friend_id,
               CASE WHEN f.requester_id = $1 THEN ur.username ELSE uq.username END AS username
        FROM friendships f
        JOIN users uq ON uq.id = f.requester_id
        JOIN users ur ON ur.id = f.receiver_id
        WHERE (f.requester_id = $1 OR f.receiver_id = $1)
          AND f.status = 'accepted'
        ORDER BY f.created_at DESC
        """,
        user["id"],
    )

    result = []
    for row in rows:
        friend_id = row["friend_id"]
        presence = manager.presence.get(friend_id, {})
        result.append({
            "id": row["id"],
            "user_id": friend_id,
            "username": row["username"],
            "status": presence.get("status", "offline"),
            "created_at": row["created_at"],
        })
    return result


@router.get("/friends/requests")
async def get_friend_requests(request: Request, direction: Optional[str] = Query(None)):
    db = await get_pool()
    user = await get_current_user(request, db)

    if direction == "outgoing":
        rows = await db.fetch(
            """
            SELECT f.id, f.receiver_id AS user_id, u.username, f.message, f.created_at
            FROM friendships f
            JOIN users u ON u.id = f.receiver_id
            WHERE f.requester_id = $1 AND f.status = 'pending'
            ORDER BY f.created_at DESC
            """,
            user["id"],
        )
    else:
        rows = await db.fetch(
            """
            SELECT f.id, f.requester_id, u.username, f.message, f.created_at
            FROM friendships f
            JOIN users u ON u.id = f.requester_id
            WHERE f.receiver_id = $1 AND f.status = 'pending'
            ORDER BY f.created_at DESC
            """,
            user["id"],
        )
    return [dict(r) for r in rows]


@router.post("/friends/request")
async def send_friend_request(body: FriendRequest, request: Request):
    db = await get_pool()
    user = await get_current_user(request, db)

    target = await db.fetchrow("SELECT id FROM users WHERE username = $1", body.username)
    if not target:
        raise HTTPException(status_code=404, detail="User not found")
    if target["id"] == user["id"]:
        raise HTTPException(status_code=400, detail="Cannot send friend request to yourself")

    existing = await db.fetchrow(
        """
        SELECT id, status FROM friendships
        WHERE (requester_id = $1 AND receiver_id = $2)
           OR (requester_id = $2 AND receiver_id = $1)
        """,
        user["id"], target["id"],
    )
    if existing:
        if existing["status"] == "accepted":
            raise HTTPException(status_code=409, detail="Already friends")
        if existing["status"] == "pending":
            raise HTTPException(status_code=409, detail="Friend request already pending")
        if existing["status"] == "rejected":
            await db.execute("DELETE FROM friendships WHERE id = $1", existing["id"])

    banned = await db.fetchrow(
        "SELECT id FROM user_bans WHERE banner_id = $1 AND banned_id = $2",
        target["id"], user["id"],
    )
    if banned:
        raise HTTPException(status_code=403, detail="Cannot send request to this user")

    row = await db.fetchrow(
        "INSERT INTO friendships (requester_id, receiver_id, status, message) VALUES ($1, $2, 'pending', $3) RETURNING id, created_at",
        user["id"], target["id"], body.message,
    )
    await manager.send_to_user(user["id"], {
        "type": "friend_request_sent",
        "data": {
            "friendship_id": row["id"],
            "to_user": {"id": target["id"], "username": body.username},
            "status": "pending",
            "created_at": row["created_at"],
        },
    })
    await manager.send_to_user(target["id"], {
        "type": "friend_request_received",
        "data": {
            "friendship_id": row["id"],
            "from_user": {"id": user["id"], "username": user["username"]},
            "status": "pending",
            "created_at": row["created_at"],
        },
    })
    return {"ok": True}


@router.delete("/friends/requests/{friendship_id}")
async def cancel_friend_request(friendship_id: int, request: Request):
    db = await get_pool()
    user = await get_current_user(request, db)

    f = await db.fetchrow(
        "SELECT id, receiver_id FROM friendships WHERE id = $1 AND requester_id = $2 AND status = 'pending'",
        friendship_id, user["id"],
    )
    if not f:
        raise HTTPException(status_code=404, detail="Request not found")

    await db.execute("DELETE FROM friendships WHERE id = $1", friendship_id)
    await manager.send_to_user(f["receiver_id"], {
        "type": "friend_request_cancelled",
        "from_user_id": user["id"],
    })
    return {"ok": True}


@router.post("/friends/requests/{friendship_id}/accept")
async def accept_friend_request(friendship_id: int, request: Request):
    db = await get_pool()
    user = await get_current_user(request, db)

    f = await db.fetchrow(
        "SELECT id, requester_id FROM friendships WHERE id = $1 AND receiver_id = $2 AND status = 'pending'",
        friendship_id, user["id"],
    )
    if not f:
        raise HTTPException(status_code=404, detail="Friend request not found")

    await db.execute(
        "UPDATE friendships SET status = 'accepted' WHERE id = $1",
        friendship_id,
    )
    await manager.send_to_user(f["requester_id"], {
        "type": "friend_request_accepted",
        "by_user_id": user["id"],
        "by_username": user["username"],
    })
    return {"ok": True}


@router.post("/friends/requests/{friendship_id}/reject")
async def reject_friend_request(friendship_id: int, request: Request):
    db = await get_pool()
    user = await get_current_user(request, db)

    f = await db.fetchrow(
        "SELECT id, requester_id FROM friendships WHERE id = $1 AND receiver_id = $2 AND status = 'pending'",
        friendship_id, user["id"],
    )
    if not f:
        raise HTTPException(status_code=404, detail="Friend request not found")

    await db.execute(
        "UPDATE friendships SET status = 'rejected' WHERE id = $1",
        friendship_id,
    )
    await manager.send_to_user(f["requester_id"], {
        "type": "friend_request_declined",
        "by_user_id": user["id"],
        "by_username": user["username"],
    })
    return {"ok": True}


@router.delete("/friends/{user_id}")
async def remove_friend(user_id: int, request: Request):
    db = await get_pool()
    user = await get_current_user(request, db)

    await db.execute(
        """
        DELETE FROM friendships
        WHERE (requester_id = $1 AND receiver_id = $2)
           OR (requester_id = $2 AND receiver_id = $1)
        """,
        user["id"], user_id,
    )
    return {"ok": True}


@router.get("/users/search")
async def search_users(request: Request, q: str = Query(..., min_length=2)):
    db = await get_pool()
    user = await get_current_user(request, db)

    rows = await db.fetch(
        """
        SELECT id, username FROM users
        WHERE username ILIKE $1 AND id != $2
        ORDER BY username
        LIMIT 20
        """,
        f"%{q}%", user["id"],
    )
    return [dict(r) for r in rows]


@router.get("/users/banned")
async def get_banned_users(request: Request):
    db = await get_pool()
    user = await get_current_user(request, db)

    rows = await db.fetch(
        """
        SELECT u.id, u.username, ub.created_at
        FROM user_bans ub
        JOIN users u ON u.id = ub.banned_id
        WHERE ub.banner_id = $1
        ORDER BY ub.created_at DESC
        """,
        user["id"],
    )
    return [dict(r) for r in rows]


@router.post("/users/{user_id}/ban")
async def ban_user(user_id: int, request: Request):
    db = await get_pool()
    user = await get_current_user(request, db)

    if user_id == user["id"]:
        raise HTTPException(status_code=400, detail="Cannot ban yourself")

    # Check before delete so we can notify the requester after.
    pending_from_them = await db.fetchrow(
        "SELECT id FROM friendships WHERE requester_id = $1 AND receiver_id = $2 AND status = 'pending'",
        user_id, user["id"],
    )

    async with db.acquire() as conn:
        async with conn.transaction():
            await conn.execute(
                "INSERT INTO user_bans (banner_id, banned_id) VALUES ($1, $2) ON CONFLICT DO NOTHING",
                user["id"], user_id,
            )
            await conn.execute(
                """
                DELETE FROM friendships
                WHERE (requester_id = $1 AND receiver_id = $2)
                   OR (requester_id = $2 AND receiver_id = $1)
                """,
                user["id"], user_id,
            )

    if pending_from_them:
        await manager.send_to_user(user_id, {
            "type": "friend_request_declined",
            "by_user_id": user["id"],
            "by_username": user["username"],
        })

    return {"ok": True}


@router.delete("/users/{user_id}/ban")
async def unban_user(user_id: int, request: Request):
    db = await get_pool()
    user = await get_current_user(request, db)

    await db.execute(
        "DELETE FROM user_bans WHERE banner_id = $1 AND banned_id = $2",
        user["id"], user_id,
    )
    return {"ok": True}
