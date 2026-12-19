"""Asyncpg connection pool manager with retry and graceful shutdown."""

import asyncio
import logging
from typing import Optional

import asyncpg

logger = logging.getLogger(__name__)


class Database:
    """Manages the asyncpg connection pool for Supabase PostgreSQL."""

    def __init__(self, dsn: str, min_size: int = 2, max_size: int = 10) -> None:
        self._dsn = dsn
        self._min_size = min_size
        self._max_size = max_size
        self.pool: Optional[asyncpg.Pool] = None

    async def connect(self, retries: int = 5, base_delay: float = 1.5) -> None:
        """Create the connection pool with exponential backoff retries."""
        last_error: Optional[Exception] = None
        use_ssl = "require" if (
            ("supabase.co" in self._dsn or "supabase.com" in self._dsn)
            and "sslmode=" not in self._dsn
        ) else None

        for attempt in range(1, retries + 1):
            try:
                pool_kwargs = dict(
                    dsn=self._dsn,
                    min_size=self._min_size,
                    max_size=self._max_size,
                    command_timeout=30,
                    statement_cache_size=0,  # Safe for Supabase PgBouncer transaction pooler
                )
                if use_ssl:
                    pool_kwargs["ssl"] = use_ssl
                self.pool = await asyncpg.create_pool(**pool_kwargs)
                async with self.pool.acquire() as conn:
                    await conn.execute("SELECT 1")
                logger.info("Connected to Supabase PostgreSQL pool successfully.")
                return
            except Exception as exc:
                last_error = exc
                delay = base_delay * (2 ** (attempt - 1))
                logger.warning(
                    "Database connection attempt %d/%d failed: %s. Retrying in %.1fs...",
                    attempt,
                    retries,
                    exc,
                    delay,
                )
                await asyncio.sleep(delay)

        raise RuntimeError(f"Could not connect to PostgreSQL after {retries} attempts: {last_error}")

    async def healthcheck(self) -> bool:
        """Return True if database pool is responsive."""
        if not self.pool:
            return False
        try:
            async with self.pool.acquire() as conn:
                val = await conn.fetchval("SELECT 1")
                return val == 1
        except Exception as exc:
            logger.error("Database healthcheck failed: %s", exc)
            return False

    async def close(self) -> None:
        """Gracefully close all connections in the pool."""
        if self.pool:
            await self.pool.close()
            self.pool = None
            logger.info("Database connection pool closed.")
