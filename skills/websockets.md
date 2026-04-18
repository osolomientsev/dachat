# WebSockets Skill

Read this file before implementing any WebSocket functionality.

## FastAPI Backend — Basic Setup

```python
# main.py
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from typing import List

app = FastAPI()

# Connection manager — always use this pattern
class ConnectionManager:
    def __init__(self):
        self.active_connections: List[WebSocket] = []

    async def connect(self, websocket: WebSocket):
        await websocket.accept()
        self.active_connections.append(websocket)

    def disconnect(self, websocket: WebSocket):
        self.active_connections.remove(websocket)

    async def broadcast(self, message: dict):
        """Send message to ALL connected clients"""
        import json
        for connection in self.active_connections:
            try:
                await connection.send_text(json.dumps(message))
            except Exception:
                pass  # Client disconnected, skip

    async def send_personal(self, message: dict, websocket: WebSocket):
        """Send message to ONE client"""
        import json
        await websocket.send_text(json.dumps(message))

manager = ConnectionManager()
```

## WebSocket Route

```python
@app.websocket("/ws/{client_id}")
async def websocket_endpoint(websocket: WebSocket, client_id: str):
    await manager.connect(websocket)
    try:
        while True:
            # Wait for message from client
            data = await websocket.receive_text()
            import json
            message = json.loads(data)

            # Handle message
            await handle_message(message, websocket, client_id)

    except WebSocketDisconnect:
        manager.disconnect(websocket)
        # Notify others that client left
        await manager.broadcast({
            "type": "user_left",
            "client_id": client_id
        })
```

## Message Format Convention
Always use typed messages:
```json
{
  "type": "message_type",
  "data": { ... },
  "timestamp": "2026-04-18T10:00:00Z"
}
```

Message types example:
```python
# Server → Client
{"type": "state_update", "data": {...}}
{"type": "error", "data": {"message": "..."}}
{"type": "user_joined", "data": {"client_id": "..."}}
{"type": "user_left", "data": {"client_id": "..."}}

# Client → Server
{"type": "action", "data": {...}}
{"type": "ping", "data": {}}
```

## Broadcasting State Changes
When backend state changes — broadcast to all clients immediately:

```python
async def update_state(new_data: dict):
    # 1. Update database
    await db.execute("UPDATE ...")

    # 2. Broadcast to all connected clients
    await manager.broadcast({
        "type": "state_update",
        "data": new_data,
        "timestamp": datetime.utcnow().isoformat()
    })
```

## Frontend — JavaScript Client

```javascript
// app.js — WebSocket client
class WSClient {
    constructor(url) {
        this.url = url;
        this.ws = null;
        this.handlers = {};
        this.reconnectDelay = 2000;
    }

    connect() {
        this.ws = new WebSocket(this.url);

        this.ws.onopen = () => {
            console.log('WebSocket connected');
            this.onConnected();
        };

        this.ws.onmessage = (event) => {
            const message = JSON.parse(event.data);
            this.handleMessage(message);
        };

        this.ws.onclose = () => {
            console.log('WebSocket disconnected, reconnecting...');
            setTimeout(() => this.connect(), this.reconnectDelay);
        };

        this.ws.onerror = (error) => {
            console.error('WebSocket error:', error);
        };
    }

    handleMessage(message) {
        const handler = this.handlers[message.type];
        if (handler) {
            handler(message.data);
        }
    }

    on(type, handler) {
        this.handlers[type] = handler;
        return this; // allow chaining
    }

    send(type, data = {}) {
        if (this.ws && this.ws.readyState === WebSocket.OPEN) {
            this.ws.send(JSON.stringify({
                type,
                data,
                timestamp: new Date().toISOString()
            }));
        }
    }

    onConnected() {
        // Override in usage if needed
    }
}

// Usage
const clientId = Math.random().toString(36).substr(2, 9);
const ws = new WSClient(`ws://localhost:8000/ws/${clientId}`);

ws.on('state_update', (data) => {
    // Re-render UI with new data
    renderDashboard(data);
});

ws.on('error', (data) => {
    showError(data.message);
});

ws.connect();
```

## Sending Actions from Frontend

```javascript
// User does something → send to server
document.getElementById('submit-btn').addEventListener('click', () => {
    ws.send('action', {
        action_type: 'submit',
        payload: { value: 'something' }
    });
});
```

## Real-time UI Update Pattern

```javascript
// Always update UI immediately on WS message
ws.on('state_update', (data) => {
    // Update DOM without page reload
    document.getElementById('counter').textContent = data.count;
    document.getElementById('status').className = `status ${data.status}`;

    // Re-render list if needed
    renderList(data.items);
});

function renderList(items) {
    const container = document.getElementById('list');
    container.innerHTML = items.map(item => `
        <div class="item ${item.status}">
            <span>${item.name}</span>
            <span>${item.value}</span>
        </div>
    `).join('');
}
```

## Connection Status Indicator

```javascript
// Show connection status in UI
ws.ws.onopen = () => {
    document.getElementById('ws-status').textContent = '● Connected';
    document.getElementById('ws-status').className = 'status-ok';
};

ws.ws.onclose = () => {
    document.getElementById('ws-status').textContent = '○ Reconnecting...';
    document.getElementById('ws-status').className = 'status-warn';
};
```

```html
<!-- In HTML -->
<span id="ws-status" class="status-warn">○ Connecting...</span>
```

## Docker — Expose WebSocket Port
WebSockets work through the same HTTP port — no extra config needed:
```yaml
# docker-compose.yml
backend:
  ports:
    - "8000:8000"  # HTTP + WebSocket both on 8000
```

Frontend connects to:
```javascript
const wsUrl = `ws://localhost:8000/ws/${clientId}`;
// In production behind nginx:
// const wsUrl = `wss://yourdomain.com/ws/${clientId}`;
```

## Nginx Config for WebSocket Proxy (frontend Dockerfile)
```nginx
location /ws/ {
    proxy_pass http://backend:8000;
    proxy_http_version 1.1;
    proxy_set_header Upgrade $http_upgrade;
    proxy_set_header Connection "upgrade";
    proxy_set_header Host $host;
}

location /api/ {
    proxy_pass http://backend:8000;
}
```

## Common Mistakes to Avoid
- Never forget `await websocket.accept()` — connection won't work without it
- Always wrap receive in try/except WebSocketDisconnect
- Never send to disconnected client — wrap broadcast in try/except
- Always parse/stringify JSON — WebSocket sends strings, not objects
- Always reconnect on close — network drops happen
