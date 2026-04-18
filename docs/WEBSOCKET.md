# WebSocket

## Endpoints

| URL | Purpose |
|---|---|
| `ws://{host}/ws/global` | Cross-room notifications (friend requests, DMs, invites, unread counts) |
| `ws://{host}/ws/{room_id}` | Room-specific messages and presence |

Authentication uses the same `session_token` HTTP-only cookie as the REST API — no additional handshake required.

---

## Connection Lifecycle

### Connecting

1. Client opens the WebSocket connection; the browser automatically sends all cookies for the domain.
2. Server reads `session_token` from the cookies, validates it against the `sessions` table.
3. If invalid: server closes the connection with code **4003** and reason `"Unauthorized"`.
4. If valid (and the user is a member of the requested room for `/ws/{room_id}`): connection is accepted.
5. For `/ws/{room_id}`: server broadcasts `presence_update` (status `online`) to all room members, then sends the current presence state of every already-connected room member to the new connection.
6. Server starts a background **ping loop** that sends a `{"type":"ping"}` frame every **30 seconds**.

### While Connected

- The client may send any of the Client→Server messages described below.
- The server pushes Server→Client events as they occur (new messages, edits, deletes, presence changes, etc.).
- Both sides must handle disconnections gracefully.

### Disconnecting

- On any error or WebSocket disconnect, the server calls `ConnectionManager.disconnect`.
- If the user has no other open connections to the room, a `presence_update` (status `offline`) is broadcast to all remaining room members.
- If the user still has other open connections (multiple tabs), their presence remains `online`.

### Reconnection

No automatic reconnection is implemented in `ConnectionManager`. The frontend (`app.js`) is responsible for reconnecting after a disconnect. ⚠️ Reconnection strategy details are in the frontend code.

---

## Connection Manager Internals

`ConnectionManager` is an in-process singleton in `routers/ws.py`.

```
connections: dict[room_id, dict[user_id, list[WebSocket]]]
presence:    dict[user_id, {status, last_active, tab_count, username}]
```

- `room_id = 0` is a sentinel used for `/ws/global` connections. These are registered in `connections` for routing but do **not** trigger presence broadcasts.
- A single user opening multiple browser tabs creates multiple entries in the `list[WebSocket]` for that `user_id`.

---

## Client → Server Messages

These are JSON frames sent from the browser to the server.

### `ping`
Keep-alive. Server responds with `pong`.
```json
{ "type": "ping" }
```

### `typing`
Broadcast to all room members that this user is typing. (Room WebSocket only)
```json
{ "type": "typing" }
```

### `afk`
Mark the current user as Away. (Room WebSocket only)
```json
{ "type": "afk" }
```

### `active`
Mark the current user as back Online. (Room WebSocket only)
```json
{ "type": "active" }
```

---

## Server → Client Events

These are JSON frames pushed by the server to connected clients.

### `pong`
Response to a client `ping`.
```json
{ "type": "pong" }
```

### `ping`
Server-initiated keep-alive (every 30 s). Client should respond with `{"type":"ping"}` or ignore.
```json
{ "type": "ping" }
```

### `presence_update`
User's online status changed. Sent to all members of the room where the event occurred.
```json
{
  "type": "presence_update",
  "user_id": 7,
  "username": "bob",
  "status": "online"   // "online" | "afk" | "offline"
}
```

### `typing`
A user is currently typing. Sent to all room members.
```json
{
  "type": "typing",
  "user_id": 7,
  "username": "bob"
}
```

### `new_message`
A new message was posted to the room.
```json
{
  "type": "new_message",
  "message": {
    "id": 101, "room_id": 3, "user_id": 1, "username": "alice",
    "content": "hello", "reply_to_id": null, "reply_to": null,
    "is_edited": false, "is_deleted": false,
    "created_at": "2026-04-18T10:00:00Z", "updated_at": "...",
    "attachments": []
  }
}
```

### `message_edited`
A message was edited.
```json
{
  "type": "message_edited",
  "message": { /* same shape as new_message.message */ }
}
```

### `message_deleted`
A message was soft-deleted.
```json
{
  "type": "message_deleted",
  "message_id": 101,
  "room_id": 3
}
```

### `new_attachment`
An attachment was uploaded to an existing message. Contains the full updated message object.
```json
{
  "type": "new_attachment",
  "message": { /* same shape as new_message.message, with attachments populated */ }
}
```

### `unread_count_update`
Sent directly to a specific user (via `send_to_user`) when their unread count for a room changes.
```json
{
  "type": "unread_count_update",
  "data": {
    "room_id": 3,
    "count": 5,
    "user_id": 7   // present only for personal/DM rooms — the other participant's ID
  }
}
```

### `personal_message`
A DM was sent. Delivered to both sender and recipient via `send_to_user`.
```json
{
  "type": "personal_message",
  "message": { /* same shape as new_message.message */ }
}
```

### `room_added`
Current user was invited into a room.
```json
{
  "type": "room_added",
  "room": {
    "id": 5, "name": "secret", "description": null,
    "visibility": "private", "owner_id": 1,
    "created_at": "...", "member_count": 4
  },
  "invited_by": "alice"
}
```

### `room_member_banned`
Broadcast to all room members when someone is banned from the room.
```json
{
  "type": "room_member_banned",
  "data": {
    "room_id": 3,
    "user_id": 7,
    "username": "bob",
    "banned_by": "alice"
  }
}
```

### `you_were_banned`
Sent directly to the user who was banned from a room.
```json
{
  "type": "you_were_banned",
  "data": {
    "room_id": 3,
    "room_name": "general"
  }
}
```

### `friend_request_sent`
Sent to the requester after successfully sending a friend request.
```json
{
  "type": "friend_request_sent",
  "data": {
    "friendship_id": 10,
    "to_user": { "id": 7, "username": "bob" },
    "status": "pending",
    "created_at": "..."
  }
}
```

### `friend_request_received`
Sent to the target of a friend request.
```json
{
  "type": "friend_request_received",
  "data": {
    "friendship_id": 10,
    "from_user": { "id": 1, "username": "alice" },
    "status": "pending",
    "created_at": "..."
  }
}
```

### `friend_request_cancelled`
Sent to the receiver when the requester cancels their outgoing request.
```json
{
  "type": "friend_request_cancelled",
  "from_user_id": 1
}
```

### `friend_request_accepted`
Sent to the original requester when their request is accepted.
```json
{
  "type": "friend_request_accepted",
  "by_user_id": 7,
  "by_username": "bob"
}
```

### `friend_request_declined`
Sent to the original requester when their request is rejected, or when they are blocked by the target user.
```json
{
  "type": "friend_request_declined",
  "by_user_id": 7,
  "by_username": "bob"
}
```
