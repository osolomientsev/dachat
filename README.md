# DAChat — Online Chat Application

> Built during the DataArt Agentic Hackathon 2026 using an AI-assisted development workflow. Claude was used for requirements decomposition, solution design and implementation planning, while Claude Code handled implementation, iterative testing and refinement under human direction.

## Features

- User registration and authentication with persistent sessions
- Public and private chat rooms with real-time messaging
- One-to-one personal messaging between friends
- Online / AFK / Offline presence indicators
- Friend system with incoming/outgoing requests
- User ignore list
- Room moderation (ban, admin management)
- File and image attachments (upload, paste, drag & drop)
- Unread message badges
- Infinite scroll message history
- Password reset (mock email via Dev Mailbox)
- Account deletion with cascading cleanup
- Multi-tab support

## Tech Stack

- **Backend**: Python 3.11, FastAPI, asyncpg
- **Database**: PostgreSQL 16
- **Frontend**: Vanilla HTML + CSS + JavaScript
- **Real-time**: WebSockets (FastAPI native)
- **Proxy**: Nginx
- **Containers**: Docker + docker-compose

## Quick Start

```bash
# 1. Clone the repo
git clone <repo-url>
cd DAChat

# 2. Create your .env file
cp .env.example .env
# Edit .env and set your ANTHROPIC_API_KEY

# 3. Start everything
docker-compose up --build
```

Open [http://localhost](http://localhost) in your browser.

## Environment Variables

| Variable | Description | Default |
|---|---|---|
| `DATABASE_URL` | PostgreSQL connection string | `postgresql://user:password@db:5432/appdb` |
| `SECRET_KEY` | Session signing key | — |
| `ANTHROPIC_API_KEY` | Anthropic API key for AI features | — |
| `DEV_MODE` | Enable dev mailbox endpoint | `true` |

## Project Structure

```
DAChat/
├── backend/          # FastAPI application
│   ├── main.py       # App entry point
│   ├── database.py   # Postgres connection pool
│   ├── models.py     # Pydantic models
│   ├── routers/      # API and WebSocket route handlers
│   └── services/     # Business logic
├── frontend/         # Static UI (nginx-served)
│   ├── index.html
│   ├── style.css
│   └── app.js
├── docs/             # Architecture and API docs
├── skills/           # Agent skill files (dev instructions)
├── docker-compose.yml
└── .env.example
```

## Documentation

- [API Reference](docs/API.md)
- [Architecture Overview](docs/ARCHITECTURE.md)
- [Database Schema](docs/DATABASE.md)
- [WebSocket Protocol](docs/WEBSOCKET.md)
- [Development Guide](docs/DEVELOPMENT.md)

## Common Commands

```bash
# Start everything
docker-compose up --build

# Backend only (hot reload)
cd backend && uvicorn main:app --reload --port 8000

# View logs
docker-compose logs -f backend

# Reset database
docker-compose down -v && docker-compose up --build
```

## Dev Mailbox

When `DEV_MODE=true`, password reset emails are captured instead of sent.
View them at [http://localhost/api/dev/mailbox](http://localhost/api/dev/mailbox).
