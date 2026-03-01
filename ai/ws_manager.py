import asyncio
import logging
import time

from fastapi import WebSocket

logger = logging.getLogger(__name__)


class WSManager:
    """Manages WebSocket connections and broadcasts processor updates to the frontend."""

    def __init__(self):
        self._connections: list[WebSocket] = []
        self._lock = asyncio.Lock()
        self._latest: dict[str, dict] = {}

    async def connect(self, ws: WebSocket):
        await ws.accept()
        async with self._lock:
            self._connections.append(ws)
        # Send current state snapshot to newly connected client
        for data in self._latest.values():
            try:
                await ws.send_json(data)
            except Exception:
                pass

    async def disconnect(self, ws: WebSocket):
        async with self._lock:
            if ws in self._connections:
                self._connections.remove(ws)

    async def broadcast(self, processor: str, data: dict):
        message = {
            "type": "processor_update",
            "processor": processor,
            "data": data,
            "timestamp": time.time(),
        }
        self._latest[processor] = message
        await self._send_all(message)

    async def broadcast_transcript(self, speaker: str, text: str):
        message = {
            "type": "transcript",
            "speaker": speaker,
            "text": text,
            "timestamp": time.time(),
        }
        await self._send_all(message)

    async def _send_all(self, message: dict):
        async with self._lock:
            dead: list[WebSocket] = []
            for ws in self._connections:
                try:
                    await ws.send_json(message)
                except Exception:
                    dead.append(ws)
            for ws in dead:
                self._connections.remove(ws)


ws_manager = WSManager()
