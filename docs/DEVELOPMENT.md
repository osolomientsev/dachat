# Development Guide

## Prerequisites

| Tool | Minimum version | Notes |
|---|---|---|
| Docker | 24+ | Required for `docker-compose up` |
| Docker Compose | v2 (plugin) | `docker compose` or `docker-compose` |
| Python | 3.12 | Only needed for local backend development without Docker |
| Node / npm | — | Not required — no build toolchain |

## Quick Start (Docker)

```bash
# 1. Clone the repo
git clone <repo-url>
cd DAChat

# 2. Create your environment file
cp .env.example .env
# Edit .env — see Environment Variables table below

# 3. Start all services
docker-compose up --build

# App is now available at:
#   Frontend  → http://localhost:3000
#   Backend   → http://localhost:8000
#   Postgres  → localhost:5432
```

The database schema is applied automatically on first startup; no separate migration step is required.

## Environment Variables

Defined in `.env` (copy from `.env.example`):

| Variable | Required | Default | Description |
|---|---|---|---|
| `DATABASE_URL` | Yes | `postgresql://user:password@db:5432/appdb` | asyncpg connection string. In Docker, `db` resolves to the postgres container. |
| `SECRET_KEY` | Yes | `dev-secret-change-in-prod` | Used for any future signing operations; set to a long random string in production. |
| `ANTHROPIC_API_KEY` | No | — | Present in `.env.example` but not currently used by any code. ⚠️ |
| `UPLOAD_DIR` | No | `/app/uploads` | Absolute path where uploaded files are stored inside the backend container. |
| `MAX_FILE_SIZE` | No | `20971520` | Max non-image upload size in bytes (default 20 MB). |
| `MAX_IMAGE_SIZE` | No | `3145728` | Max image upload size in bytes (default 3 MB). |
| `DEV_MODE` | No | `true` | When `false`, disables dev-only endpoints such as `GET /api/dev/mailbox`. Set to `false` in production. |

## Project Structure

```
DAChat/
├── CLAUDE.md                  # Agent instructions
├── docker-compose.yml         # Three-service composition: db, backend, frontend
├── .env.example               # Template env file
│
├── backend/
│   ├── Dockerfile             # python:3.11-slim, uvicorn --reload
│   ├── requirements.txt       # Pinned Python dependencies
│   ├── main.py                # FastAPI app factory; mounts routers; runs init_db on startup
│   ├── config.py              # Pydantic BaseSettings — reads from .env
│   ├── database.py            # asyncpg pool singleton; CREATE TABLE IF NOT EXISTS schema
│   ├── models.py              # Pydantic request/response models
│   │
│   ├── routers/
│   │   ├── auth.py            # Register, login, logout, sessions, password reset
│   │   ├── rooms.py           # Room CRUD, membership, bans, admin roles, invitations
│   │   ├── messages.py        # Message CRUD, file attachments, attachment download
│   │   ├── friends.py         # Friend requests, accept/reject/cancel, user search, user bans
│   │   ├── personal.py        # DM conversations and messages
│   │   ├── users.py           # (Empty — placeholder router)
│   │   └── ws.py              # ConnectionManager, /ws/global, /ws/{room_id}
│   │
│   └── services/
│       ├── auth.py            # hash_password, verify_password, generate_token, get_current_user
│       └── rooms.py           # is_member, is_admin, is_banned, get_room_or_404
│
├── frontend/
│   ├── Dockerfile             # nginx:alpine; copies static files
│   ├── nginx.conf             # Reverse proxy: /api/ and /ws/ → backend:8000
│   ├── index.html             # Single-page app shell; IBM Plex fonts
│   ├── style.css              # All application styles
│   └── app.js                 # All frontend logic (~1 600+ lines of vanilla JS)
│
├── skills/                    # Agent reference docs (not user-facing)
│   ├── backend.md
│   ├── database.md
│   ├── frontend.md
│   └── websockets.md
│
└── docs/                      # This documentation directory
```

## Common Commands

```bash
# Start all services (rebuilds images)
docker-compose up --build

# Start in detached mode
docker-compose up -d --build

# View backend logs
docker-compose logs -f backend

# Reset the database (destroys all data)
docker-compose down -v && docker-compose up --build

# Run backend only (local Python, no Docker)
cd backend
pip install -r requirements.txt
# Create .env in backend/ or export DATABASE_URL
uvicorn main:app --reload --port 8000

# Open a psql session against the Dockerised database
docker-compose exec db psql -U user -d appdb
```

## How to Add a New Feature

### 1. Backend API endpoint

1. Read `skills/backend.md`.
2. Add Pydantic models to `backend/models.py`.
3. Create or extend a router in `backend/routers/`.
4. Register the router in `backend/main.py` with `app.include_router(..., prefix="/api")`.
5. If the endpoint modifies shared state, push a WebSocket event via `manager.broadcast_to_room(...)` or `manager.send_to_user(...)`.

### 2. Database table or column

1. Read `skills/database.md`.
2. Add a `CREATE TABLE IF NOT EXISTS` or `ALTER TABLE ... ADD COLUMN IF NOT EXISTS` statement in `database.py:create_tables`.
3. Use `$1, $2, ...` parameterised queries everywhere — never string interpolation.
4. The schema change applies automatically on next startup.

### 3. WebSocket event

1. Read `skills/websockets.md`.
2. Define the event shape in `docs/WEBSOCKET.md`.
3. Push from the backend using `manager.broadcast_to_room(room_id, {"type": "...", ...})` or `manager.send_to_user(user_id, ...)`.
4. Add a handler in `frontend/app.js` in the `handleWsMessage` function (or equivalent).

### 4. Frontend UI

1. Read `skills/frontend.md`.
2. Add HTML to `frontend/index.html`.
3. Add styles to `frontend/style.css`.
4. Add logic to `frontend/app.js` — follow the existing camelCase naming and DOM-manipulation patterns.

## Testing Checklist

After implementing each feature:

- [ ] Backend starts without errors (`docker-compose logs -f backend`)
- [ ] API endpoint returns the correct response (test with browser DevTools or curl)
- [ ] Frontend UI renders as expected
- [ ] WebSocket events reach connected clients
- [ ] Error cases return appropriate HTTP status codes

## Known Limitations

- **No horizontal scaling**: `ConnectionManager` is in-process memory. Running multiple backend replicas will break WebSocket routing between them.
- **No real email**: `POST /api/auth/forgot-password` stores reset links in a `_mock_mailbox` list in memory. Use `GET /api/dev/mailbox` to retrieve them.
- **No message search**: There is no full-text search endpoint.
- **Personal room unread count**: The `/api/personal` endpoint calculates unread counts with a per-row query (N+1 pattern) — could be slow with many conversations. ⚠️
- **No rate limiting**: Any authenticated user can send unlimited messages/requests.
- **`ANTHROPIC_API_KEY` unused**: The key is in `.env.example` but no AI integration exists yet. ⚠️
- **`users.py` router is empty**: The `GET /api/users` and related profile endpoints are not implemented; the file only registers an empty router.
- **Session activity update on every request**: `UPDATE sessions SET last_active_at = NOW()` fires on every authenticated call, which can be a hot row at high concurrency.
