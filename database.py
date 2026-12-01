import sqlite3
import os
import time
import logging
from typing import Optional, Dict, Any, List

logger = logging.getLogger("database")
DB_FILE = "rocket_pocket.db"

def get_connection():
    conn = sqlite3.connect(DB_FILE, timeout=10.0)
    conn.row_factory = sqlite3.Row
    # High-concurrency WAL mode & fast synchronous writes
    conn.execute("PRAGMA journal_mode = WAL;")
    conn.execute("PRAGMA synchronous = NORMAL;")
    conn.execute("PRAGMA busy_timeout = 5000;")
    return conn

def init_db():
    conn = get_connection()
    cursor = conn.cursor()
    
    # Users table
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS users (
        telegram_id INTEGER PRIMARY KEY,
        first_name TEXT,
        username TEXT,
        balance INTEGER DEFAULT 0,
        energy INTEGER DEFAULT 100,
        max_energy INTEGER DEFAULT 100,
        multitap_level INTEGER DEFAULT 1,
        energy_level INTEGER DEFAULT 1,
        passive_level INTEGER DEFAULT 0,
        referrer_id INTEGER,
        referrals_count INTEGER DEFAULT 0,
        is_vip INTEGER DEFAULT 0,
        has_gold_skin INTEGER DEFAULT 0,
        last_sync INTEGER DEFAULT 0,
        created_at INTEGER DEFAULT 0
    )
    """)

    # Transactions / Telegram Stars table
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

    # Performance indices
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_users_balance ON users(balance DESC);")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_users_referrer ON users(referrer_id);")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_tx_user ON transactions(telegram_id);")

    conn.commit()
    conn.close()

# In-game Stars items catalog
STARS_CATALOG = {
    "starter_pack": {
        "id": "starter_pack",
        "title": "🌟 Стартовый набор Первопроходца",
        "description": "5,000 ⚡ энергии, Золотая обшивка ракеты и удвоение силы тапа!",
        "stars": 50,
        "bonus_energy": 5000,
        "multitap_multiplier": 2,
        "gold_skin": True
    },
    "plasma_overcharge": {
        "id": "plasma_overcharge",
        "title": "⚡ Плазменный Супер-Заряд",
        "description": "Мгновенное пополнение бака на 100% + 2,500 ⚡ на баланс",
        "stars": 25,
        "bonus_energy": 2500,
        "refill_energy": True
    },
    "autopilot_pro": {
        "id": "autopilot_pro",
        "title": "🤖 Космический Автопилот PRO",
        "description": "+1,200 ⚡/час навсегда (увеличение пассивного дохода на +10 уровней)",
        "stars": 100,
        "passive_bonus_levels": 10
    }
}

def get_or_create_user(telegram_id: int, first_name: str, username: str, referrer_id: Optional[int] = None) -> Dict[str, Any]:
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM users WHERE telegram_id = ?", (telegram_id,))
    row = cursor.fetchone()
    now = int(time.time())

    if not row:
        cursor.execute("""
        INSERT INTO users (
            telegram_id, first_name, username, balance, energy, max_energy,
            multitap_level, energy_level, passive_level, referrer_id, referrals_count,
            is_vip, has_gold_skin, last_sync, created_at
        ) VALUES (?, ?, ?, 100, 500, 500, 1, 1, 0, ?, 0, 0, 0, ?, ?)
        """, (telegram_id, first_name, username, referrer_id, now, now))
        conn.commit()

        # Reward referrer if exists
        if referrer_id and referrer_id != telegram_id:
            cursor.execute("""
            UPDATE users 
            SET balance = balance + 250, referrals_count = referrals_count + 1 
            WHERE telegram_id = ?
            """, (referrer_id,))
            conn.commit()

        cursor.execute("SELECT * FROM users WHERE telegram_id = ?", (telegram_id,))
        row = cursor.fetchone()

    # Calculate passive earnings if any
    passive_level = row["passive_level"]
    last_sync = row["last_sync"] or now
    seconds_passed = min(now - last_sync, 3 * 3600) # max 3 hours offline
    passive_rate_per_sec = passive_level * (120.0 / 3600.0)
    passive_earned = int(seconds_passed * passive_rate_per_sec)

    if passive_earned > 0:
        new_balance = row["balance"] + passive_earned
        cursor.execute("UPDATE users SET balance = ?, last_sync = ? WHERE telegram_id = ?", (new_balance, now, telegram_id))
        conn.commit()
        cursor.execute("SELECT * FROM users WHERE telegram_id = ?", (telegram_id,))
        row = cursor.fetchone()

    result = dict(row)
    result["passive_earned_last_session"] = passive_earned
    conn.close()
    return result

def save_game_progress(telegram_id: int, score_delta: int, energy: int, multitap_lvl: int, energy_lvl: int, passive_lvl: int) -> bool:
    conn = get_connection()
    cursor = conn.cursor()
    now = int(time.time())
    cursor.execute("""
    UPDATE users 
    SET balance = balance + ?, 
        energy = ?,
        multitap_level = ?,
        energy_level = ?,
        passive_level = ?,
        max_energy = 500 + (? - 1) * 100,
        last_sync = ?
    WHERE telegram_id = ?
    """, (score_delta, energy, multitap_lvl, energy_lvl, passive_lvl, energy_lvl, now, telegram_id))
    conn.commit()
    conn.close()
    return True

def get_leaderboard(limit: int = 50) -> List[Dict[str, Any]]:
    """Returns top pilots ordered by balance."""
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("""
    SELECT telegram_id, first_name, username, balance, multitap_level, passive_level, has_gold_skin
    FROM users 
    ORDER BY balance DESC 
    LIMIT ?
    """, (limit,))
    rows = cursor.fetchall()
    conn.close()
    
    leaderboard = []
    for rank, row in enumerate(rows, 1):
        item = dict(row)
        item["rank"] = rank
        # Anonymize username slightly for privacy if desired
        item["display_name"] = item["first_name"] or ("@" + item["username"] if item["username"] else f"Пилот #{rank}")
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

def process_stars_purchase(telegram_id: int, charge_id: str, item_id: str, stars_amount: int) -> Dict[str, Any]:
    """
    Applies in-game perks atomically when a verified Telegram Stars payment arrives.
    """
    item = STARS_CATALOG.get(item_id)
    if not item:
        logger.error(f"Unknown item {item_id} purchased by {telegram_id}")
        return {"status": "error", "message": "Unknown product"}

    conn = get_connection()
    cursor = conn.cursor()
    now = int(time.time())

    try:
        # Record transaction
        cursor.execute("""
        INSERT INTO transactions (telegram_id, charge_id, item_id, stars_amount, status, created_at)
        VALUES (?, ?, ?, ?, 'COMPLETED', ?)
        """, (telegram_id, charge_id, item_id, stars_amount, now))

        # Apply perks
        if item_id == "starter_pack":
            cursor.execute("""
            UPDATE users 
            SET balance = balance + 5000, 
                multitap_level = multitap_level * 2,
                has_gold_skin = 1,
                is_vip = 1
            WHERE telegram_id = ?
            """, (telegram_id,))

        elif item_id == "plasma_overcharge":
            cursor.execute("""
            UPDATE users 
            SET balance = balance + 2500,
                energy = max_energy
            WHERE telegram_id = ?
            """, (telegram_id,))

        elif item_id == "autopilot_pro":
            cursor.execute("""
            UPDATE users 
            SET passive_level = passive_level + 10,
                is_vip = 1
            WHERE telegram_id = ?
            """, (telegram_id,))

        conn.commit()
        logger.info(f"Successfully credited {item_id} ({stars_amount} Stars) to user {telegram_id}")
        return {"status": "ok", "item": item["title"]}
    except sqlite3.IntegrityError:
        logger.warning(f"Duplicate transaction ignored: {charge_id}")
        return {"status": "duplicate"}
    finally:
        conn.close()

init_db()
