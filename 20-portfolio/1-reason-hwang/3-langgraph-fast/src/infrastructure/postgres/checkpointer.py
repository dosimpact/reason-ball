from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Any

from infrastructure.postgres.migrations import prepare_schema


@dataclass
class PostgresRuntime:
    conninfo: str
    profile: str
    schema: str = "langgraph"
    pool: Any = None
    checkpointer: Any = None
    initialize_schema: bool = True
    idle_transaction_timeout_ms: int | None = None

    async def open(self) -> PostgresRuntime:
        try:
            from psycopg.rows import dict_row
            from psycopg_pool import AsyncConnectionPool

            from infrastructure.postgres.checkpoint_retention import (
                RetainingPostgresSaver,
            )
        except ImportError as exc:
            raise RuntimeError(
                "PostgreSQL runtime dependencies are not installed"
            ) from exc

        options = f"-c search_path={self.schema},public"
        if self.idle_transaction_timeout_ms is not None:
            options += (
                " -c idle_in_transaction_session_timeout="
                f"{self.idle_transaction_timeout_ms}ms"
            )
        self.pool = AsyncConnectionPool(
            conninfo=self.conninfo,
            kwargs={
                "autocommit": True,
                "prepare_threshold": 0,
                "row_factory": dict_row,
                "options": options,
            },
            min_size=int(os.getenv("LANGGRAPH_DB_POOL_MIN", "1")),
            max_size=int(os.getenv("LANGGRAPH_DB_POOL_MAX", "8")),
            timeout=float(os.getenv("LANGGRAPH_DB_POOL_TIMEOUT", "5")),
            open=False,
        )
        await self.pool.open()
        if self.initialize_schema:
            async with self.pool.connection() as connection:
                await prepare_schema(
                    connection,
                    profile=self.profile,
                    schema=self.schema,
                )
        self.checkpointer = RetainingPostgresSaver(self.pool)
        if self.profile == "local" and self.initialize_schema:
            await self.checkpointer.setup()
        return self

    async def close(self) -> None:
        if self.pool is not None:
            await self.pool.close()
            self.pool = None
            self.checkpointer = None
