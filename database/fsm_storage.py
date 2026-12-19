"""Persistent aiogram FSM Storage backed by Supabase PostgreSQL."""

import json
from typing import Any, Dict, Mapping, Optional

from aiogram.fsm.state import State
from aiogram.fsm.storage.base import BaseStorage, StateType, StorageKey
import asyncpg


class SupabaseFSMStorage(BaseStorage):
    """Stores all aiogram FSM states and wizard data in Supabase PostgreSQL."""

    def __init__(self, pool: asyncpg.Pool) -> None:
        self.pool = pool

    @staticmethod
    def _build_key(key: StorageKey) -> str:
        parts = [
            str(key.bot_id),
            str(key.chat_id),
            str(key.user_id),
            str(key.thread_id or ""),
            str(key.business_connection_id or ""),
            key.destiny or "default",
        ]
        return ":".join(parts)

    async def set_state(self, key: StorageKey, state: StateType = None) -> None:
        storage_key = self._build_key(key)
        state_str = state.state if isinstance(state, State) else state
        async with self.pool.acquire() as conn:
            await conn.execute(
                """
                INSERT INTO bot_fsm_states (key, state, data, updated_at)
                VALUES ($1, $2, '{}'::jsonb, NOW())
                ON CONFLICT (key) DO UPDATE SET
                    state = EXCLUDED.state,
                    updated_at = NOW();
                """,
                storage_key,
                state_str,
            )

    async def get_state(self, key: StorageKey) -> Optional[str]:
        storage_key = self._build_key(key)
        async with self.pool.acquire() as conn:
            val = await conn.fetchval(
                "SELECT state FROM bot_fsm_states WHERE key = $1;",
                storage_key,
            )
            return str(val) if val is not None else None

    async def set_data(self, key: StorageKey, data: Mapping[str, Any]) -> None:
        storage_key = self._build_key(key)
        payload = json.dumps(dict(data))
        async with self.pool.acquire() as conn:
            await conn.execute(
                """
                INSERT INTO bot_fsm_states (key, state, data, updated_at)
                VALUES ($1, NULL, $2::jsonb, NOW())
                ON CONFLICT (key) DO UPDATE SET
                    data = EXCLUDED.data,
                    updated_at = NOW();
                """,
                storage_key,
                payload,
            )

    async def get_data(self, key: StorageKey) -> Dict[str, Any]:
        storage_key = self._build_key(key)
        async with self.pool.acquire() as conn:
            raw = await conn.fetchval(
                "SELECT data FROM bot_fsm_states WHERE key = $1;",
                storage_key,
            )
            if raw is None:
                return {}
            if isinstance(raw, str):
                return json.loads(raw)
            return dict(raw)

    async def close(self) -> None:
        # Pool lifecycle is managed by Database.close()
        return None
