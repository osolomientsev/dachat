# Database Skill

Read this file before implementing any database functionality.

## Connection Setup (asyncpg)

```python
# database.py
import asyncpg
from config import settings

_pool = None

async def get_pool():
    global _pool
    if _pool is None:
        _pool = await asyncpg.create_pool(settings.database_url)
    return _pool

async def get_db():
    pool = await get_pool()
    return pool

async def init_db():
    db = await get_db()
    await create_tables(db)

async def create_tables(db):
    await db.execute("""
        CREATE TABLE IF NOT EXISTS items (
            id          SERIAL PRIMARY KEY,
            name        TEXT NOT NULL,
            value       TEXT,
            status      TEXT NOT NULL DEFAULT 'active',
            created_at  TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            updated_at  TIMESTAMPTZ NOT NULL DEFAULT NOW()
        )
    """)
```

## Query Patterns

```python
# Fetch multiple rows
rows = await db.fetch("SELECT * FROM items WHERE status = $1", "active")
items = [dict(row) for row in rows]

# Fetch single row
row = await db.fetchrow("SELECT * FROM items WHERE id = $1", item_id)
item = dict(row) if row else None

# Fetch single value
count = await db.fetchval("SELECT COUNT(*) FROM items")

# Insert and return
row = await db.fetchrow(
    "INSERT INTO items (name, value) VALUES ($1, $2) RETURNING *",
    name, value
)

# Update
await db.execute(
    "UPDATE items SET value = $1, updated_at = NOW() WHERE id = $2",
    new_value, item_id
)

# Delete
await db.execute("DELETE FROM items WHERE id = $1", item_id)

# Transaction
async with db.transaction():
    await db.execute("INSERT INTO ...")
    await db.execute("UPDATE ...")
```

## Naming Conventions
- Table names: plural, snake_case (`items`, `user_sessions`, `sprint_history`)
- Column names: snake_case (`created_at`, `user_id`, `sprint_name`)
- Primary key: always `id SERIAL PRIMARY KEY`
- Timestamps: always `TIMESTAMPTZ` with `DEFAULT NOW()`
- Boolean: `is_` prefix (`is_active`, `is_deleted`)
- Foreign keys: `{table_singular}_id` (`user_id`, `item_id`)

## Common Column Types
```sql
id          SERIAL PRIMARY KEY
name        TEXT NOT NULL
description TEXT
status      TEXT NOT NULL DEFAULT 'pending'
count       INTEGER NOT NULL DEFAULT 0
amount      NUMERIC(10, 2)
is_active   BOOLEAN NOT NULL DEFAULT TRUE
metadata    JSONB
created_at  TIMESTAMPTZ NOT NULL DEFAULT NOW()
updated_at  TIMESTAMPTZ NOT NULL DEFAULT NOW()
```

## Docker Postgres Setup

```yaml
# docker-compose.yml
db:
  image: postgres:16-alpine
  environment:
    POSTGRES_USER: user
    POSTGRES_PASSWORD: password
    POSTGRES_DB: appdb
  ports:
    - "5432:5432"
  volumes:
    - postgres_data:/var/lib/postgresql/data
  healthcheck:
    test: ["CMD-SHELL", "pg_isready -U user -d appdb"]
    interval: 5s
    timeout: 5s
    retries: 5

volumes:
  postgres_data:
```

Backend waits for DB to be ready:
```yaml
backend:
  depends_on:
    db:
      condition: service_healthy
```

## Environment Variable
```env
DATABASE_URL=postgresql://user:password@db:5432/appdb
```

For local development (outside Docker):
```env
DATABASE_URL=postgresql://user:password@localhost:5432/appdb
```
