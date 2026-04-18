# Frontend Skill

Read this file before implementing any frontend functionality.

## Page Structure

```html
<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>App Name</title>
  <link rel="stylesheet" href="style.css">
</head>
<body>
  <div id="app">
    <!-- content here -->
  </div>
  <script src="app.js"></script>
</body>
</html>
```

## Fetch API Pattern

```javascript
// Always use this pattern for API calls
async function fetchData(url, options = {}) {
    try {
        showLoading();
        const response = await fetch(url, {
            headers: { 'Content-Type': 'application/json' },
            ...options
        });

        if (!response.ok) {
            const error = await response.json();
            throw new Error(error.detail || 'Request failed');
        }

        return await response.json();
    } catch (error) {
        showError(error.message);
        return null;
    } finally {
        hideLoading();
    }
}

// GET
const items = await fetchData('/api/items');

// POST
const item = await fetchData('/api/items', {
    method: 'POST',
    body: JSON.stringify({ name: 'test', value: '123' })
});

// DELETE
await fetchData(`/api/items/${id}`, { method: 'DELETE' });
```

## Loading and Error States

```javascript
function showLoading() {
    document.getElementById('loading').style.display = 'block';
    document.getElementById('content').style.display = 'none';
}

function hideLoading() {
    document.getElementById('loading').style.display = 'none';
    document.getElementById('content').style.display = 'block';
}

function showError(message) {
    const el = document.getElementById('error');
    el.textContent = message;
    el.style.display = 'block';
    setTimeout(() => el.style.display = 'none', 5000);
}
```

```html
<div id="loading" style="display:none">Loading...</div>
<div id="error" class="error" style="display:none"></div>
<div id="content"></div>
```

## Render List Pattern

```javascript
function renderItems(items) {
    const container = document.getElementById('items-list');

    if (!items || items.length === 0) {
        container.innerHTML = '<p class="empty">No items yet</p>';
        return;
    }

    container.innerHTML = items.map(item => `
        <div class="item ${item.status}" data-id="${item.id}">
            <span class="item-name">${escapeHtml(item.name)}</span>
            <span class="item-value">${escapeHtml(item.value)}</span>
            <button class="btn-delete" onclick="deleteItem(${item.id})">Delete</button>
        </div>
    `).join('');
}

// Always escape HTML to prevent XSS
function escapeHtml(text) {
    const div = document.createElement('div');
    div.textContent = text;
    return div.innerHTML;
}
```

## Form Handling

```javascript
// Never use <form> submit — use button click
document.getElementById('submit-btn').addEventListener('click', async () => {
    const name = document.getElementById('name-input').value.trim();
    const value = document.getElementById('value-input').value.trim();

    if (!name) {
        showError('Name is required');
        return;
    }

    const item = await fetchData('/api/items', {
        method: 'POST',
        body: JSON.stringify({ name, value })
    });

    if (item) {
        // Clear inputs
        document.getElementById('name-input').value = '';
        document.getElementById('value-input').value = '';
        // Refresh list
        loadItems();
    }
});
```

## Page Load Pattern

```javascript
// Always load data on page load
document.addEventListener('DOMContentLoaded', async () => {
    await loadItems();
    connectWebSocket(); // if needed
});

async function loadItems() {
    const items = await fetchData('/api/items');
    if (items) renderItems(items);
}
```

## CSS Conventions

```css
/* Variables */
:root {
    --color-primary: #378ADD;
    --color-danger: #E24B4A;
    --color-warning: #EF9F27;
    --color-success: #1D9E75;
    --color-bg: #f5f5f3;
    --color-surface: #ffffff;
    --color-border: rgba(0,0,0,0.1);
    --color-text: #1a1a1a;
    --color-text-muted: #888888;
    --radius: 8px;
    --radius-lg: 12px;
}

/* Reset */
*, *::before, *::after { box-sizing: border-box; margin: 0; padding: 0; }
body { font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif; background: var(--color-bg); color: var(--color-text); }

/* Card */
.card { background: var(--color-surface); border: 1px solid var(--color-border); border-radius: var(--radius-lg); padding: 1rem 1.25rem; }

/* Button */
.btn { padding: 8px 16px; border: 1px solid var(--color-border); border-radius: var(--radius); background: var(--color-surface); cursor: pointer; font-size: 13px; }
.btn-primary { background: var(--color-primary); color: white; border-color: transparent; }
.btn-danger { background: var(--color-danger); color: white; border-color: transparent; }

/* Status badges */
.badge { font-size: 11px; padding: 2px 8px; border-radius: 4px; font-weight: 500; }
.badge-success { background: #EAF3DE; color: #3B6D11; }
.badge-danger { background: #FCEBEB; color: #A32D2D; }
.badge-warning { background: #FAEEDA; color: #633806; }

/* Loading */
.loading { text-align: center; padding: 2rem; color: var(--color-text-muted); }

/* Error */
.error { background: #FCEBEB; color: #A32D2D; padding: 10px 14px; border-radius: var(--radius); margin: 8px 0; }
```

## Nginx Dockerfile for Frontend

```dockerfile
FROM nginx:alpine
COPY . /usr/share/nginx/html
COPY nginx.conf /etc/nginx/conf.d/default.conf
```

```nginx
# nginx.conf
server {
    listen 80;

    location / {
        root /usr/share/nginx/html;
        index index.html;
        try_files $uri $uri/ /index.html;
    }

    location /api/ {
        proxy_pass http://backend:8000;
        proxy_set_header Host $host;
    }

    location /ws/ {
        proxy_pass http://backend:8000;
        proxy_http_version 1.1;
        proxy_set_header Upgrade $http_upgrade;
        proxy_set_header Connection "upgrade";
        proxy_set_header Host $host;
    }
}
```
