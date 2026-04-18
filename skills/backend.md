# Backend Skill

Read this file before implementing any backend functionality.

## FastAPI App Setup

```python
# main.py
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from contextlib import asynccontextmanager
from database import init_db

@asynccontextmanager
async def lifespan(app: FastAPI):
    await init_db()  # runs on startup
    yield
    # cleanup on shutdown if needed

app = FastAPI(lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# Include routers
from routers import items, ws
app.include_router(items.router, prefix="/api")
app.include_router(ws.router)

# Serve frontend static files
app.mount("/", StaticFiles(directory="../frontend", html=True), name="frontend")
```

## Router Pattern

```python
# routers/items.py
from fastapi import APIRouter, HTTPException
from models import ItemCreate, ItemResponse
from database import get_db

router = APIRouter()

@router.get("/items", response_model=list[ItemResponse])
async def get_items():
    db = await get_db()
    rows = await db.fetch("SELECT * FROM items ORDER BY created_at DESC")
    return [dict(row) for row in rows]

@router.post("/items", response_model=ItemResponse)
async def create_item(item: ItemCreate):
    db = await get_db()
    row = await db.fetchrow(
        "INSERT INTO items (name, value) VALUES ($1, $2) RETURNING *",
        item.name, item.value
    )
    return dict(row)

@router.delete("/items/{item_id}")
async def delete_item(item_id: int):
    db = await get_db()
    result = await db.execute("DELETE FROM items WHERE id = $1", item_id)
    if result == "DELETE 0":
        raise HTTPException(status_code=404, detail="Item not found")
    return {"ok": True}
```

## Response Models

```python
# models.py
from pydantic import BaseModel
from datetime import datetime
from typing import Optional

class ItemCreate(BaseModel):
    name: str
    value: str

class ItemResponse(BaseModel):
    id: int
    name: str
    value: str
    created_at: datetime

class ErrorResponse(BaseModel):
    error: str
    detail: Optional[str] = None
```

## Config

```python
# config.py
from pydantic_settings import BaseSettings

class Settings(BaseSettings):
    database_url: str
    anthropic_api_key: str = ""
    secret_key: str = "dev-secret-change-in-prod"

    class Config:
        env_file = ".env"

settings = Settings()
```

## Error Handling

```python
from fastapi import HTTPException
from fastapi.responses import JSONResponse

# Use HTTPException for expected errors
@router.get("/items/{id}")
async def get_item(id: int):
    item = await db.fetchrow("SELECT * FROM items WHERE id = $1", id)
    if not item:
        raise HTTPException(status_code=404, detail="Item not found")
    return dict(item)

# Global error handler
@app.exception_handler(Exception)
async def global_exception_handler(request, exc):
    return JSONResponse(
        status_code=500,
        content={"error": "Internal server error", "detail": str(exc)}
    )
```

## Requirements.txt

```
fastapi==0.115.0
uvicorn==0.30.0
asyncpg==0.29.0
pydantic==2.8.0
pydantic-settings==2.3.0
python-dotenv==1.0.1
anthropic==0.34.0
```

## Dockerfile

```dockerfile
FROM python:3.11-slim

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000"]
```
