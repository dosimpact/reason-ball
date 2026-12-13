"""Prune real checkpoint rows for the single-worker PostgreSQL-backed saver."""

from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.base import Checkpoint
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from psycopg import AsyncConnection
from psycopg.rows import DictRow
from psycopg_pool import AsyncConnectionPool


class RetainingPostgresSaver(AsyncPostgresSaver):
    def __init__(self, pool: AsyncConnectionPool[AsyncConnection[DictRow]]):
        super().__init__(pool)
        self.pool = pool

    async def keep_latest(self, thread_id: str) -> None:
        async with self.pool.connection() as conn, conn.transaction():
            # Older checkpoints still need their parent's pending sends. Load
            # through the saver, which migrates them to channel values on read.
            legacy = await conn.execute(
                """SELECT checkpoint_ns FROM (
                    SELECT DISTINCT ON (checkpoint_ns) checkpoint_ns, checkpoint
                    FROM checkpoints WHERE thread_id = %s
                    ORDER BY checkpoint_ns, checkpoint_id DESC
                ) latest WHERE (checkpoint->>'v')::int < 4""",
                (thread_id,),
            )
            saver = AsyncPostgresSaver(conn, serde=self.serde)
            for row in await legacy.fetchall():
                config: RunnableConfig = {
                    "configurable": {"thread_id": thread_id, "checkpoint_ns": row["checkpoint_ns"]},
                }
                item = await saver.aget_tuple(config)
                assert item is not None
                checkpoint: Checkpoint = {**item.checkpoint, "v": 4}
                await saver.aput(config, checkpoint, item.metadata, checkpoint["channel_versions"])

            await conn.execute(
                """DELETE FROM checkpoints older WHERE older.thread_id = %s AND EXISTS (
                    SELECT 1 FROM checkpoints newer WHERE newer.thread_id = older.thread_id
                    AND newer.checkpoint_ns = older.checkpoint_ns AND newer.checkpoint_id > older.checkpoint_id
                )""",
                (thread_id,),
            )
            await conn.execute("UPDATE checkpoints SET parent_checkpoint_id = NULL WHERE thread_id = %s", (thread_id,))
            await conn.execute(
                """DELETE FROM checkpoint_writes writes WHERE writes.thread_id = %s AND NOT EXISTS (
                    SELECT 1 FROM checkpoints kept WHERE kept.thread_id = writes.thread_id
                    AND kept.checkpoint_ns = writes.checkpoint_ns AND kept.checkpoint_id = writes.checkpoint_id
                )""",
                (thread_id,),
            )
            await conn.execute(
                """DELETE FROM checkpoint_blobs blob WHERE blob.thread_id = %s AND NOT EXISTS (
                    SELECT 1 FROM checkpoints kept WHERE kept.thread_id = blob.thread_id
                    AND kept.checkpoint_ns = blob.checkpoint_ns
                    AND kept.checkpoint->'channel_versions'->>blob.channel = blob.version
                )""",
                (thread_id,),
            )
