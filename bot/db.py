import asyncio
import logging
import time
import uuid

import asyncpg


class Database:
    def __init__(self, dsn: str):
        self.dsn = dsn
        self.pool: asyncpg.Pool | None = None

    async def init(self):
        last = None
        for attempt in range(1, 13):
            try:
                self.pool = await asyncpg.create_pool(self.dsn, min_size=1, max_size=5)
                break
            except (OSError, asyncpg.PostgresError) as e:
                last = e
                logging.getLogger(__name__).warning("DB connect attempt %s/12 failed: %s", attempt, e)
                await asyncio.sleep(5)
        else:
            raise last
        async with self.pool.acquire() as c:
            await c.execute(
                """
                CREATE TABLE IF NOT EXISTS settings(
                    key TEXT PRIMARY KEY, value TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS admins(
                    user_id BIGINT PRIMARY KEY, added_by BIGINT, added_at BIGINT);
                CREATE TABLE IF NOT EXISTS offers(
                    id TEXT PRIMARY KEY,
                    owner_id BIGINT NOT NULL,
                    chat_id BIGINT,
                    message_id BIGINT,
                    gift_link TEXT NOT NULL,
                    amount INTEGER NOT NULL,
                    status TEXT NOT NULL DEFAULT 'pending',
                    created_at BIGINT NOT NULL,
                    updated_at BIGINT NOT NULL);
                """
            )

    async def close(self):
        if self.pool:
            await self.pool.close()

    # settings
    async def get_setting(self, key: str):
        return await self.pool.fetchval("SELECT value FROM settings WHERE key=$1", key)

    async def set_setting(self, key: str, value: str):
        await self.pool.execute(
            "INSERT INTO settings(key,value) VALUES($1,$2) "
            "ON CONFLICT(key) DO UPDATE SET value=EXCLUDED.value",
            key, value,
        )

    async def reset_settings(self, keys=None):
        if keys:
            await self.pool.execute("DELETE FROM settings WHERE key = ANY($1::text[])", list(keys))
        else:
            await self.pool.execute("DELETE FROM settings")

    # admins
    async def is_db_admin(self, uid: int) -> bool:
        return await self.pool.fetchval("SELECT 1 FROM admins WHERE user_id=$1", uid) is not None

    async def add_admin(self, uid: int, by: int):
        await self.pool.execute(
            "INSERT INTO admins(user_id,added_by,added_at) VALUES($1,$2,$3) ON CONFLICT DO NOTHING",
            uid, by, int(time.time()),
        )

    async def remove_admin(self, uid: int):
        await self.pool.execute("DELETE FROM admins WHERE user_id=$1", uid)

    async def list_admins(self) -> list[int]:
        rows = await self.pool.fetch("SELECT user_id FROM admins ORDER BY added_at")
        return [r["user_id"] for r in rows]

    # offers
    async def create_offer(self, owner_id: int, chat_id: int, gift_link: str, amount: int) -> str:
        oid = uuid.uuid4().hex[:12]
        now = int(time.time())
        await self.pool.execute(
            "INSERT INTO offers(id,owner_id,chat_id,gift_link,amount,status,created_at,updated_at) "
            "VALUES($1,$2,$3,$4,$5,'pending',$6,$6)",
            oid, owner_id, chat_id, gift_link, amount, now,
        )
        return oid

    async def set_offer_message(self, oid: str, message_id: int):
        await self.pool.execute("UPDATE offers SET message_id=$1 WHERE id=$2", message_id, oid)

    async def get_offer(self, oid: str):
        return await self.pool.fetchrow("SELECT * FROM offers WHERE id=$1", oid)

    async def transition(self, oid: str, src: str, dst: str) -> bool:
        """Атомарный переход статуса. False, если предложение уже не в статусе src."""
        r = await self.pool.fetchval(
            "UPDATE offers SET status=$1, updated_at=$2 WHERE id=$3 AND status=$4 RETURNING id",
            dst, int(time.time()), oid, src,
        )
        return r is not None
