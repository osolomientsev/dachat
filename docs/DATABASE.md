# Database

## Connection

- Driver: **asyncpg**
- Pool created once at startup via `asyncpg.create_pool(settings.database_url)`
- All handlers share the same pool; individual connections are acquired per-transaction only
- Schema is applied idempotently (`CREATE TABLE IF NOT EXISTS`) every time the backend starts

## Tables

### `users`

| Column | Type | Constraints |
|---|---|---|
| id | SERIAL | PRIMARY KEY |
| email | TEXT | UNIQUE NOT NULL |
| username | TEXT | UNIQUE NOT NULL |
| password_hash | TEXT | NOT NULL |
| created_at | TIMESTAMPTZ | NOT NULL DEFAULT NOW() |
| updated_at | TIMESTAMPTZ | NOT NULL DEFAULT NOW() |

Usernames: 3–20 chars, `[a-zA-Z0-9_]` only (enforced in application code).

---

### `sessions`

| Column | Type | Constraints |
|---|---|---|
| id | SERIAL | PRIMARY KEY |
| user_id | INTEGER | REFERENCES users(id) ON DELETE CASCADE |
| token | TEXT | UNIQUE NOT NULL |
| ip_address | TEXT | |
| user_agent | TEXT | |
| created_at | TIMESTAMPTZ | NOT NULL DEFAULT NOW() |
| last_active_at | TIMESTAMPTZ | NOT NULL DEFAULT NOW() |
| is_active | BOOLEAN | NOT NULL DEFAULT TRUE |

Tokens are `secrets.token_urlsafe(32)` — 256-bit URL-safe random strings.  
Session is delivered to the browser as an HTTP-only `session_token` cookie (30-day `max_age`).

---

### `friendships`

| Column | Type | Constraints |
|---|---|---|
| id | SERIAL | PRIMARY KEY |
| requester_id | INTEGER | REFERENCES users(id) ON DELETE CASCADE |
| receiver_id | INTEGER | REFERENCES users(id) ON DELETE CASCADE |
| status | TEXT | NOT NULL DEFAULT 'pending' |
| message | TEXT | |
| created_at | TIMESTAMPTZ | NOT NULL DEFAULT NOW() |
| | | UNIQUE(requester_id, receiver_id) |

`status` values: `pending`, `accepted`, `rejected`.

---

### `user_bans`

| Column | Type | Constraints |
|---|---|---|
| id | SERIAL | PRIMARY KEY |
| banner_id | INTEGER | REFERENCES users(id) ON DELETE CASCADE |
| banned_id | INTEGER | REFERENCES users(id) ON DELETE CASCADE |
| created_at | TIMESTAMPTZ | NOT NULL DEFAULT NOW() |
| | | UNIQUE(banner_id, banned_id) |

Banning a user also deletes any existing friendship between them.

---

### `rooms`

| Column | Type | Constraints |
|---|---|---|
| id | SERIAL | PRIMARY KEY |
| name | TEXT | UNIQUE NOT NULL |
| description | TEXT | |
| visibility | TEXT | NOT NULL DEFAULT 'public' |
| owner_id | INTEGER | REFERENCES users(id) |
| created_at | TIMESTAMPTZ | NOT NULL DEFAULT NOW() |
| updated_at | TIMESTAMPTZ | NOT NULL DEFAULT NOW() |

`visibility` values: `public`, `private`, `personal`.  
Personal rooms are created automatically using the naming convention `personal_{min_user_id}_{max_user_id}`. `owner_id` is NULL for personal rooms.

---

### `room_members`

| Column | Type | Constraints |
|---|---|---|
| id | SERIAL | PRIMARY KEY |
| room_id | INTEGER | REFERENCES rooms(id) ON DELETE CASCADE |
| user_id | INTEGER | REFERENCES users(id) ON DELETE CASCADE |
| role | TEXT | NOT NULL DEFAULT 'member' |
| joined_at | TIMESTAMPTZ | NOT NULL DEFAULT NOW() |
| | | UNIQUE(room_id, user_id) |

`role` values: `member`, `admin`. Room creator is inserted with `admin`.

---

### `room_bans`

| Column | Type | Constraints |
|---|---|---|
| id | SERIAL | PRIMARY KEY |
| room_id | INTEGER | REFERENCES rooms(id) ON DELETE CASCADE |
| user_id | INTEGER | REFERENCES users(id) ON DELETE CASCADE |
| banned_by | INTEGER | REFERENCES users(id) |
| created_at | TIMESTAMPTZ | NOT NULL DEFAULT NOW() |
| | | UNIQUE(room_id, user_id) |

---

### `room_invitations`

| Column | Type | Constraints |
|---|---|---|
| id | SERIAL | PRIMARY KEY |
| room_id | INTEGER | REFERENCES rooms(id) ON DELETE CASCADE |
| inviter_id | INTEGER | REFERENCES users(id) ON DELETE CASCADE |
| invitee_id | INTEGER | REFERENCES users(id) ON DELETE CASCADE |
| status | TEXT | NOT NULL DEFAULT 'pending' |
| created_at | TIMESTAMPTZ | NOT NULL DEFAULT NOW() |

⚠️ `status` column exists but inviting via `POST /rooms/{room_id}/invite` adds the user directly to `room_members` rather than creating a pending invitation — invitations appear to be used for private-room flow only.

---

### `messages`

| Column | Type | Constraints |
|---|---|---|
| id | SERIAL | PRIMARY KEY |
| room_id | INTEGER | REFERENCES rooms(id) ON DELETE CASCADE |
| user_id | INTEGER | REFERENCES users(id) ON DELETE SET NULL |
| content | TEXT | NOT NULL |
| reply_to_id | INTEGER | REFERENCES messages(id) ON DELETE SET NULL |
| is_edited | BOOLEAN | NOT NULL DEFAULT FALSE |
| is_deleted | BOOLEAN | NOT NULL DEFAULT FALSE |
| created_at | TIMESTAMPTZ | NOT NULL DEFAULT NOW() |
| updated_at | TIMESTAMPTZ | NOT NULL DEFAULT NOW() |

Deleted messages have `is_deleted = TRUE` and `content = '[deleted]'`; the row is kept for thread continuity.  
Max content length: 3000 characters (enforced in application code).

---

### `attachments`

| Column | Type | Constraints |
|---|---|---|
| id | SERIAL | PRIMARY KEY |
| message_id | INTEGER | REFERENCES messages(id) ON DELETE CASCADE |
| filename | TEXT | NOT NULL — UUID-prefixed safe name on disk |
| original_name | TEXT | NOT NULL — original upload filename |
| file_path | TEXT | NOT NULL — absolute path on server |
| file_size | INTEGER | NOT NULL |
| mime_type | TEXT | |
| comment | TEXT | |
| created_at | TIMESTAMPTZ | NOT NULL DEFAULT NOW() |

Files stored at `/app/uploads/{room_id}/{uuid}_{original_name}`.  
Size limits: images 3 MB, all other files 20 MB.

---

### `password_reset_tokens`

| Column | Type | Constraints |
|---|---|---|
| id | SERIAL | PRIMARY KEY |
| user_id | INTEGER | REFERENCES users(id) ON DELETE CASCADE |
| token | TEXT | UNIQUE NOT NULL |
| created_at | TIMESTAMPTZ | NOT NULL DEFAULT NOW() |
| used_at | TIMESTAMPTZ | |

Tokens expire after 1 hour (`created_at > NOW() - INTERVAL '1 hour'`).  
Using a token invalidates all active sessions for the user.

---

### `message_reads`

| Column | Type | Constraints |
|---|---|---|
| user_id | INTEGER | REFERENCES users(id) ON DELETE CASCADE |
| room_id | INTEGER | REFERENCES rooms(id) ON DELETE CASCADE |
| last_read_message_id | INTEGER | |
| | | PRIMARY KEY (user_id, room_id) |

Tracks the highest message ID a user has explicitly read in a room.

---

### `user_unread_counts`

| Column | Type | Constraints |
|---|---|---|
| user_id | INTEGER | REFERENCES users(id) ON DELETE CASCADE |
| room_id | INTEGER | REFERENCES rooms(id) ON DELETE CASCADE |
| count | INTEGER | NOT NULL DEFAULT 0 |
| | | PRIMARY KEY (user_id, room_id) |

Counter incremented atomically via `ON CONFLICT DO UPDATE SET count = count + 1`.  
Reset to zero (row deleted) when the user marks the room as read.

---

## Entity Relationship Diagram

```
users ──────────────────────────────────────────────────────┐
  │ id                                                        │
  │                                                           │
  ├──< sessions (user_id)                                     │
  │                                                           │
  ├──< friendships (requester_id, receiver_id) >──┤           │
  │                                                           │
  ├──< user_bans (banner_id, banned_id) >─────────┤           │
  │                                                           │
  ├──< password_reset_tokens (user_id)             │           │
  │                                                           │
  ├──< room_members (user_id) >────────────────────┤           │
  │                                                           │
  ├──< room_bans (user_id, banned_by) >────────────┤           │
  │                                                           │
  ├──< room_invitations (inviter_id, invitee_id) >─┤           │
  │                                                           │
  ├──< messages (user_id) >────────────────────────┤           │
  │                                                           │
  ├──< message_reads (user_id)                     │           │
  │                                                           │
  └──< user_unread_counts (user_id)                │           │
                                                   │           │
rooms ─────────────────────────────────────────────┘           │
  │ id (owner_id ─────────────────────────────────────────────┘)
  │
  ├──< room_members (room_id)
  ├──< room_bans (room_id)
  ├──< room_invitations (room_id)
  ├──< messages (room_id)
  ├──< message_reads (room_id)
  └──< user_unread_counts (room_id)
                │
messages ───────┘
  │ id
  ├──< attachments (message_id)
  └──< messages (reply_to_id) [self-referential]
```

## Common Query Patterns

**Authenticate request** — every handler that requires auth:
```sql
SELECT u.* FROM users u
JOIN sessions s ON s.user_id = u.id
WHERE s.token = $1 AND s.is_active = TRUE
```

**Paginated message history** (cursor-based, newest first):
```sql
SELECT ... FROM messages m
WHERE m.room_id = $1 AND m.id < $2
ORDER BY m.id DESC LIMIT $3
```

**Unread count increment** (atomic upsert):
```sql
INSERT INTO user_unread_counts (user_id, room_id, count) VALUES ($1, $2, 1)
ON CONFLICT (user_id, room_id)
DO UPDATE SET count = user_unread_counts.count + 1
RETURNING count
```

**List public rooms with member counts**:
```sql
SELECT r.*, COUNT(rm.id) AS member_count
FROM rooms r
LEFT JOIN room_members rm ON rm.room_id = r.id
WHERE r.visibility = 'public'
GROUP BY r.id
ORDER BY member_count DESC, r.created_at DESC
```
