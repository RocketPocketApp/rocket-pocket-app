import json
import logging
import os
import sqlite3
import time
from typing import Optional, Dict, Any, List

logger = logging.getLogger("database")
DB_FILE = os.getenv("DB_PATH", "rocket_pocket.db")

DEFAULT_CLAIMED_TASKS = {"task1": True, "task2": False, "task3": False, "task4": False}

# In-game Telegram Stars catalog (single source of truth for Bot + Backend API)
STARS_CATALOG = {
    "plasma_overcharge": {
        "id": "plasma_overcharge",
        "title": "⚡ Плазменный Супер-Заряд",
        "short_title": "⚡ Супер-Заряд",
        "description": "Мгновенное пополнение бака на 100% + 2,500 ⚡ на баланс",
        "stars": 50,
        "bonus_energy": 2500,
        "refill_energy": True,
    },
    "starter_pack": {
        "id": "starter_pack",
        "title": "🌟 Стартовый набор Первопроходца",
        "short_title": "🌟 Набор Первопроходца",
        "description": "5,000 ⚡ энергии, Золотая обшивка ракеты и удвоение силы тапа!",
        "stars": 250,
        "bonus_energy": 5000,
        "multitap_multiplier": 2,
        "gold_skin": True,
    },
    "autopilot_pro": {
        "id": "autopilot_pro",
        "title": "🤖 Космический Автопилот PRO",
        "short_title": "🤖 Автопилот PRO",
        "description": "+1,200 ⚡/час навсегда (+10 уровней пассивного дохода)",
        "stars": 1000,
        "passive_bonus_levels": 10,
    },
}


def get_connection():
    db_dir = os.path.dirname(DB_FILE)
    if db_dir:
        os.makedirs(db_dir, exist_ok=True)
    conn = sqlite3.connect(DB_FILE, timeout=10.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode = WAL;")
    conn.execute("PRAGMA synchronous = NORMAL;")
    conn.execute("PRAGMA busy_timeout = 5000;")
    return conn


def init_db():
    conn = get_connection()
    cursor = conn.cursor()

    cursor.execute("""
    CREATE TABLE IF NOT EXISTS users (
        telegram_id INTEGER PRIMARY KEY,
        first_name TEXT,
        username TEXT,
        balance INTEGER DEFAULT 100,
        energy INTEGER DEFAULT 500,
        max_energy INTEGER DEFAULT 500,
        multitap_level INTEGER DEFAULT 1,
        energy_level INTEGER DEFAULT 1,
        passive_level INTEGER DEFAULT 0,
        taps_count INTEGER DEFAULT 0,
        claimed_tasks TEXT DEFAULT '{"task1":true,"task2":false,"task3":false,"task4":false}',
        referrer_id INTEGER,
        referrals_count INTEGER DEFAULT 0,
        ref_earned_total INTEGER DEFAULT 0,
        is_vip INTEGER DEFAULT 0,
        has_gold_skin INTEGER DEFAULT 0,
        last_sync INTEGER DEFAULT 0,
        last_ad_boost INTEGER DEFAULT 0,
        created_at INTEGER DEFAULT 0
    )
    """)

    # Safe column migrations for pre-existing DBs
    existing_cols = {
        row["name"] for row in cursor.execute("PRAGMA table_info(users)").fetchall()
    }
    migrations = {
        "taps_count": "INTEGER DEFAULT 0",
        "claimed_tasks": "TEXT DEFAULT '{\"task1\":true,\"task2\":false,\"task3\":false,\"task4\":false}'",
        "ref_earned_total": "INTEGER DEFAULT 0",
        "is_vip": "INTEGER DEFAULT 0",
        "has_gold_skin": "INTEGER DEFAULT 0",
        "last_ad_boost": "INTEGER DEFAULT 0",
    }
    for col, col_def in migrations.items():
        if col not in existing_cols:
            cursor.execute(f"ALTER TABLE users ADD COLUMN {col} {col_def};")

    cursor.execute("""
    CREATE TABLE IF NOT EXISTS transactions (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        telegram_id INTEGER NOT NULL,
        charge_id TEXT UNIQUE NOT NULL,
        item_id TEXT NOT NULL,
        stars_amount INTEGER NOT NULL,
        status TEXT NOT NULL DEFAULT 'COMPLETED',
        created_at INTEGER NOT NULL
    )
    """)

    cursor.execute("CREATE INDEX IF NOT EXISTS idx_users_balance ON users(balance DESC);")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_users_referrer ON users(referrer_id);")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_tx_user ON transactions(telegram_id);")

    conn.commit()
    conn.close()


def _serialize_user(row: sqlite3.Row, passive_earned: int = 0) -> Dict[str, Any]:
    data = dict(row)
    try:
        parsed_tasks = json.loads(data.get("claimed_tasks") or "{}")
    except Exception:
        parsed_tasks = {}
    tasks = dict(DEFAULT_CLAIMED_TASKS)
    tasks.update({k: bool(v) for k, v in parsed_tasks.items() if k in DEFAULT_CLAIMED_TASKS})
    data["claimed_tasks"] = tasks
    data["passive_earned_last_session"] = passive_earned
    return data


def _apply_offline_updates(cursor: sqlite3.Cursor, row: sqlite3.Row, now: int):
    """Calculates passive income & energy regeneration since last_sync."""
    last_sync = row["last_sync"] or now
    elapsed = max(0, now - last_sync)

    passive_level = row["passive_level"] or 0
    passive_seconds = min(elapsed, 3 * 3600)
    passive_rate_per_sec = passive_level * (120.0 / 3600.0)
    passive_earned = int(passive_seconds * passive_rate_per_sec)

    max_energy = max(100, row["max_energy"] or 500)
    current_energy = min(max_energy, max(0, row["energy"] or 0))
    regen_energy = min(max_energy, current_energy + int(elapsed * 1.7))

    new_balance = (row["balance"] or 0) + passive_earned

    if elapsed > 0 or passive_earned > 0:
        cursor.execute(
            """
            UPDATE users
            SET balance = ?, energy = ?, last_sync = ?
            WHERE telegram_id = ?
            """,
            (new_balance, regen_energy, now, row["telegram_id"]),
        )
    return passive_earned


def get_or_create_user(
    telegram_id: int,
    first_name: str = "Пилот",
    username: str = "",
    referrer_id: Optional[int] = None,
) -> Dict[str, Any]:
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM users WHERE telegram_id = ?", (telegram_id,))
    row = cursor.fetchone()
    now = int(time.time())

    if not row:
        cursor.execute(
            """
            INSERT INTO users (
                telegram_id, first_name, username, balance, energy, max_energy,
                multitap_level, energy_level, passive_level, taps_count, claimed_tasks,
                referrer_id, referrals_count, ref_earned_total, is_vip, has_gold_skin,
                last_sync, last_ad_boost, created_at
            ) VALUES (?, ?, ?, 100, 500, 500, 1, 1, 0, 0, ?, ?, 0, 0, 0, 0, ?, 0, ?)
            """,
            (
                telegram_id,
                first_name,
                username,
                json.dumps(DEFAULT_CLAIMED_TASKS),
                referrer_id,
                now,
                now,
            ),
        )
        if referrer_id and referrer_id != telegram_id:
            cursor.execute(
                """
                UPDATE users
                SET balance = balance + 250,
                    referrals_count = referrals_count + 1,
                    ref_earned_total = ref_earned_total + 250
                WHERE telegram_id = ?
                """,
                (referrer_id,),
            )
        conn.commit()
        cursor.execute("SELECT * FROM users WHERE telegram_id = ?", (telegram_id,))
        row = cursor.fetchone()
    else:
        if first_name or username:
            cursor.execute(
                "UPDATE users SET first_name = ?, username = ? WHERE telegram_id = ?",
                (first_name or row["first_name"], username if username is not None else row["username"], telegram_id),
            )
        passive_earned = _apply_offline_updates(cursor, row, now)
        conn.commit()
        cursor.execute("SELECT * FROM users WHERE telegram_id = ?", (telegram_id,))
        row = cursor.fetchone()
        serialized = _serialize_user(row, passive_earned)
        conn.close()
        return serialized

    serialized = _serialize_user(row, 0)
    conn.close()
    return serialized


def sync_taps(telegram_id: int, taps_delta: int, first_name: str = "Пилот", username: str = "") -> Dict[str, Any]:
    """
    Authoritative tap synchronization: regenerates energy since last_sync,
    clamps tap burst against realistic human rate (~15 taps/sec + small buffer),
    and updates balance & taps_count atomically.
    """
    user = get_or_create_user(telegram_id, first_name, username)
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM users WHERE telegram_id = ?", (telegram_id,))
    row = cursor.fetchone()

    now = int(time.time())
    last_sync = row["last_sync"] or now
    elapsed = max(1, now - last_sync)

    # Anti-cheat cap: max 15 taps/sec + 40 buffer for offline/queued click batches (up to 600 per sync)
    requested_taps = max(0, int(taps_delta))
    rate_cap = min(600, elapsed * 15 + 40)
    safe_taps = min(requested_taps, rate_cap)

    multitap = max(1, row["multitap_level"] or 1)
    available_energy = max(0, row["energy"] or 0)
    max_possible_taps = available_energy // multitap
    accepted_taps = min(safe_taps, max_possible_taps)

    energy_spent = accepted_taps * multitap
    score_earned = accepted_taps * multitap

    new_balance = (row["balance"] or 0) + score_earned
    new_energy = max(0, available_energy - energy_spent)
    new_taps = (row["taps_count"] or 0) + accepted_taps

    cursor.execute(
        """
        UPDATE users
        SET balance = ?, energy = ?, taps_count = ?, last_sync = ?
        WHERE telegram_id = ?
        """,
        (new_balance, new_energy, new_taps, now, telegram_id),
    )
    conn.commit()
    cursor.execute("SELECT * FROM users WHERE telegram_id = ?", (telegram_id,))
    updated_row = cursor.fetchone()
    result = _serialize_user(updated_row, user.get("passive_earned_last_session", 0))
    conn.close()
    return result


def get_upgrade_cost(upgrade_type: str, current_level: int) -> int:
    if upgrade_type == "multitap":
        return int(100 * (1.6 ** max(0, current_level - 1)))
    if upgrade_type == "energy":
        return int(150 * (1.7 ** max(0, current_level - 1)))
    if upgrade_type == "passive":
        return int(250 * (2.0 ** max(0, current_level)))
    raise ValueError("Invalid upgrade type")


def buy_upgrade(telegram_id: int, upgrade_type: str) -> Dict[str, Any]:
    """Server-authoritative upgrade purchase."""
    if upgrade_type not in ("multitap", "energy", "passive"):
        return {"ok": False, "error": "Invalid upgrade type"}

    get_or_create_user(telegram_id)
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM users WHERE telegram_id = ?", (telegram_id,))
    row = cursor.fetchone()

    lvl_col = {
        "multitap": "multitap_level",
        "energy": "energy_level",
        "passive": "passive_level",
    }[upgrade_type]

    current_lvl = row[lvl_col] or 0
    cost = get_upgrade_cost(upgrade_type, current_lvl)
    if (row["balance"] or 0) < cost:
        conn.close()
        return {"ok": False, "error": "Insufficient energy", "cost": cost}

    new_balance = row["balance"] - cost
    new_lvl = current_lvl + 1

    if upgrade_type == "energy":
        new_max_energy = (row["max_energy"] or 500) + 100
        cursor.execute(
            """
            UPDATE users
            SET balance = ?, energy_level = ?, max_energy = ?, energy = ?
            WHERE telegram_id = ?
            """,
            (new_balance, new_lvl, new_max_energy, new_max_energy, telegram_id),
        )
    else:
        cursor.execute(
            f"UPDATE users SET balance = ?, {lvl_col} = ? WHERE telegram_id = ?",
            (new_balance, new_lvl, telegram_id),
        )

    conn.commit()
    cursor.execute("SELECT * FROM users WHERE telegram_id = ?", (telegram_id,))
    updated_row = cursor.fetchone()
    conn.close()
    return {"ok": True, "user": _serialize_user(updated_row)}


def claim_quest(telegram_id: int, task_id: str) -> Dict[str, Any]:
    """Server-authoritative quest claim."""
    if task_id not in ("task2", "task3", "task4"):
        return {"ok": False, "error": "Unknown quest"}

    get_or_create_user(telegram_id)
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM users WHERE telegram_id = ?", (telegram_id,))
    row = cursor.fetchone()
    user = _serialize_user(row)
    claimed = user["claimed_tasks"]

    if claimed.get(task_id):
        conn.close()
        return {"ok": False, "error": "Already claimed"}

    reward = 0
    if task_id == "task2" and (row["taps_count"] or 0) >= 50:
        reward = 300
    elif task_id == "task3" and (
        (row["multitap_level"] or 1) > 1
        or (row["energy_level"] or 1) > 1
        or (row["passive_level"] or 0) > 0
    ):
        reward = 500
    elif task_id == "task4" and (row["referrals_count"] or 0) >= 1:
        reward = 1000
    else:
        conn.close()
        return {"ok": False, "error": "Quest condition not met"}

    claimed[task_id] = True
    cursor.execute(
        "UPDATE users SET balance = balance + ?, claimed_tasks = ? WHERE telegram_id = ?",
        (reward, json.dumps(claimed), telegram_id),
    )
    conn.commit()
    cursor.execute("SELECT * FROM users WHERE telegram_id = ?", (telegram_id,))
    updated_row = cursor.fetchone()
    conn.close()
    return {"ok": True, "reward": reward, "user": _serialize_user(updated_row)}


def apply_ad_boost(telegram_id: int, reward_bonus: int = 150) -> Dict[str, Any]:
    """Refills energy tank on ad completion (cooldown 30s)."""
    get_or_create_user(telegram_id)
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM users WHERE telegram_id = ?", (telegram_id,))
    row = cursor.fetchone()
    now = int(time.time())

    if now - (row["last_ad_boost"] or 0) < 30:
        conn.close()
        return {"ok": False, "error": "Boost cooldown active"}

    cursor.execute(
        """
        UPDATE users
        SET energy = max_energy,
            balance = balance + ?,
            last_ad_boost = ?,
            last_sync = ?
        WHERE telegram_id = ?
        """,
        (max(0, reward_bonus), now, now, telegram_id),
    )
    conn.commit()
    cursor.execute("SELECT * FROM users WHERE telegram_id = ?", (telegram_id,))
    updated_row = cursor.fetchone()
    conn.close()
    return {"ok": True, "user": _serialize_user(updated_row)}


def get_leaderboard(limit: int = 50) -> List[Dict[str, Any]]:
    """Returns top pilots ordered by balance."""
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute(
        """
        SELECT telegram_id, first_name, username, balance, multitap_level, passive_level, has_gold_skin
        FROM users
        ORDER BY balance DESC
        LIMIT ?
        """,
        (limit,),
    )
    rows = cursor.fetchall()
    conn.close()

    leaderboard = []
    for rank, row in enumerate(rows, 1):
        item = dict(row)
        item["rank"] = rank
        item["display_name"] = item["first_name"] or (
            "@" + item["username"] if item["username"] else f"Пилот #{rank}"
        )
        leaderboard.append(item)
    return leaderboard


def get_user_rank(telegram_id: int) -> int:
    """Returns the user's specific leaderboard rank."""
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT balance FROM users WHERE telegram_id = ?", (telegram_id,))
    row = cursor.fetchone()
    if not row:
        conn.close()
        return 999
    user_balance = row["balance"]
    cursor.execute("SELECT COUNT(*) as count FROM users WHERE balance > ?", (user_balance,))
    better_count = cursor.fetchone()["count"]
    conn.close()
    return better_count + 1


def process_stars_purchase(
    telegram_id: int, charge_id: str, item_id: str, stars_amount: int
) -> Dict[str, Any]:
    """
    Applies in-game perks atomically when a verified Telegram Stars payment arrives.
    """
    item = STARS_CATALOG.get(item_id)
    if not item:
        logger.error(f"Unknown item {item_id} purchased by {telegram_id}")
        return {"status": "error", "message": "Unknown product"}

    get_or_create_user(telegram_id)
    conn = get_connection()
    cursor = conn.cursor()
    now = int(time.time())

    try:
        cursor.execute(
            """
            INSERT INTO transactions (telegram_id, charge_id, item_id, stars_amount, status, created_at)
            VALUES (?, ?, ?, ?, 'COMPLETED', ?)
            """,
            (telegram_id, charge_id, item_id, stars_amount, now),
        )

        if item_id == "starter_pack":
            cursor.execute(
                """
                UPDATE users
                SET balance = balance + 5000,
                    multitap_level = multitap_level * 2,
                    has_gold_skin = 1,
                    is_vip = 1
                WHERE telegram_id = ?
                """,
                (telegram_id,),
            )
        elif item_id == "plasma_overcharge":
            cursor.execute(
                """
                UPDATE users
                SET balance = balance + 2500,
                    energy = max_energy
                WHERE telegram_id = ?
                """,
                (telegram_id,),
            )
        elif item_id == "autopilot_pro":
            cursor.execute(
                """
                UPDATE users
                SET passive_level = passive_level + 10,
                    is_vip = 1
                WHERE telegram_id = ?
                """,
                (telegram_id,),
            )

        conn.commit()
        logger.info(f"Successfully credited {item_id} ({stars_amount} Stars) to user {telegram_id}")
        return {"status": "ok", "item": item["title"]}
    except sqlite3.IntegrityError:
        logger.warning(f"Duplicate transaction ignored: {charge_id}")
        return {"status": "duplicate"}
    finally:
        conn.close()


init_db()
