import uuid
from pathlib import Path
from typing import Optional

import aiofiles
from fastapi import APIRouter, HTTPException, Query, Request, UploadFile, File, Form
from fastapi.responses import FileResponse

from config import settings
from database import get_pool
from models import MessageCreate, MessageUpdate
from services.auth import get_current_user
from services.rooms import is_member, is_admin
from routers.ws import manager

router = APIRouter()

_MSG_SELECT = """
    SELECT m.id, m.room_id, m.user_id, m.content, m.reply_to_id,
           m.is_edited, m.is_deleted, m.created_at, m.updated_at,
           u.username,
           rp.id AS reply_id, rp.content AS reply_content, ru.username AS reply_username
    FROM messages m
    LEFT JOIN users u ON u.id = m.user_id
    LEFT JOIN messages rp ON rp.id = m.reply_to_id
    LEFT JOIN users ru ON ru.id = rp.user_id
"""


def _build_message(row, attachments: list) -> dict:
    return {
        "id": row["id"],
        "room_id": row["room_id"],
        "user_id": row["user_id"],
        "username": row["username"],
        "content": row["content"],
        "reply_to_id": row["reply_to_id"],
        "reply_to": {
            "id": row["reply_id"],
            "username": row["reply_username"],
            "content": row["reply_content"],
        } if row["reply_to_id"] else None,
        "is_edited": row["is_edited"],
        "is_deleted": row["is_deleted"],
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
        "attachments": attachments,
    }


def _att_row_to_dict(row) -> dict:
    return {
        "id": row["id"],
        "filename": row["filename"],
        "original_name": row["original_name"],
        "file_size": row["file_size"],
        "mime_type": row["mime_type"],
        "comment": row["comment"],
    }


async def _fetch_message_by_id(db, message_id: int) -> dict | None:
    row = await db.fetchrow(_MSG_SELECT + " WHERE m.id = $1", message_id)
    if not row:
        return None
    att_rows = await db.fetch(
        "SELECT id, filename, original_name, file_size, mime_type, comment"
        " FROM attachments WHERE message_id = $1 ORDER BY id",
        message_id,
    )
    return _build_message(row, [_att_row_to_dict(a) for a in att_rows])


async def _fetch_messages_bulk(db, rows) -> list:
    if not rows:
        return []
    ids = [r["id"] for r in rows]
    att_rows = await db.fetch(
        "SELECT id, message_id, filename, original_name, file_size, mime_type, comment"
        " FROM attachments WHERE message_id = ANY($1::int[]) ORDER BY id",
        ids,
    )
    atts: dict[int, list] = {}
    for att in att_rows:
        atts.setdefault(att["message_id"], []).append(_att_row_to_dict(att))
    return [_build_message(row, atts.get(row["id"], [])) for row in rows]


@router.get("/messages/{room_id}")
async def get_messages(
    room_id: int,
    request: Request,
    before_id: Optional[int] = Query(None),
    limit: int = Query(50),
):
    limit = max(1, min(limit, 100))
    db = await get_pool()
    user = await get_current_user(request, db)

    if not await is_member(db, room_id, user["id"]):
        raise HTTPException(status_code=403, detail="You are not a member of this room")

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

    messages = await _fetch_messages_bulk(db, list(reversed(rows)))
    return messages


@router.post("/messages/{room_id}")
async def create_message(room_id: int, body: MessageCreate, request: Request):
    if not body.content.strip():
        raise HTTPException(status_code=400, detail="Content cannot be empty")
    if len(body.content) > 3000:
        raise HTTPException(status_code=400, detail="Content too long (max 3000 chars)")

    db = await get_pool()
    user = await get_current_user(request, db)

    if not await is_member(db, room_id, user["id"]):
        raise HTTPException(status_code=403, detail="You are not a member of this room")

    if body.reply_to_id is not None:
        reply = await db.fetchrow(
            "SELECT id FROM messages WHERE id = $1 AND room_id = $2",
            body.reply_to_id, room_id,
        )
        if not reply:
            raise HTTPException(status_code=400, detail="Reply target not found in this room")

    new_row = await db.fetchrow(
        "INSERT INTO messages (room_id, user_id, content, reply_to_id)"
        " VALUES ($1, $2, $3, $4) RETURNING id",
        room_id, user["id"], body.content, body.reply_to_id,
    )
    msg = await _fetch_message_by_id(db, new_row["id"])
    await manager.broadcast_to_room(room_id, {"type": "new_message", "message": msg})

    members = await db.fetch(
        "SELECT user_id FROM room_members WHERE room_id = $1 AND user_id != $2",
        room_id, user["id"],
    )
    for member_row in members:
        new_count = await db.fetchval(
            """
            INSERT INTO user_unread_counts (user_id, room_id, count)
            VALUES ($1, $2, 1)
            ON CONFLICT (user_id, room_id)
            DO UPDATE SET count = user_unread_counts.count + 1
            RETURNING count
            """,
            member_row["user_id"], room_id,
        )
        await manager.send_to_user(member_row["user_id"], {
            "type": "unread_count_update",
            "data": {"room_id": room_id, "count": new_count},
        })

    return msg


@router.put("/messages/{room_id}/{message_id}")
async def edit_message(room_id: int, message_id: int, body: MessageUpdate, request: Request):
    if not body.content.strip():
        raise HTTPException(status_code=400, detail="Content cannot be empty")
    if len(body.content) > 3000:
        raise HTTPException(status_code=400, detail="Content too long (max 3000 chars)")

    db = await get_pool()
    user = await get_current_user(request, db)

    msg_row = await db.fetchrow(
        "SELECT user_id, room_id FROM messages WHERE id = $1 AND room_id = $2",
        message_id, room_id,
    )
    if not msg_row:
        raise HTTPException(status_code=404, detail="Message not found")
    if msg_row["user_id"] != user["id"]:
        raise HTTPException(status_code=403, detail="You are not the author of this message")

    await db.execute(
        "UPDATE messages SET content = $1, is_edited = TRUE, updated_at = NOW() WHERE id = $2",
        body.content, message_id,
    )
    msg = await _fetch_message_by_id(db, message_id)
    await manager.broadcast_to_room(room_id, {"type": "message_edited", "message": msg})
    return msg


@router.delete("/messages/{room_id}/{message_id}")
async def delete_message(room_id: int, message_id: int, request: Request):
    db = await get_pool()
    user = await get_current_user(request, db)

    msg_row = await db.fetchrow(
        "SELECT user_id, room_id FROM messages WHERE id = $1 AND room_id = $2",
        message_id, room_id,
    )
    if not msg_row:
        raise HTTPException(status_code=404, detail="Message not found")

    is_author = msg_row["user_id"] == user["id"]
    is_room_admin = await is_admin(db, room_id, user["id"])
    if not is_author and not is_room_admin:
        raise HTTPException(status_code=403, detail="Permission denied")

    # Delete physical attachment files and records
    att_rows = await db.fetch(
        "SELECT id, file_path FROM attachments WHERE message_id = $1",
        message_id,
    )
    for att in att_rows:
        try:
            Path(att["file_path"]).unlink(missing_ok=True)
        except Exception:
            pass
    if att_rows:
        await db.execute("DELETE FROM attachments WHERE message_id = $1", message_id)

    await db.execute(
        "UPDATE messages SET is_deleted = TRUE, content = '[deleted]', updated_at = NOW() WHERE id = $1",
        message_id,
    )
    await manager.broadcast_to_room(room_id, {
        "type": "message_deleted",
        "message_id": message_id,
        "room_id": room_id,
    })
    return {"ok": True}


@router.post("/messages/{room_id}/{message_id}/attachments")
async def upload_attachment(
    room_id: int,
    message_id: int,
    request: Request,
    file: UploadFile = File(...),
    comment: Optional[str] = Form(None),
):
    db = await get_pool()
    user = await get_current_user(request, db)

    if not await is_member(db, room_id, user["id"]):
        raise HTTPException(status_code=403, detail="You are not a member of this room")

    msg_row = await db.fetchrow(
        "SELECT id FROM messages WHERE id = $1 AND room_id = $2",
        message_id, room_id,
    )
    if not msg_row:
        raise HTTPException(status_code=404, detail="Message not found")

    mime_type = file.content_type or ""
    is_image = mime_type.startswith("image/")
    max_size = settings.max_image_size if is_image else settings.max_file_size

    content = await file.read()
    if len(content) > max_size:
        limit_mb = max_size / (1024 * 1024)
        raise HTTPException(status_code=400, detail=f"File too large (max {limit_mb:.0f} MB)")

    upload_dir = Path(settings.upload_dir) / str(room_id)
    upload_dir.mkdir(parents=True, exist_ok=True)

    safe_filename = f"{uuid.uuid4()}_{file.filename}"
    file_path = upload_dir / safe_filename

    async with aiofiles.open(file_path, "wb") as f:
        await f.write(content)

    att_row = await db.fetchrow(
        "INSERT INTO attachments (message_id, filename, original_name, file_path, file_size, mime_type, comment)"
        " VALUES ($1, $2, $3, $4, $5, $6, $7)"
        " RETURNING id, filename, original_name, file_size, mime_type, comment",
        message_id, safe_filename, file.filename, str(file_path),
        len(content), mime_type or None, comment,
    )

    msg = await _fetch_message_by_id(db, message_id)
    await manager.broadcast_to_room(room_id, {"type": "new_attachment", "message": msg})
    return _att_row_to_dict(att_row)


@router.get("/attachments/{attachment_id}")
async def download_attachment(attachment_id: int, request: Request):
    db = await get_pool()
    user = await get_current_user(request, db)

    att = await db.fetchrow(
        "SELECT a.*, m.room_id FROM attachments a JOIN messages m ON m.id = a.message_id WHERE a.id = $1",
        attachment_id,
    )
    if not att:
        raise HTTPException(status_code=404, detail="Attachment not found")

    if not await is_member(db, att["room_id"], user["id"]):
        raise HTTPException(status_code=403, detail="Access denied")

    return FileResponse(
        path=att["file_path"],
        filename=att["original_name"],
        media_type=att["mime_type"] or "application/octet-stream",
    )
