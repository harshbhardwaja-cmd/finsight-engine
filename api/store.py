"""
In-memory session store.

Deliberate v1 simplification (documented, not accidental): sessions live in a
process-local dict, keyed by a UUID. This is fine for a single-worker demo
deployment but will not survive a restart or scale across workers.

Swap-out path for v2: implement the same three methods (create, get, delete)
against Redis or Postgres and nothing above this module needs to change —
routes only ever call SessionStore, never touch storage directly.
"""
from __future__ import annotations
import uuid
from typing import Any


class SessionStore:
    def __init__(self):
        self._sessions: dict[str, dict[str, Any]] = {}

    def create(self, dataset: dict[str, Any]) -> str:
        session_id = str(uuid.uuid4())
        self._sessions[session_id] = dataset
        return session_id

    def get(self, session_id: str) -> dict[str, Any] | None:
        return self._sessions.get(session_id)

    def delete(self, session_id: str) -> None:
        self._sessions.pop(session_id, None)

    def exists(self, session_id: str) -> bool:
        return session_id in self._sessions


store = SessionStore()
