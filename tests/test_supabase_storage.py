"""Tests for SupabaseFSMStorage and SupabaseStorageService."""

from contextlib import asynccontextmanager
from typing import Any, Dict

from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.storage.base import StorageKey
import pytest

from database.fsm_storage import SupabaseFSMStorage
from services.storage_service import SupabaseStorageService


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


@pytest.mark.asyncio
async def test_supabase_storage_service_config_and_urls():
    unconfigured = SupabaseStorageService()
    assert unconfigured.is_configured is False
    assert await unconfigured.upload_bytes(b"hello", "projects", "a.png") is None

    configured = SupabaseStorageService(
        supabase_url="https://xyz.supabase.co/",
        service_role_key="service_key",
        bucket="vault-media",
    )
    assert configured.is_configured is True
    assert (
        configured.public_url("projects/logo.jpg")
        == "https://xyz.supabase.co/storage/v1/object/public/vault-media/projects/logo.jpg"
    )
