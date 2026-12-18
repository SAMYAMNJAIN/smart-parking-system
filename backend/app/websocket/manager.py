"""In-process WebSocket broadcaster for slot updates.

Routes are synchronous (run in FastAPI's thread pool), so broadcast() schedules the
async send on the main event loop. This works on BOTH standalone and sharded MongoDB.
(MongoDB Change Streams would need a replica set / sharded cluster; we do not depend on them.)
"""
import asyncio
import json

from fastapi import WebSocket


class ConnectionManager:
    def __init__(self) -> None:
        self.active: set[WebSocket] = set()
        self.loop: asyncio.AbstractEventLoop | None = None

    async def connect(self, ws: WebSocket) -> None:
        await ws.accept()
        self.active.add(ws)

    def disconnect(self, ws: WebSocket) -> None:
        self.active.discard(ws)

    async def _send_all(self, message: str) -> None:
        dead = []
        for ws in list(self.active):
            try:
                await ws.send_text(message)
            except Exception:
                dead.append(ws)
        for ws in dead:
            self.disconnect(ws)

    def broadcast(self, event: dict) -> None:
        if not self.active or self.loop is None:
            return
        msg = json.dumps(event, default=str)
        try:
            asyncio.run_coroutine_threadsafe(self._send_all(msg), self.loop)
        except RuntimeError:
            pass


manager = ConnectionManager()
