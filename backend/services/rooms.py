from fastapi import HTTPException

from database import get_pool


async def is_member(db, room_id: int, user_id: int) -> bool:
    row = await db.fetchrow(
        "SELECT id FROM room_members WHERE room_id = $1 AND user_id = $2",
        room_id,
        user_id,
    )
    return row is not None


async def is_admin(db, room_id: int, user_id: int) -> bool:
    row = await db.fetchrow(
        "SELECT id FROM room_members WHERE room_id = $1 AND user_id = $2 AND role = 'admin'",
        room_id,
        user_id,
    )
    return row is not None


async def is_banned(db, room_id: int, user_id: int) -> bool:
    row = await db.fetchrow(
        "SELECT id FROM room_bans WHERE room_id = $1 AND user_id = $2",
        room_id,
        user_id,
    )
    return row is not None


async def get_room_or_404(db, room_id: int) -> dict:
    row = await db.fetchrow(
        """
        SELECT r.*, COUNT(rm.id) AS member_count
        FROM rooms r
        LEFT JOIN room_members rm ON rm.room_id = r.id
        WHERE r.id = $1
        GROUP BY r.id
        """,
        room_id,
    )
    if not row:
        raise HTTPException(status_code=404, detail="Room not found")
    return dict(row)
