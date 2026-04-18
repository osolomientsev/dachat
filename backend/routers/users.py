import os
from pathlib import Path

from fastapi import APIRouter, HTTPException, Request, Response

from config import settings
from database import get_pool
from models import DeleteAccountRequest
from routers.ws import manager
from services.auth import get_current_user, verify_password

router = APIRouter()


@router.delete("/users/me")
async def delete_account(body: DeleteAccountRequest, request: Request, response: Response):
    db = await get_pool()
    user = await get_current_user(request, db)

    if not verify_password(body.password, user["password_hash"]):
        raise HTTPException(status_code=400, detail="Incorrect password")

    user_id = user["id"]

    files_to_delete: list[str] = []

    async with db.acquire() as conn:
        async with conn.transaction():
            # Step 1: Find owned rooms and their members for broadcast
            owned_rooms = await conn.fetch(
                "SELECT id, name FROM rooms WHERE owner_id = $1", user_id
            )

            for room in owned_rooms:
                room_id = room["id"]

                # Collect member user_ids before deleting membership
                member_ids = await conn.fetch(
                    "SELECT user_id FROM room_members WHERE room_id = $1 AND user_id != $2",
                    room_id, user_id,
                )

                # Collect attachment file paths for cleanup after transaction
                att_rows = await conn.fetch(
                    """
                    SELECT a.file_path FROM attachments a
                    JOIN messages m ON m.id = a.message_id
                    WHERE m.room_id = $1
                    """,
                    room_id,
                )
                files_to_delete.extend(r["file_path"] for r in att_rows)

                # Broadcast room_deleted before deleting so WS connections still exist
                await manager.broadcast_to_room(room_id, {
                    "type": "room_deleted",
                    "data": {
                        "room_id": room_id,
                        "room_name": room["name"],
                        "reason": "owner_deleted_account",
                    },
                })
                # Also notify members who may be on global WS
                for m_row in member_ids:
                    await manager.send_to_user(m_row["user_id"], {
                        "type": "room_deleted",
                        "data": {
                            "room_id": room_id,
                            "room_name": room["name"],
                            "reason": "owner_deleted_account",
                        },
                    })

                # Delete DB rows — cascade handles messages/members/bans via FK
                await conn.execute("DELETE FROM rooms WHERE id = $1", room_id)

            # Step 2: Find friends to notify before removing them
            friend_rows = await conn.fetch(
                """
                SELECT CASE WHEN requester_id = $1 THEN receiver_id ELSE requester_id END AS friend_id
                FROM friendships
                WHERE (requester_id = $1 OR receiver_id = $1) AND status = 'accepted'
                """,
                user_id,
            )

            for f in friend_rows:
                await manager.send_to_user(f["friend_id"], {
                    "type": "user_deleted",
                    "data": {"user_id": user_id, "username": "Deleted User"},
                })

            # Step 3: Remove user from all other rooms
            await conn.execute(
                "DELETE FROM room_members WHERE user_id = $1", user_id
            )

            # Step 4: Clean up personal data
            await conn.execute("DELETE FROM sessions WHERE user_id = $1", user_id)
            await conn.execute(
                "DELETE FROM friendships WHERE requester_id = $1 OR receiver_id = $1",
                user_id,
            )
            await conn.execute(
                "DELETE FROM user_bans WHERE banner_id = $1 OR banned_id = $1",
                user_id,
            )
            await conn.execute(
                "DELETE FROM user_unread_counts WHERE user_id = $1", user_id
            )
            await conn.execute(
                "DELETE FROM message_reads WHERE user_id = $1", user_id
            )
            await conn.execute(
                "DELETE FROM password_reset_tokens WHERE user_id = $1", user_id
            )
            await conn.execute(
                "DELETE FROM room_bans WHERE user_id = $1 OR banned_by = $1",
                user_id,
            )
            await conn.execute(
                "DELETE FROM room_invitations WHERE inviter_id = $1 OR invitee_id = $1",
                user_id,
            )

            # Step 5: Soft-delete — anonymize user row
            await conn.execute(
                """
                UPDATE users SET
                    is_deleted = TRUE,
                    deleted_at = NOW(),
                    email = 'deleted_' || id || '@deleted.local',
                    username = 'deleted_' || id,
                    password_hash = 'DELETED',
                    updated_at = NOW()
                WHERE id = $1
                """,
                user_id,
            )

    # Step 6: Delete attachment files from filesystem (best-effort, after DB commit)
    for file_path in files_to_delete:
        try:
            fp = Path(settings.upload_dir) / file_path
            if fp.exists():
                os.remove(fp)
        except OSError:
            pass

    # Step 7: Invalidate session cookie
    response.delete_cookie("session_token")
    return {"ok": True}
