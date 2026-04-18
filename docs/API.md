# API Reference

All REST endpoints are prefixed with `/api/`. Authentication is via an HTTP-only `session_token` cookie set at login/register.

**Auth required** = cookie must be present and map to an active session row.  
**Success shape**: direct object or array (not wrapped in `{"data": ...}` — actual implementation returns raw objects).  
**Error shape**: `{"detail": "message"}` with appropriate HTTP status.

---

## Authentication (`/api/auth/`)

### `POST /api/auth/register`

Create a new account and start a session.

**Auth required**: No

**Request body**:
```json
{
  "email": "user@example.com",
  "username": "alice",
  "password": "secret123",
  "confirm_password": "secret123"
}
```

Username rules: 3–20 chars, `[a-zA-Z0-9_]` only.  
Password minimum: 6 characters.

**Response** `200`:
```json
{ "id": 1, "username": "alice", "email": "user@example.com", "created_at": "..." }
```
Sets `session_token` cookie.

**Errors**: `400` passwords mismatch / username invalid / password too short, `409` email or username already taken.

---

### `POST /api/auth/login`

Authenticate and start a session.

**Auth required**: No

**Request body**:
```json
{ "email": "user@example.com", "password": "secret123" }
```

**Response** `200`: same shape as register.  
Sets `session_token` cookie.

**Errors**: `401` invalid credentials.

---

### `POST /api/auth/logout`

Invalidate current session.

**Auth required**: Yes

**Response** `200`: `{ "ok": true }`  
Deletes `session_token` cookie.

---

### `GET /api/auth/me`

Return the current authenticated user.

**Auth required**: Yes

**Response** `200`:
```json
{ "id": 1, "username": "alice", "email": "user@example.com", "created_at": "..." }
```

**Errors**: `401`.

---

### `GET /api/auth/sessions`

List all active sessions for the current user.

**Auth required**: Yes

**Response** `200`:
```json
[
  {
    "id": 5,
    "ip_address": "127.0.0.1",
    "user_agent": "Mozilla/5.0 ...",
    "created_at": "...",
    "last_active_at": "...",
    "is_current": true
  }
]
```

---

### `DELETE /api/auth/sessions/{session_id}`

Revoke a specific session by ID.

**Auth required**: Yes

**Response** `200`: `{ "ok": true }`

**Errors**: `404` session not found or belongs to another user.

---

### `POST /api/auth/change-password`

Change password for the current user.

**Auth required**: Yes

**Request body**:
```json
{ "current_password": "old", "new_password": "new123" }
```

**Response** `200`: `{ "ok": true }`

**Errors**: `401` current password incorrect.

---

### `POST /api/auth/forgot-password`

Generate a password reset token (stored in server memory, not emailed in production).

**Auth required**: No

**Request body**: `{ "email": "user@example.com" }`

**Response** `200`: `{ "ok": true, "message": "If email exists, reset link was sent" }` (always succeeds to prevent enumeration).

---

### `POST /api/auth/reset-password`

Reset password using a token.

**Auth required**: No

**Request body**:
```json
{ "token": "...", "new_password": "newpass123" }
```

**Response** `200`: `{ "ok": true }`. Invalidates all sessions for the user.

**Errors**: `400` invalid or expired token (tokens expire after 1 hour).

---

### `GET /api/dev/mailbox`

Return all queued "password reset" emails (mock — no real email is sent).

**Auth required**: No

**Response** `200`: array of `{ "to", "subject", "reset_link", "sent_at" }`.

---

## Rooms (`/api/rooms/`)

### `GET /api/rooms/public`

List all public rooms, ordered by member count descending.

**Auth required**: No

**Query params**: `search` (optional string, ILIKE match on name and description).

**Response** `200`:
```json
[{ "id": 1, "name": "general", "description": null, "visibility": "public", "owner_id": 3, "created_at": "...", "member_count": 12 }]
```

---

### `GET /api/rooms/my`

List rooms the current user is a member of.

**Auth required**: Yes

**Response** `200`: same array shape as public rooms list.

---

### `GET /api/rooms/invitations`

List pending room invitations for the current user.

**Auth required**: Yes

**Response** `200`:
```json
[{ "id": 1, "room_id": 5, "room_name": "secret", "description": null, "inviter_username": "bob", "status": "pending", "created_at": "..." }]
```

---

### `POST /api/rooms/invitations/{invitation_id}/accept`

Accept a room invitation (adds user to room_members).

**Auth required**: Yes

**Response** `200`: `{ "ok": true }`

**Errors**: `404` invitation not found.

---

### `POST /api/rooms/invitations/{invitation_id}/reject`

Reject a room invitation.

**Auth required**: Yes

**Response** `200`: `{ "ok": true }`

**Errors**: `404` invitation not found.

---

### `GET /api/rooms/unread`

Return rooms with non-zero unread counts for the current user.

**Auth required**: Yes

**Response** `200`:
```json
[{ "room_id": 3, "count": 5, "user_id": null }]
```
`user_id` is the other participant's ID for personal rooms, `null` for group rooms.

---

### `POST /api/rooms`

Create a new room.

**Auth required**: Yes

**Request body**:
```json
{ "name": "my-room", "description": "optional", "visibility": "public" }
```
`visibility`: `"public"` or `"private"`.  
`name`: 2–50 characters.

**Response** `200`: room object with `member_count: 1`. Creator is added as `admin`.

**Errors**: `400` invalid visibility or name length, `409` name taken.

---

### `GET /api/rooms/{room_id}`

Get room details. Private rooms require membership.

**Auth required**: Yes

**Response** `200`:
```json
{
  "id": 5, "name": "secret", "description": null,
  "visibility": "private", "owner_id": 1, "created_at": "...", "member_count": 3,
  "is_member": true, "is_admin": false, "is_owner": true
}
```

**Errors**: `403` private room and not a member, `404` room not found.

---

### `PUT /api/rooms/{room_id}`

Update room name, description, or visibility.

**Auth required**: Yes (room owner only)

**Request body**: `{ "name": "new-name", "description": "...", "visibility": "private" }` (all optional).

**Response** `200`: updated room object.

**Errors**: `400` invalid values, `403` not owner, `404` room not found, `409` name taken.

---

### `DELETE /api/rooms/{room_id}`

Delete a room and all its messages.

**Auth required**: Yes (room owner only)

**Response** `200`: `{ "ok": true }`

**Errors**: `403` not owner, `404` room not found.

---

### `POST /api/rooms/{room_id}/join`

Join a public room.

**Auth required**: Yes

**Response** `200`: `{ "ok": true }`

**Errors**: `403` private room or user is banned, `404` room not found.

---

### `POST /api/rooms/{room_id}/leave`

Leave a room. Room owner cannot leave.

**Auth required**: Yes

**Response** `200`: `{ "ok": true }`

**Errors**: `400` owner cannot leave, `404` room not found.

---

### `POST /api/rooms/{room_id}/read`

Mark a room as read (clears unread count).

**Auth required**: Yes (must be a member)

**Request body**: `{ "message_id": 42 }` (optional — if provided, records the last-read message ID).

**Response** `200`: `{ "ok": true }`

---

### `GET /api/rooms/{room_id}/members`

List members with roles.

**Auth required**: Yes (must be a member)

**Response** `200`:
```json
[{ "id": 1, "username": "alice", "role": "admin", "joined_at": "..." }]
```

---

### `POST /api/rooms/{room_id}/members/{user_id}/ban`

Ban a user from the room (admin only). User is also removed from membership.

**Auth required**: Yes (room admin)

Broadcasts `room_member_banned` to the room and `you_were_banned` to the banned user over WebSocket.

**Response** `200`: `{ "ok": true }`

**Errors**: `400` cannot ban the owner, `403` not admin, `404` room or user not found.

---

### `DELETE /api/rooms/{room_id}/members/{user_id}/ban`

Remove a room ban.

**Auth required**: Yes (room admin)

**Response** `200`: `{ "ok": true }`

---

### `GET /api/rooms/{room_id}/bans`

List all banned users in a room.

**Auth required**: Yes (room admin)

**Response** `200`:
```json
[{ "user_id": 7, "username": "baduser", "banned_by_username": "alice", "created_at": "..." }]
```

---

### `POST /api/rooms/{room_id}/members/{user_id}/make-admin`

Promote a member to admin.

**Auth required**: Yes (room owner only)

**Response** `200`: `{ "ok": true }`

**Errors**: `403` not owner, `404` user not a member.

---

### `DELETE /api/rooms/{room_id}/members/{user_id}/make-admin`

Demote an admin back to member.

**Auth required**: Yes (room owner only)

**Response** `200`: `{ "ok": true }`

**Errors**: `400` cannot demote the owner, `403` not owner, `404` room not found.

---

### `POST /api/rooms/{room_id}/invite`

Add a user directly to a room by username (any member can invite).

**Auth required**: Yes (must be a member)

Sends `room_added` WebSocket event to the invited user.

**Request body**: `{ "username": "bob" }`

**Response** `200`: `{ "ok": true }`

**Errors**: `400` already a member or user is banned, `403` not a member, `404` room or user not found.

---

## Messages (`/api/messages/`)

### `GET /api/messages/{room_id}`

Fetch message history for a room (cursor-based pagination).

**Auth required**: Yes (must be a member)

**Query params**:
- `before_id` (int, optional) — return messages with `id < before_id`
- `limit` (int, default 50, max 100)

**Response** `200`: array of message objects (oldest first in the page):
```json
[
  {
    "id": 101, "room_id": 3, "user_id": 1, "username": "alice",
    "content": "hello", "reply_to_id": null, "reply_to": null,
    "is_edited": false, "is_deleted": false,
    "created_at": "...", "updated_at": "...",
    "attachments": []
  }
]
```

---

### `POST /api/messages/{room_id}`

Send a message to a room.

**Auth required**: Yes (must be a member)

**Request body**:
```json
{ "content": "Hello!", "reply_to_id": null }
```
Max content length: 3000 chars.

**Response** `200`: the created message object.

Also broadcasts `new_message` to all room members over WebSocket, and sends `unread_count_update` to each member who isn't the sender.

---

### `PUT /api/messages/{room_id}/{message_id}`

Edit a message (author only).

**Auth required**: Yes (message author)

**Request body**: `{ "content": "edited text" }`

**Response** `200`: updated message object.

Broadcasts `message_edited` over WebSocket.

**Errors**: `403` not the author, `404` message not found.

---

### `DELETE /api/messages/{room_id}/{message_id}`

Soft-delete a message. Author or room admin can delete.

**Auth required**: Yes (author or room admin)

Sets `is_deleted = TRUE` and `content = '[deleted]'`. Deletes attachment files from disk and their DB records.

**Response** `200`: `{ "ok": true }`

Broadcasts `message_deleted` over WebSocket.

---

### `POST /api/messages/{room_id}/{message_id}/attachments`

Upload a file attachment to an existing message.

**Auth required**: Yes (must be a member)

**Request**: `multipart/form-data` with:
- `file` (required)
- `comment` (optional string)

Size limits: images 3 MB, other files 20 MB.

**Response** `200`:
```json
{ "id": 9, "filename": "uuid_photo.jpg", "original_name": "photo.jpg", "file_size": 204800, "mime_type": "image/jpeg", "comment": null }
```

Broadcasts `new_attachment` (full message with updated attachments list) over WebSocket.

---

### `GET /api/attachments/{attachment_id}`

Download an attachment. Returns the file directly.

**Auth required**: Yes (must be a member of the room containing the message)

**Response** `200`: file with correct `Content-Type`.

**Errors**: `403` not a room member, `404` attachment not found.

---

## Friends (`/api/friends/`)

### `GET /api/friends`

List accepted friends with online presence status.

**Auth required**: Yes

**Response** `200`:
```json
[{ "id": 1, "user_id": 7, "username": "bob", "status": "online", "created_at": "..." }]
```
`status` is taken live from `ConnectionManager.presence`.

---

### `GET /api/friends/requests`

List incoming (default) or outgoing friend requests.

**Auth required**: Yes

**Query params**: `direction=outgoing` for sent requests; omit for received.

**Response** `200`:
```json
[{ "id": 3, "requester_id": 5, "username": "charlie", "message": "hey!", "created_at": "..." }]
```

---

### `POST /api/friends/request`

Send a friend request by username.

**Auth required**: Yes

**Request body**: `{ "username": "bob", "message": "optional note" }`

**Response** `200`: `{ "ok": true }`

Sends `friend_request_sent` to the requester and `friend_request_received` to the target over WebSocket.

**Errors**: `400` self-request or request already pending, `403` target has banned you, `404` user not found, `409` already friends.

---

### `DELETE /api/friends/requests/{friendship_id}`

Cancel an outgoing friend request.

**Auth required**: Yes (requester only)

**Response** `200`: `{ "ok": true }`. Sends `friend_request_cancelled` to the receiver.

---

### `POST /api/friends/requests/{friendship_id}/accept`

Accept an incoming friend request.

**Auth required**: Yes (receiver only)

**Response** `200`: `{ "ok": true }`. Sends `friend_request_accepted` to the requester.

---

### `POST /api/friends/requests/{friendship_id}/reject`

Decline an incoming friend request.

**Auth required**: Yes (receiver only)

**Response** `200`: `{ "ok": true }`. Sends `friend_request_declined` to the requester.

---

### `DELETE /api/friends/{user_id}`

Remove a friend.

**Auth required**: Yes

**Response** `200`: `{ "ok": true }`

---

## Users (`/api/users/`)

### `GET /api/users/search`

Search users by username (partial, case-insensitive). Excludes self.

**Auth required**: Yes

**Query params**: `q` (min 2 chars, required)

**Response** `200`:
```json
[{ "id": 7, "username": "bob" }]
```
Max 20 results.

---

### `GET /api/users/banned`

List users blocked by the current user.

**Auth required**: Yes

**Response** `200`:
```json
[{ "id": 7, "username": "badguy", "created_at": "..." }]
```

---

### `POST /api/users/{user_id}/ban`

Block a user (removes any existing friendship).

**Auth required**: Yes

**Response** `200`: `{ "ok": true }`

If the blocked user had a pending friend request outstanding, sends `friend_request_declined` to them over WebSocket.

**Errors**: `400` cannot ban yourself.

---

### `DELETE /api/users/{user_id}/ban`

Unblock a user.

**Auth required**: Yes

**Response** `200`: `{ "ok": true }`

---

## Personal Messages (`/api/personal/`)

### `GET /api/personal`

List all personal (DM) conversations with last message and unread count.

**Auth required**: Yes

**Response** `200`:
```json
[{
  "user_id": 7, "username": "bob", "status": "offline",
  "last_message": { "id": 55, "content": "hey", "user_id": 1, "username": "alice", "created_at": "..." },
  "unread_count": 2
}]
```

---

### `GET /api/personal/{user_id}/info`

Get (or lazily create) the personal room for a conversation. Requires friendship.

**Auth required**: Yes

**Response** `200`: `{ "room_id": 99 }`

**Errors**: `400` self-message, `403` not friends.

---

### `GET /api/personal/{user_id}/messages`

Fetch message history for a DM conversation (same pagination as room messages).

**Auth required**: Yes (must be friends or conversation must already exist)

**Query params**: `before_id`, `limit` (same as room messages).

**Response** `200`: array of message objects.

---

### `POST /api/personal/{user_id}/messages`

Send a DM. Creates the personal room if it doesn't exist yet.

**Auth required**: Yes (must be friends; neither party may have blocked the other)

**Request body**: `{ "content": "hi", "reply_to_id": null }`

**Response** `200`: the created message object.

Sends `personal_message` to both participants over WebSocket, and `unread_count_update` to the recipient.

**Errors**: `400` empty content / too long / self-message, `403` not friends or user is blocked, `404` user not found.
