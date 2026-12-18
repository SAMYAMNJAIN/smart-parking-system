"""Smart Parking Availability and Reservation System - FastAPI entry point.

Run from the project root:
    python -m uvicorn backend.app.main:app --reload
"""
import asyncio
from contextlib import asynccontextmanager

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware

from backend.app.config import get_settings
from backend.app.database.connection import deployment_info, get_client, get_db
from backend.app.database.setup import ensure_collections, ensure_indexes
from backend.app.routers import admin, auth, parking, reservations, slots
from backend.app.websocket.manager import manager


@asynccontextmanager
async def lifespan(app: FastAPI):
    manager.loop = asyncio.get_running_loop()
    try:
        db = get_db()
        ensure_collections(db)
        ensure_indexes(db)
    except Exception as e:  # app still starts; /health will report the problem
        print(f"[startup] MongoDB not ready: {e}")
    yield


settings = get_settings()
app = FastAPI(title="Smart Parking Availability and Reservation System", version="1.0.0", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=settings.cors_list, allow_credentials=True,
                   allow_methods=["*"], allow_headers=["*"])

app.include_router(auth.router)
app.include_router(parking.router)
app.include_router(slots.router)
app.include_router(reservations.router)
app.include_router(admin.router)


@app.get("/", tags=["general"])
def home():
    return {"message": "Smart Parking Availability and Reservation System API", "docs": "/docs"}


@app.get("/health", tags=["general"])
def health():
    try:
        get_client().admin.command("ping")
        info = deployment_info()
        return {"status": "ok", "database": "connected", "db_name": settings.MONGO_DB,
                "deployment": info["mode"], "mongodb_version": info.get("version")}
    except Exception as e:
        return {"status": "error", "database": "disconnected", "detail": str(e)}


@app.websocket("/ws/slots")
async def ws_slots(ws: WebSocket):
    await manager.connect(ws)
    try:
        while True:
            await ws.receive_text()  # keep-alive; client messages are ignored
    except WebSocketDisconnect:
        manager.disconnect(ws)
