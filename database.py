import aiosqlite
import os
from datetime import datetime, timezone, timedelta
from typing import Optional, Dict, Any, List
import config


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _parse_iso(iso_str: Optional[str]) -> Optional[datetime]:
    if not iso_str:
        return None
    try:
        # replace Z if present
        cleaned = iso_str.replace("Z", "+00:00")
        dt = datetime.fromisoformat(cleaned)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt
    except Exception:
        return None


async def init_db():
    async with aiosqlite.connect(config.DATABASE_PATH) as db:
        await db.execute("""
            CREATE TABLE IF NOT EXISTS users (
                user_id INTEGER PRIMARY KEY,
                username TEXT,
                full_name TEXT,
                subscription_until TEXT DEFAULT NULL,
                bot_token TEXT DEFAULT NULL,
                bot_username TEXT DEFAULT NULL,
                bot_id INTEGER DEFAULT NULL,
                recipient_username TEXT DEFAULT NULL,
                is_bot_active INTEGER DEFAULT 1,
                created_at TEXT,
                updated_at TEXT
            )
        """)

        await db.execute("""
            CREATE TABLE IF NOT EXISTS offers (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                bot_id INTEGER,
                bot_token TEXT,
                owner_id INTEGER,
                recipient_username TEXT,
                business_connection_id TEXT,
                chat_id INTEGER,
                message_id INTEGER,
                inline_message_id TEXT,
                gift_title TEXT,
                link TEXT,
                slug TEXT,
                price TEXT,
                currency TEXT,
                lang TEXT,
                status TEXT DEFAULT 'pending',
                created_at TEXT
            )
        """)

        await db.execute("""
            CREATE TABLE IF NOT EXISTS business_connections (
                connection_id TEXT PRIMARY KEY,
                bot_id INTEGER,
                user_id INTEGER,
                user_chat_id INTEGER,
                can_reply INTEGER,
                is_enabled INTEGER,
                updated_at TEXT
            )
        """)

        await db.execute("""
            CREATE TABLE IF NOT EXISTS payments (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                amount_ton REAL NOT NULL,
                days INTEGER NOT NULL,
                tx_hash TEXT UNIQUE NOT NULL,
                memo TEXT,
                created_at TEXT
            )
        """)

        await db.execute("""
            CREATE TABLE IF NOT EXISTS settings (
                key TEXT PRIMARY KEY,
                value TEXT
            )
        """)

        await db.commit()


# ---------------- User Operations ----------------
async def get_or_create_user(
    user_id: int, username: Optional[str] = None, full_name: Optional[str] = None
) -> dict:
    now_str = _now()
    clean_username = (username or "").lstrip("@")
    async with aiosqlite.connect(config.DATABASE_PATH) as db:
        db.row_factory = aiosqlite.Row
        async with db.execute(
            "SELECT * FROM users WHERE user_id = ?", (user_id,)
        ) as cursor:
            row = await cursor.fetchone()
            if row:
                # Update username or full_name if changed
                if username and (row["username"] != clean_username or row["full_name"] != full_name):
                    await db.execute(
                        "UPDATE users SET username = ?, full_name = ?, updated_at = ? WHERE user_id = ?",
                        (clean_username, full_name, now_str, user_id),
                    )
                    await db.commit()
                return dict(row)

        default_recipient = clean_username or str(user_id)
        await db.execute(
            """
            INSERT INTO users (user_id, username, full_name, recipient_username, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (user_id, clean_username, full_name, default_recipient, now_str, now_str),
        )
        await db.commit()

        async with db.execute("SELECT * FROM users WHERE user_id = ?", (user_id,)) as cursor:
            row = await cursor.fetchone()
            return dict(row)


async def get_user(user_id: int) -> Optional[dict]:
    async with aiosqlite.connect(config.DATABASE_PATH) as db:
        db.row_factory = aiosqlite.Row
        async with db.execute("SELECT * FROM users WHERE user_id = ?", (user_id,)) as cursor:
            row = await cursor.fetchone()
            return dict(row) if row else None


async def get_user_by_bot_id(bot_id: int) -> Optional[dict]:
    async with aiosqlite.connect(config.DATABASE_PATH) as db:
        db.row_factory = aiosqlite.Row
        async with db.execute("SELECT * FROM users WHERE bot_id = ?", (bot_id,)) as cursor:
            row = await cursor.fetchone()
            return dict(row) if row else None


async def update_user_bot(
    user_id: int, bot_token: Optional[str], bot_username: Optional[str], bot_id: Optional[int]
):
    now_str = _now()
    async with aiosqlite.connect(config.DATABASE_PATH) as db:
        await db.execute(
            """
            UPDATE users
            SET bot_token = ?, bot_username = ?, bot_id = ?, is_bot_active = 1, updated_at = ?
            WHERE user_id = ?
            """,
            (bot_token, bot_username, bot_id, now_str, user_id),
        )
        await db.commit()


async def set_bot_active(user_id: int, is_active: bool):
    now_str = _now()
    async with aiosqlite.connect(config.DATABASE_PATH) as db:
        await db.execute(
            "UPDATE users SET is_bot_active = ?, updated_at = ? WHERE user_id = ?",
            (1 if is_active else 0, now_str, user_id),
        )
        await db.commit()


async def update_recipient(user_id: int, recipient_username: str):
    now_str = _now()
    clean_rec = recipient_username.lstrip("@").strip()
    async with aiosqlite.connect(config.DATABASE_PATH) as db:
        await db.execute(
            "UPDATE users SET recipient_username = ?, updated_at = ? WHERE user_id = ?",
            (clean_rec, now_str, user_id),
        )
        await db.commit()


# ---------------- Subscription & Payments ----------------
async def is_subscription_active(user_id: int) -> bool:
    user = await get_user(user_id)
    if not user or not user.get("subscription_until"):
        return False
    dt = _parse_iso(user["subscription_until"])
    if not dt:
        return False
    return dt > datetime.now(timezone.utc)


async def extend_subscription(user_id: int, days: int) -> str:
    user = await get_user(user_id)
    if not user:
        await upsert_user(user_id=user_id)
        user = await get_user(user_id)

    now_dt = datetime.now(timezone.utc)
    base_dt = now_dt

    if user and user.get("subscription_until"):
        cur_dt = _parse_iso(user["subscription_until"])
        if cur_dt and cur_dt > now_dt:
            base_dt = cur_dt

    new_until = base_dt + timedelta(days=days)
    new_iso = new_until.isoformat()

    async with aiosqlite.connect(config.DATABASE_PATH) as db:
        await db.execute(
            "UPDATE users SET subscription_until = ?, updated_at = ? WHERE user_id = ?",
            (new_iso, _now(), user_id),
        )
        await db.commit()

    return new_iso


async def revoke_subscription(user_id: int):
    now_str = _now()
    async with aiosqlite.connect(config.DATABASE_PATH) as db:
        await db.execute(
            "UPDATE users SET subscription_until = NULL, is_bot_active = 0, updated_at = ? WHERE user_id = ?",
            (now_str, user_id),
        )
        await db.commit()


async def record_payment(
    user_id: int, amount_ton: float, days: int, tx_hash: str, memo: str
) -> bool:
    now_str = _now()
    async with aiosqlite.connect(config.DATABASE_PATH) as db:
        try:
            await db.execute(
                """
                INSERT INTO payments (user_id, amount_ton, days, tx_hash, memo, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (user_id, amount_ton, days, tx_hash, memo, now_str),
            )
            await db.commit()
            return True
        except aiosqlite.IntegrityError:
            return False


async def is_payment_processed(tx_hash: str) -> bool:
    async with aiosqlite.connect(config.DATABASE_PATH) as db:
        async with db.execute(
            "SELECT id FROM payments WHERE tx_hash = ?", (tx_hash,)
        ) as cursor:
            row = await cursor.fetchone()
            return row is not None


async def get_all_active_bot_users() -> List[dict]:
    """
    Returns users who have a non-empty bot token, is_bot_active = 1,
    and whose subscription is still active.
    """
    now_str = _now()
    async with aiosqlite.connect(config.DATABASE_PATH) as db:
        db.row_factory = aiosqlite.Row
        async with db.execute(
            """
            SELECT * FROM users
            WHERE bot_token IS NOT NULL
              AND bot_token != ''
              AND is_bot_active = 1
              AND subscription_until IS NOT NULL
              AND subscription_until > ?
            """,
            (now_str,),
        ) as cursor:
            rows = await cursor.fetchall()
            return [dict(r) for r in rows]


async def get_expired_active_bots() -> List[dict]:
    """
    Returns users whose bot is marked active, but subscription has passed.
    """
    now_str = _now()
    async with aiosqlite.connect(config.DATABASE_PATH) as db:
        db.row_factory = aiosqlite.Row
        async with db.execute(
            """
            SELECT * FROM users
            WHERE is_bot_active = 1
              AND (subscription_until IS NULL OR subscription_until <= ?)
            """,
            (now_str,),
        ) as cursor:
            rows = await cursor.fetchall()
            return [dict(r) for r in rows]


# ---------------- Offer Operations ----------------
async def create_offer(
    bot_id: Optional[int],
    bot_token: Optional[str],
    owner_id: int,
    recipient_username: str,
    business_connection_id: Optional[str],
    chat_id: Optional[int],
    message_id: Optional[int],
    gift_title: str,
    link: str,
    slug: str,
    price: str,
    currency: str,
    lang: str,
) -> int:
    now_str = _now()
    async with aiosqlite.connect(config.DATABASE_PATH) as db:
        cursor = await db.execute(
            """
            INSERT INTO offers (
                bot_id, bot_token, owner_id, recipient_username,
                business_connection_id, chat_id, message_id,
                gift_title, link, slug, price, currency, lang,
                status, created_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending', ?)
            """,
            (
                bot_id,
                bot_token,
                owner_id,
                recipient_username,
                business_connection_id,
                chat_id,
                message_id,
                gift_title,
                link,
                slug,
                price,
                currency,
                lang,
                now_str,
            ),
        )
        await db.commit()
        return cursor.lastrowid


async def get_offer(offer_id: int) -> Optional[dict]:
    async with aiosqlite.connect(config.DATABASE_PATH) as db:
        db.row_factory = aiosqlite.Row
        async with db.execute("SELECT * FROM offers WHERE id = ?", (offer_id,)) as cursor:
            row = await cursor.fetchone()
            return dict(row) if row else None


async def update_offer_message_id(offer_id: int, message_id: int):
    async with aiosqlite.connect(config.DATABASE_PATH) as db:
        await db.execute(
            "UPDATE offers SET message_id = ? WHERE id = ?", (message_id, offer_id)
        )
        await db.commit()


async def update_offer_inline_message_id(offer_id: int, inline_message_id: str):
    async with aiosqlite.connect(config.DATABASE_PATH) as db:
        await db.execute(
            "UPDATE offers SET inline_message_id = ? WHERE id = ?",
            (inline_message_id, offer_id),
        )
        await db.commit()


async def update_offer_status(offer_id: int, status: str):
    async with aiosqlite.connect(config.DATABASE_PATH) as db:
        await db.execute(
            "UPDATE offers SET status = ? WHERE id = ?", (status, offer_id)
        )
        await db.commit()


# ---------------- Business Connections ----------------
async def save_business_connection(
    connection_id: str,
    bot_id: Optional[int],
    user_id: int,
    user_chat_id: int,
    can_reply: bool,
    is_enabled: bool,
):
    now_str = _now()
    async with aiosqlite.connect(config.DATABASE_PATH) as db:
        await db.execute(
            """
            INSERT INTO business_connections (
                connection_id, bot_id, user_id, user_chat_id, can_reply, is_enabled, updated_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(connection_id) DO UPDATE SET
                bot_id = excluded.bot_id,
                user_id = excluded.user_id,
                user_chat_id = excluded.user_chat_id,
                can_reply = excluded.can_reply,
                is_enabled = excluded.is_enabled,
                updated_at = excluded.updated_at
            """,
            (
                connection_id,
                bot_id,
                user_id,
                user_chat_id,
                1 if can_reply else 0,
                1 if is_enabled else 0,
                now_str,
            ),
        )
        await db.commit()


# ---------------- Settings & Admin Stats ----------------
async def get_setting(key: str, default: Optional[str] = None) -> Optional[str]:
    async with aiosqlite.connect(config.DATABASE_PATH) as db:
        async with db.execute("SELECT value FROM settings WHERE key = ?", (key,)) as cursor:
            row = await cursor.fetchone()
            return row[0] if row else default


async def set_setting(key: str, value: str):
    async with aiosqlite.connect(config.DATABASE_PATH) as db:
        await db.execute(
            """
            INSERT INTO settings (key, value) VALUES (?, ?)
            ON CONFLICT(key) DO UPDATE SET value = excluded.value
            """,
            (key, value),
        )
        await db.commit()


async def get_admin_stats() -> dict:
    now_str = _now()
    async with aiosqlite.connect(config.DATABASE_PATH) as db:
        # Total users
        async with db.execute("SELECT COUNT(*) FROM users") as c:
            total_users = (await c.fetchone())[0]

        # Active subscriptions
        async with db.execute(
            "SELECT COUNT(*) FROM users WHERE subscription_until > ?", (now_str,)
        ) as c:
            active_subs = (await c.fetchone())[0]

        # Active bots
        async with db.execute(
            "SELECT COUNT(*) FROM users WHERE is_bot_active = 1 AND bot_token IS NOT NULL AND subscription_until > ?",
            (now_str,),
        ) as c:
            active_bots = (await c.fetchone())[0]

        # Total offers
        async with db.execute("SELECT COUNT(*) FROM offers") as c:
            total_offers = (await c.fetchone())[0]

        # Accepted offers
        async with db.execute("SELECT COUNT(*) FROM offers WHERE status = 'accepted'") as c:
            accepted_offers = (await c.fetchone())[0]

        # Total TON paid
        async with db.execute("SELECT COALESCE(SUM(amount_ton), 0.0) FROM payments") as c:
            total_ton = (await c.fetchone())[0]

    return {
        "total_users": total_users,
        "active_subs": active_subs,
        "active_bots": active_bots,
        "total_offers": total_offers,
        "accepted_offers": accepted_offers,
        "total_ton": round(float(total_ton), 2),
    }


async def get_all_users() -> List[dict]:
    async with aiosqlite.connect(config.DATABASE_PATH) as db:
        db.row_factory = aiosqlite.Row
        async with db.execute(
            "SELECT * FROM users ORDER BY COALESCE(created_at, '') DESC, user_id DESC"
        ) as cursor:
            rows = await cursor.fetchall()
            return [dict(r) for r in rows]
