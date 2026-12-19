"""Tests for SupabaseFSMStorage."""

from contextlib import asynccontextmanager
from typing import Any, Dict

from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.storage.base import StorageKey
import pytest

from database.fsm_storage import SupabaseFSMStorage


class _SampleState(StatesGroup):
    step_one = State()


class _FakeConn:
    def __init__(self, store: Dict[str, Dict[str, Any]]) -> None:
        self.store = store

    async def execute(self, query: str, *args: Any) -> None:
        key = args[0]
        if "SET\n                    state = EXCLUDED.state" in query:
            rec = self.store.setdefault(key, {"state": None, "data": "{}"})
            rec["state"] = args[1]
        elif "SET\n                    data = EXCLUDED.data" in query:
            rec = self.store.setdefault(key, {"state": None, "data": "{}"})
            rec["data"] = args[1]

    async def fetchval(self, query: str, key: str) -> Any:
        rec = self.store.get(key)
        if not rec:
            return None
        if "SELECT state" in query:
            return rec["state"]
        if "SELECT data" in query:
            return rec["data"]
        return None


class _FakePool:
    def __init__(self) -> None:
        self.store: Dict[str, Dict[str, Any]] = {}

    @asynccontextmanager
    async def acquire(self):
        yield _FakeConn(self.store)


@pytest.mark.asyncio
async def test_supabase_fsm_storage_roundtrip():
    pool = _FakePool()
    storage = SupabaseFSMStorage(pool)  # type: ignore[arg-type]
    key = StorageKey(bot_id=1, chat_id=222, user_id=222)

    assert await storage.get_state(key) is None
    assert await storage.get_data(key) == {}

    await storage.set_state(key, _SampleState.step_one)
    await storage.set_data(key, {"project": "Vault", "count": 3})

    assert await storage.get_state(key) == _SampleState.step_one.state
    assert await storage.get_data(key) == {"project": "Vault", "count": 3}

    await storage.set_state(key, None)
    assert await storage.get_state(key) is None
    assert await storage.get_data(key) == {"project": "Vault", "count": 3}
