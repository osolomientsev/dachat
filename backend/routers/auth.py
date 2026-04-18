import re
from datetime import datetime, timezone
from fastapi import APIRouter, HTTPException, Request, Response

from config import settings
from database import get_pool
from models import (
    RegisterRequest,
    LoginRequest,
    UserResponse,
    ChangePasswordRequest,
    ForgotPasswordRequest,
    ResetPasswordRequest,
)
from services.auth import hash_password, verify_password, generate_token, get_current_user

router = APIRouter()

_mock_mailbox: list = []

_USERNAME_RE = re.compile(r"^[a-zA-Z0-9_]{3,20}$")
_COOKIE_MAX_AGE = 30 * 24 * 60 * 60  # 30 days


def _set_session_cookie(response: Response, token: str) -> None:
    response.set_cookie(
        key="session_token",
        value=token,
        httponly=True,
        samesite="lax",
        max_age=_COOKIE_MAX_AGE,
    )


@router.post("/auth/register", response_model=UserResponse)
async def register(body: RegisterRequest, request: Request, response: Response):
    if body.password != body.confirm_password:
        raise HTTPException(status_code=400, detail="Passwords do not match")
    if not _USERNAME_RE.match(body.username):
        raise HTTPException(
            status_code=400,
            detail="Username must be 3-20 chars, alphanumeric and underscore only",
        )
    if len(body.password) < 6:
        raise HTTPException(status_code=400, detail="Password must be at least 6 characters")

    db = await get_pool()

    if await db.fetchrow("SELECT id FROM users WHERE email = $1", str(body.email)):
        raise HTTPException(status_code=409, detail="Email already registered")
    if await db.fetchrow("SELECT id FROM users WHERE username = $1", body.username):
        raise HTTPException(status_code=409, detail="Username already taken")

    user = await db.fetchrow(
        "INSERT INTO users (email, username, password_hash) VALUES ($1, $2, $3) RETURNING *",
        str(body.email),
        body.username,
        hash_password(body.password),
    )

    token = generate_token()
    await db.execute(
        "INSERT INTO sessions (user_id, token, ip_address, user_agent) VALUES ($1, $2, $3, $4)",
        user["id"],
        token,
        request.client.host if request.client else "",
        request.headers.get("user-agent", ""),
    )

    _set_session_cookie(response, token)
    return dict(user)


@router.post("/auth/login", response_model=UserResponse)
async def login(body: LoginRequest, request: Request, response: Response):
    db = await get_pool()

    user = await db.fetchrow("SELECT * FROM users WHERE email = $1", str(body.email))
    if not user or not verify_password(body.password, user["password_hash"]):
        raise HTTPException(status_code=401, detail="Invalid email or password")

    token = generate_token()
    await db.execute(
        "INSERT INTO sessions (user_id, token, ip_address, user_agent) VALUES ($1, $2, $3, $4)",
        user["id"],
        token,
        request.client.host if request.client else "",
        request.headers.get("user-agent", ""),
    )

    _set_session_cookie(response, token)
    return dict(user)


@router.post("/auth/logout")
async def logout(request: Request, response: Response):
    db = await get_pool()
    await get_current_user(request, db)

    token = request.cookies.get("session_token")
    await db.execute(
        "UPDATE sessions SET is_active = FALSE WHERE token = $1",
        token,
    )
    response.delete_cookie("session_token")
    return {"ok": True}


@router.get("/auth/me", response_model=UserResponse)
async def me(request: Request):
    db = await get_pool()
    return await get_current_user(request, db)


@router.get("/auth/sessions")
async def list_sessions(request: Request):
    db = await get_pool()
    user = await get_current_user(request, db)
    current_token = request.cookies.get("session_token")

    rows = await db.fetch(
        """
        SELECT id, ip_address, user_agent, created_at, last_active_at, token
        FROM sessions
        WHERE user_id = $1 AND is_active = TRUE
        ORDER BY last_active_at DESC
        """,
        user["id"],
    )

    return [
        {
            "id": r["id"],
            "ip_address": r["ip_address"],
            "user_agent": r["user_agent"],
            "created_at": r["created_at"],
            "last_active_at": r["last_active_at"],
            "is_current": r["token"] == current_token,
        }
        for r in rows
    ]


@router.delete("/auth/sessions/{session_id}")
async def revoke_session(session_id: int, request: Request):
    db = await get_pool()
    user = await get_current_user(request, db)

    session = await db.fetchrow(
        "SELECT id FROM sessions WHERE id = $1 AND user_id = $2",
        session_id,
        user["id"],
    )
    if not session:
        raise HTTPException(status_code=404, detail="Session not found")

    await db.execute("UPDATE sessions SET is_active = FALSE WHERE id = $1", session_id)
    return {"ok": True}


@router.post("/auth/change-password")
async def change_password(body: ChangePasswordRequest, request: Request):
    db = await get_pool()
    user = await get_current_user(request, db)

    if not verify_password(body.current_password, user["password_hash"]):
        raise HTTPException(status_code=401, detail="Current password is incorrect")

    await db.execute(
        "UPDATE users SET password_hash = $1, updated_at = NOW() WHERE id = $2",
        hash_password(body.new_password),
        user["id"],
    )
    return {"ok": True}


@router.post("/auth/forgot-password")
async def forgot_password(body: ForgotPasswordRequest, request: Request):
    db = await get_pool()
    user = await db.fetchrow("SELECT id FROM users WHERE email = $1", str(body.email))

    if not user:
        return {"ok": True, "message": "If email exists, reset link was sent"}

    await db.execute(
        "DELETE FROM password_reset_tokens WHERE user_id = $1 AND used_at IS NULL",
        user["id"],
    )

    token = generate_token()
    await db.execute(
        "INSERT INTO password_reset_tokens (user_id, token) VALUES ($1, $2)",
        user["id"],
        token,
    )

    origin = request.headers.get("origin") or str(request.base_url).rstrip("/")
    _mock_mailbox.append({
        "to": str(body.email),
        "subject": "Password Reset",
        "reset_link": f"{origin}/?token={token}",
        "sent_at": datetime.now(timezone.utc).isoformat(),
    })

    return {"ok": True, "message": "If email exists, reset link was sent"}


@router.get("/dev/mailbox")
async def dev_mailbox():
    if not settings.dev_mode:
        raise HTTPException(status_code=404, detail="Not found")
    return _mock_mailbox


@router.post("/auth/reset-password")
async def reset_password(body: ResetPasswordRequest):
    db = await get_pool()

    reset = await db.fetchrow(
        """
        SELECT * FROM password_reset_tokens
        WHERE token = $1
          AND used_at IS NULL
          AND created_at > NOW() - INTERVAL '1 hour'
        """,
        body.token,
    )
    if not reset:
        raise HTTPException(status_code=400, detail="Invalid or expired reset token")

    await db.execute(
        "UPDATE users SET password_hash = $1, updated_at = NOW() WHERE id = $2",
        hash_password(body.new_password),
        reset["user_id"],
    )
    await db.execute(
        "UPDATE password_reset_tokens SET used_at = NOW() WHERE id = $1",
        reset["id"],
    )
    await db.execute(
        "UPDATE sessions SET is_active = FALSE WHERE user_id = $1",
        reset["user_id"],
    )
    return {"ok": True}
