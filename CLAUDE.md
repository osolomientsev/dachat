# Project Agent Instructions

## Overview
This is a web application built during Agentic Hackathon 2026.
The goal is to demonstrate agentic development — code is written by AI agent based on instructions.

## Tech Stack
- **Backend**: Python 3.11+, FastAPI, asyncpg (Postgres driver)
- **Database**: PostgreSQL
- **Frontend**: Vanilla HTML + CSS + JavaScript (no frameworks)
- **WebSockets**: FastAPI native WebSocket support
- **Containerization**: Docker + docker-compose
- **AI**: Anthropic Claude API (claude-sonnet-4-20250514)

## Project Structure
```
project/
├── CLAUDE.md                  # This file — read first
├── docker-compose.yml         # Run: docker-compose up
├── .env.example               # Copy to .env and fill values
├── backend/
│   ├── Dockerfile
│   ├── requirements.txt
│   ├── main.py                # FastAPI app entry point
│   ├── config.py              # Settings from environment
│   ├── database.py            # Postgres connection, init
│   ├── models.py              # Pydantic models
│   ├── routers/               # API route handlers
│   │   ├── __init__.py
│   │   └── ws.py              # WebSocket handlers
│   └── services/              # Business logic
│       └── __init__.py
├── frontend/
│   ├── Dockerfile
│   ├── index.html
│   ├── style.css
│   └── app.js
└── skills/
    ├── backend.md
    ├── database.md
    ├── frontend.md
    └── websockets.md
```

## Skills
Read these files before implementing specific parts:
- `skills/backend.md` — FastAPI conventions and patterns
- `skills/database.md` — Postgres conventions and queries
- `skills/frontend.md` — Frontend conventions and fetch patterns
- `skills/websockets.md` — WebSocket implementation patterns

## Key Rules

### General
- Always read the relevant skill file before implementing
- Use async/await everywhere in Python
- Never hardcode credentials — use environment variables
- Always handle errors gracefully, return meaningful messages

### Code Style
- Python: snake_case for variables and functions, PascalCase for classes
- JavaScript: camelCase for variables and functions
- SQL: snake_case for table and column names
- Keep functions small and focused — one responsibility per function

### API conventions
- All API routes prefixed with `/api/`
- WebSocket routes prefixed with `/ws/`
- Return JSON with consistent structure:
  ```json
  {"data": ..., "error": null}
  {"data": null, "error": "message"}
  ```
- HTTP status codes: 200 ok, 400 bad request, 404 not found, 500 server error

### Database
- Always use parameterized queries — never string interpolation
- Use connection pool, never open connection per request
- Read `skills/database.md` before any DB work

### Frontend
- No frameworks — vanilla JS only
- Fetch data on page load
- Show loading state while fetching
- Show error state if fetch fails
- Read `skills/frontend.md` before any frontend work

### WebSockets
- Read `skills/websockets.md` before any WebSocket work
- Always handle disconnect gracefully
- Broadcast to all connected clients when state changes

### Docker
- Backend runs on port 8000
- Frontend runs on port 80 (nginx)
- Postgres runs on port 5432
- `docker-compose up` should start everything with zero config

## Environment Variables
```env
DATABASE_URL=postgresql://user:password@db:5432/appdb
ANTHROPIC_API_KEY=sk-ant-...
SECRET_KEY=your-secret-key
DEV_MODE=true          # Set to false in production to disable /api/dev/mailbox
```

## Development Order
1. Database schema and connection
2. Core backend logic and API endpoints
3. WebSocket handlers
4. Frontend UI
5. Docker setup
6. Testing end-to-end

## Testing
After implementing each feature:
1. Check backend starts without errors
2. Test API endpoint returns correct response
3. Open browser and verify UI works
4. Check WebSocket connection in browser console

## Common Commands
```bash
# Start everything
docker-compose up --build

# Backend only (development)
cd backend && uvicorn main:app --reload --port 8000

# Check logs
docker-compose logs -f backend

# Reset database
docker-compose down -v && docker-compose up --build
```
