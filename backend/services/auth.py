import secrets
from passlib.context import CryptContext
from fastapi import HTTPException, Request

from database import get_pool

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")


def hash_password(password: str) -> str:
    return pwd_context.hash(password)


def verify_password(password: str, hash: str) -> bool:
    return pwd_context.verify(password, hash)


def generate_token() -> str:
    return secrets.token_urlsafe(32)


async def get_current_user(request: Request, db) -> dict:
    token = request.cookies.get("session_token")
    if not token:
        raise HTTPException(status_code=401, detail="Not authenticated")

    row = await db.fetchrow(
        """
        SELECT u.* FROM users u
        JOIN sessions s ON s.user_id = u.id
        WHERE s.token = $1 AND s.is_active = TRUE
        """,
        token,
    )
    if not row:
        raise HTTPException(status_code=401, detail="Invalid or expired session")

    await db.execute(
        "UPDATE sessions SET last_active_at = NOW() WHERE token = $1",
        token,
    )
    return dict(row)


async def get_optional_user(request: Request, db) -> dict | None:
    try:
        return await get_current_user(request, db)
    except HTTPException:
        return None
