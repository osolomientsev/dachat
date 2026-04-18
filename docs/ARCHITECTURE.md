# Architecture

## Overview

DAChat is a real-time group and direct-message chat application. It was built during Agentic Hackathon 2026 with the entire codebase written by AI agent. The system follows a classic three-tier architecture: a PostgreSQL database, an async Python API backend, and a vanilla-JS single-page frontend served by nginx.

## Tech Stack

| Layer | Technology | Rationale |
|---|---|---|
| Backend runtime | Python 3.12, FastAPI 0.115 | Async-first, minimal boilerplate, native WebSocket support |
| Database driver | asyncpg | High-performance async PostgreSQL driver with connection pooling |
| Database | PostgreSQL 16 | ACID guarantees, rich JSON/text support, available as official Docker image |
| Frontend | Vanilla HTML/CSS/JS | Zero build toolchain; instant iteration during hackathon |
| Frontend server | nginx | Static file serving + reverse proxy for API and WebSocket traffic |
| Containerisation | Docker + docker-compose | One-command startup for all three services |
| Password hashing | bcrypt via passlib | Industry standard, safe against brute force |
| Auth mechanism | HTTP-only session cookie | No JWT needed; server-side invalidation is trivial |

⚠️ `ANTHROPIC_API_KEY` is present in `.env.example` but no Anthropic SDK calls appear in the current codebase — the integration was planned but not yet implemented.

## System Diagram

```
                Browser
                  │
          ┌───────┴───────────────────────┐
          │       nginx :3000             │
          │  ┌──────────┬──────────────┐  │
          │  │ /        │ /api/  /ws/  │  │
          │  │ static   │ /uploads/    │  │
          │  │ files    │  proxy_pass  │  │
          │  └──────────┴──────┬───────┘  │
          └────────────────────│──────────┘
                               │ HTTP / WS
                    ┌──────────┴──────────┐
                    │   FastAPI :8000      │
                    │                     │
                    │  ┌───────────────┐  │
                    │  │  REST routers │  │
                    │  │  auth / rooms │  │
                    │  │  messages     │  │
                    │  │  friends      │  │
                    │  │  personal     │  │
                    │  │  users        │  │
                    │  └───────┬───────┘  │
                    │          │          │
                    │  ┌───────┴───────┐  │
                    │  │  ConnectionMgr│  │  ← in-process WebSocket hub
                    │  │  WS endpoints │  │
                    │  └───────┬───────┘  │
                    │          │          │
                    │  ┌───────┴───────┐  │
                    │  │  asyncpg pool │  │
                    │  └───────────────┘  │
                    └──────────┬──────────┘
                               │ TCP
                    ┌──────────┴──────────┐
                    │   PostgreSQL :5432   │
                    └─────────────────────┘
```

## Request Flow (HTTP)

1. Browser sends request to nginx on port 3000.
2. nginx routes `/api/` and `/uploads/` to `backend:8000`; everything else is served from the static file root.
3. FastAPI receives the request and authenticates the caller by reading the `session_token` cookie, which is validated against the `sessions` table on every request.
4. The matching router handler executes the business logic via direct asyncpg queries.
5. If the operation mutates shared state (new message, ban, invitation) the handler also pushes a WebSocket event to affected clients via `ConnectionManager`.
6. JSON response is returned to nginx, which forwards it to the browser.

## WebSocket Flow

1. Client opens `ws://<host>/ws/global` immediately after login (for cross-room notifications).
2. When a room is opened, client also opens `ws://<host>/ws/{room_id}`.
3. Both connections authenticate with the same `session_token` cookie — no separate WS handshake.
4. `ConnectionManager` keeps an in-memory map: `room_id → user_id → [WebSocket]`.
5. Server pings every WebSocket every 30 seconds to detect dead connections.
6. On disconnect, `ConnectionManager` broadcasts a `presence_update` event to the room.

## Scalability Notes

- `ConnectionManager` is a singleton in process memory. **Horizontal scaling is not supported** without replacing it with a pub/sub broker (e.g. Redis Pub/Sub).
- The asyncpg connection pool is created once at startup and shared across all requests.
- File uploads are written to `/app/uploads` on the backend container's filesystem (mounted as a named Docker volume). Multi-instance deployments would need shared storage.
- Authentication touch (`UPDATE sessions SET last_active_at = NOW()`) fires on every authenticated request — a potential hot-row contention issue at high traffic. ⚠️
