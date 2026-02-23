from typing import Dict, Set
import asyncio
import json
from fastapi import WebSocket

class ConnectionManager:
    def __init__(self):
        self.conns: Dict[str, Set[WebSocket]] = {}
        self._lock = asyncio.Lock()

    async def connect(self, session_id: str, ws: WebSocket):
        await ws.accept()
        async with self._lock:
            self.conns.setdefault(session_id, set()).add(ws)

    async def disconnect(self, session_id: str, ws: WebSocket):
        async with self._lock:
            s = self.conns.get(session_id)
            if s:
                s.discard(ws)
                if not s:
                    del self.conns[session_id]

    async def send(self, session_id: str, message: str):
        async with self._lock:
            conns = list(self.conns.get(session_id, set()))
        for ws in conns:
            try:
                await ws.send_text(message)
            except Exception:
                await self.disconnect(session_id, ws)

ws_mgr = ConnectionManager()

