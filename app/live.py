"""In-process vault change fan-out for connected clients.

Notify after the DB commit so listeners that immediately `POST /sync` see the
new ciphertext. The hub is per-process: pair it with `GET /sync/revision`
polling so multi-worker deployments still converge.
"""

from __future__ import annotations

import asyncio
from collections import defaultdict
from contextvars import ContextVar
from uuid import UUID

from fastapi import WebSocket

_pending_user: ContextVar[UUID | None] = ContextVar(
    "openkey_vault_changed_user",
    default=None,
)


def mark_vault_changed(user_id: UUID) -> None:
    """Record that this request mutated vault ciphertext for ``user_id``."""
    _pending_user.set(user_id)


def take_vault_changed() -> UUID | None:
    """Return and clear the pending vault-change user for this request."""
    user_id = _pending_user.get()
    _pending_user.set(None)
    return user_id


class VaultLiveHub:
    """Tracks authenticated `/sync/live` sockets keyed by user id."""

    def __init__(self) -> None:
        self._sockets: dict[UUID, set[WebSocket]] = defaultdict(set)
        self._lock = asyncio.Lock()

    async def subscribe(self, user_id: UUID, websocket: WebSocket) -> None:
        async with self._lock:
            self._sockets[user_id].add(websocket)

    async def unsubscribe(self, user_id: UUID, websocket: WebSocket) -> None:
        async with self._lock:
            sockets = self._sockets.get(user_id)
            if not sockets:
                return
            sockets.discard(websocket)
            if not sockets:
                self._sockets.pop(user_id, None)

    async def notify(self, user_id: UUID, server_revision: int | None = None) -> None:
        payload: dict[str, object] = {"type": "vault"}
        if server_revision is not None:
            payload["server_revision"] = server_revision
        async with self._lock:
            targets = list(self._sockets.get(user_id, ()))
        stale: list[WebSocket] = []
        for websocket in targets:
            try:
                await websocket.send_json(payload)
            except Exception:
                stale.append(websocket)
        for websocket in stale:
            await self.unsubscribe(user_id, websocket)


vault_live_hub = VaultLiveHub()
