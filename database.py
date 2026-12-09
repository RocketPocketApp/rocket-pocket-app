import json
import logging
import os
import sqlite3
import threading
import time
from datetime import datetime, timedelta, timezone
from typing import Optional, Dict, Any, List

logger = logging.getLogger("database")
DB_FILE = os.getenv("DB_PATH", "rocket_pocket.db")

_db_lock = threading.RLock()

DEFAULT_CLAIMED_TASKS = {"task1": True, "task2": False, "task3": False, "task4": False}

AD_BOOST_COOLDOWN_SEC = 300  # 5 minutes
AD_BOOST_DAILY_LIMIT = 5
EVENT_COOLDOWN_SEC = 30

PLANETS = [
    {"stage": 0, "name": "Земля", "next_name": "Орбита МКС", "goal": 1000, "reward": 300, "tap_bonus": 1},
    {"stage": 1, "name": "Орбита МКС", "next_name": "Луна", "goal": 10000, "reward": 1500, "tap_bonus": 2},
    {"stage": 2, "name": "Луна", "next_name": "Марс", "goal": 50000, "reward": 5000, "tap_bonus": 3},
    {"stage": 3, "name": "Марс", "next_name": "Титан", "goal": 250000, "reward": 20000, "tap_bonus": 5},
    {"stage": 4, "name": "Титан", "next_name": "Альфа Центавра", "goal": 1000000, "reward": 75000, "tap_bonus": 10},
    {"stage": 5, "name": "Альфа Центавра", "next_name": None, "goal": 1000000, "reward": 0, "tap_bonus": 0},
]

STREAK_REWARDS = [200, 400, 750, 1200, 2000, 3500, 5000]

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
    conn = sqlite3.connect(DB_FILE, timeout=15.0, isolation_level=None)
    conn.row_factory = sqlite3.Row
    # The database contains Telegram IDs, usernames and balances.  Keep it
    # private for the service account instead of the default 0644.
    if os.name != "nt":
        try:
            os.chmod(DB_FILE, 0o600)
        except OSError:
            logger.warning("Could not restrict permissions on %s", DB_FILE)
    conn.execute("PRAGMA journal_mode = WAL;")
    conn.execute("PRAGMA synchronous = NORMAL;")
    conn.execute("PRAGMA busy_timeout = 5000;")
    return conn


def _energy_regen_rate(energy_level: int) -> float:
    """Energy regeneration rate in units/sec (1.7 base + 0.3 per tank level)."""
    return 1.7 + max(0, (energy_level or 1) - 1) * 0.3


def init_db():
    with _db_lock:
        conn = get_connection()
        try:
            cursor = conn.cursor()
            cursor.execute("BEGIN IMMEDIATE")

            cursor.execute("""
            CREATE TABLE IF NOT EXISTS users (
                telegram_id INTEGER PRIMARY KEY,
                first_name TEXT,
                username TEXT,
                balance INTEGER DEFAULT 100,
                energy INTEGER DEFAULT 500,
                energy_exact REAL DEFAULT 500.0,
                max_energy INTEGER DEFAULT 500,
                multitap_level INTEGER DEFAULT 1,
                energy_level INTEGER DEFAULT 1,
                passive_level INTEGER DEFAULT 0,
                solar_level INTEGER DEFAULT 0,
                rover_level INTEGER DEFAULT 0,
                dock_level INTEGER DEFAULT 0,
                taps_count INTEGER DEFAULT 0,
                claimed_tasks TEXT DEFAULT '{"task1":true,"task2":false,"task3":false,"task4":false}',
                referrer_id INTEGER,
                referrals_count INTEGER DEFAULT 0,
                ref_earned_total INTEGER DEFAULT 0,
                ref_pending_score INTEGER DEFAULT 0,
                is_vip INTEGER DEFAULT 0,
                has_gold_skin INTEGER DEFAULT 0,
                last_sync INTEGER DEFAULT 0,
                last_ad_boost INTEGER DEFAULT 0,
                ad_boosts_today INTEGER DEFAULT 0,
                ad_boost_day TEXT DEFAULT '',
                planet_stage INTEGER DEFAULT 0,
                last_event_claim INTEGER DEFAULT 0,
                turbo_until INTEGER DEFAULT 0,
                streak_days INTEGER DEFAULT 0,
                last_streak_day TEXT DEFAULT '',
                daily_day TEXT DEFAULT '',
                daily_taps INTEGER DEFAULT 0,
                daily_upgrades INTEGER DEFAULT 0,
                daily_claimed TEXT DEFAULT '{}',
                created_at INTEGER DEFAULT 0
            )
            """)

            existing_cols = {
                row["name"] for row in cursor.execute("PRAGMA table_info(users)").fetchall()
            }
            migrations = {
                "taps_count": "INTEGER DEFAULT 0",
                "claimed_tasks": "TEXT DEFAULT '{\"task1\":true,\"task2\":false,\"task3\":false,\"task4\":false}'",
                "ref_earned_total": "INTEGER DEFAULT 0",
                "ref_pending_score": "INTEGER DEFAULT 0",
                "is_vip": "INTEGER DEFAULT 0",
                "has_gold_skin": "INTEGER DEFAULT 0",
                "last_ad_boost": "INTEGER DEFAULT 0",
                "energy_exact": "REAL DEFAULT 500.0",
                "ad_boosts_today": "INTEGER DEFAULT 0",
                "ad_boost_day": "TEXT DEFAULT ''",
                "solar_level": "INTEGER DEFAULT 0",
                "rover_level": "INTEGER DEFAULT 0",
                "dock_level": "INTEGER DEFAULT 0",
                "planet_stage": "INTEGER DEFAULT 0",
                "last_event_claim": "INTEGER DEFAULT 0",
                "turbo_until": "INTEGER DEFAULT 0",
                "streak_days": "INTEGER DEFAULT 0",
                "last_streak_day": "TEXT DEFAULT ''",
                "daily_day": "TEXT DEFAULT ''",
                "daily_taps": "INTEGER DEFAULT 0",
                "daily_upgrades": "INTEGER DEFAULT 0",
                "daily_claimed": "TEXT DEFAULT '{}'",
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
            conn.execute("COMMIT")
        except Exception:
            conn.execute("ROLLBACK")
            raise
        finally:
            conn.close()


def _total_passive_per_hour(row: sqlite3.Row) -> int:
    keys = row.keys()
    p = (row["passive_level"] or 0) * 120
    s = (row["solar_level"] or 0) * 300 if "solar_level" in keys else 0
    r = (row["rover_level"] or 0) * 750 if "rover_level" in keys else 0
    d = (row["dock_level"] or 0) * 1800 if "dock_level" in keys else 0
    return p + s + r + d


def _serialize_user(row: sqlite3.Row, passive_earned: int = 0) -> Dict[str, Any]:
    data = dict(row)
    try:
        parsed_tasks = json.loads(data.get("claimed_tasks") or "{}")
    except Exception:
        parsed_tasks = {}
    tasks = dict(DEFAULT_CLAIMED_TASKS)
    tasks.update({k: bool(v) for k, v in parsed_tasks.items() if k in DEFAULT_CLAIMED_TASKS})
    data["claimed_tasks"] = tasks

    try:
        parsed_daily = json.loads(data.get("daily_claimed") or "{}")
    except Exception:
        parsed_daily = {}
    data["daily_claimed"] = {
        "d_taps": bool(parsed_daily.get("d_taps")),
        "d_upg": bool(parsed_daily.get("d_upg")),
    }

    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    data["streak_claimed_today"] = (data.get("last_streak_day") == today)
    data["passive_earned_last_session"] = passive_earned
    data["passive_per_hour"] = _total_passive_per_hour(row)
    data["server_time"] = int(time.time())
    return data


def _ensure_user_in_tx(
    cursor: sqlite3.Cursor,
    telegram_id: int,
    first_name: str = "Пилот",
    username: str = "",
    referrer_id: Optional[int] = None,
    now: Optional[int] = None,
) -> tuple[sqlite3.Row, int, int]:
    """
    Ensures user exists inside an active transaction, applies offline passive income &
    exact energy regeneration, and returns (updated_row, passive_earned, prev_last_sync).
    """
    if now is None:
        now = int(time.time())

    cursor.execute("SELECT * FROM users WHERE telegram_id = ?", (telegram_id,))
    row = cursor.fetchone()

    if not row:
        safe_referrer = referrer_id if (referrer_id and referrer_id != telegram_id) else None
        cursor.execute(
            """
            INSERT INTO users (
                telegram_id, first_name, username, balance, energy, energy_exact, max_energy,
                multitap_level, energy_level, passive_level, taps_count, claimed_tasks,
                referrer_id, referrals_count, ref_earned_total, ref_pending_score,
                is_vip, has_gold_skin, last_sync, last_ad_boost, ad_boosts_today, ad_boost_day, created_at
            ) VALUES (?, ?, ?, 100, 500, 500.0, 500, 1, 1, 0, 0, ?, ?, 0, 0, 0, 0, 0, ?, 0, 0, '', ?)
            """,
            (
                telegram_id,
                first_name or "Пилот",
                username or "",
                json.dumps(DEFAULT_CLAIMED_TASKS),
                safe_referrer,
                now,
                now,
            ),
        )
        if safe_referrer:
            cursor.execute(
                """
                UPDATE users
                SET balance = balance + 250,
                    referrals_count = referrals_count + 1,
                    ref_earned_total = ref_earned_total + 250
                WHERE telegram_id = ? AND referrals_count < 200
                """,
                (safe_referrer,),
            )
        cursor.execute("SELECT * FROM users WHERE telegram_id = ?", (telegram_id,))
        return cursor.fetchone(), 0, now

    prev_last_sync = row["last_sync"] or now
    elapsed = max(0, now - prev_last_sync)
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")

    if first_name or username is not None:
        cursor.execute(
            "UPDATE users SET first_name = ?, username = ? WHERE telegram_id = ?",
            (first_name or row["first_name"], username if username is not None else row["username"], telegram_id),
        )

    if (row["daily_day"] or "") != today:
        cursor.execute(
            """
            UPDATE users
            SET daily_day = ?, daily_taps = 0, daily_upgrades = 0, daily_claimed = '{}'
            WHERE telegram_id = ?
            """,
            (today, telegram_id),
        )

    passive_per_hour = _total_passive_per_hour(row)
    passive_seconds = min(elapsed, 3 * 3600)
    passive_earned = int(passive_seconds * (passive_per_hour / 3600.0))

    max_energy = max(100, row["max_energy"] or 500)
    base_exact = row["energy_exact"] if row["energy_exact"] is not None else float(row["energy"] or 0)
    base_exact = min(float(max_energy), max(0.0, float(base_exact)))
    regen_rate = _energy_regen_rate(row["energy_level"] or 1)
    new_exact = min(float(max_energy), base_exact + elapsed * regen_rate)
    new_energy = int(new_exact)
    new_balance = (row["balance"] or 0) + passive_earned

    if elapsed > 0 or passive_earned > 0 or row["energy_exact"] is None:
        cursor.execute(
            """
            UPDATE users
            SET balance = ?, energy = ?, energy_exact = ?, last_sync = ?
            WHERE telegram_id = ?
            """,
            (new_balance, new_energy, new_exact, now, telegram_id),
        )

    cursor.execute("SELECT * FROM users WHERE telegram_id = ?", (telegram_id,))
    return cursor.fetchone(), passive_earned, prev_last_sync


def get_or_create_user(
    telegram_id: int,
    first_name: str = "Пилот",
    username: str = "",
    referrer_id: Optional[int] = None,
) -> Dict[str, Any]:
    with _db_lock:
        conn = get_connection()
        try:
            cursor = conn.cursor()
            cursor.execute("BEGIN IMMEDIATE")
            row, passive_earned, _ = _ensure_user_in_tx(
                cursor, telegram_id, first_name, username, referrer_id
            )
            conn.execute("COMMIT")
            return _serialize_user(row, passive_earned)
        except Exception:
            conn.execute("ROLLBACK")
            raise
        finally:
            conn.close()


def sync_taps(
    telegram_id: int, taps_delta: int, first_name: str = "Пилот", username: str = ""
) -> Dict[str, Any]:
    """
    Atomic tap sync using prev_last_sync BEFORE _ensure_user_in_tx updates last_sync,
    preserving exact fractional energy regen and crediting 10% referral bonus.
    """
    with _db_lock:
        conn = get_connection()
        try:
            cursor = conn.cursor()
            cursor.execute("BEGIN IMMEDIATE")
            now = int(time.time())
            row, passive_earned, prev_last_sync = _ensure_user_in_tx(
                cursor, telegram_id, first_name, username, now=now
            )

            elapsed = max(1, now - prev_last_sync)
            requested_taps = max(0, int(taps_delta))
            rate_cap = min(900, elapsed * 15 + 15)
            safe_taps = min(requested_taps, rate_cap)

            multitap = max(1, row["multitap_level"] or 1)
            available_exact = max(0.0, float(row["energy_exact"] or row["energy"] or 0))
            max_possible_taps = int(available_exact) // multitap
            accepted_taps = min(safe_taps, max_possible_taps)

            energy_spent = accepted_taps * multitap
            is_turbo = (row["turbo_until"] or 0) >= now
            score_multiplier = 3 if is_turbo else 1
            score_earned = accepted_taps * multitap * score_multiplier

            new_balance = (row["balance"] or 0) + score_earned
            new_exact = max(0.0, available_exact - energy_spent)
            new_energy = int(new_exact)
            new_taps = (row["taps_count"] or 0) + accepted_taps
            new_daily_taps = (row["daily_taps"] or 0) + accepted_taps

            cursor.execute(
                """
                UPDATE users
                SET balance = ?, energy = ?, energy_exact = ?, taps_count = ?, daily_taps = ?, last_sync = ?
                WHERE telegram_id = ?
                """,
                (new_balance, new_energy, new_exact, new_taps, new_daily_taps, now, telegram_id),
            )

            # Credit 10% referral bonus from earned tap score cleanly without rounding loss
            ref_id = row["referrer_id"]
            if ref_id and ref_id != telegram_id and score_earned > 0:
                total_acc = (row["ref_pending_score"] or 0) + score_earned
                ref_bonus = total_acc // 10
                remainder = total_acc % 10
                cursor.execute(
                    "UPDATE users SET ref_pending_score = ? WHERE telegram_id = ?",
                    (remainder, telegram_id),
                )
                if ref_bonus > 0:
                    cursor.execute(
                        """
                        UPDATE users
                        SET balance = balance + ?, ref_earned_total = ref_earned_total + ?
                        WHERE telegram_id = ?
                        """,
                        (ref_bonus, ref_bonus, ref_id),
                    )

            conn.execute("COMMIT")
            cursor.execute("SELECT * FROM users WHERE telegram_id = ?", (telegram_id,))
            updated_row = cursor.fetchone()
            return _serialize_user(updated_row, passive_earned)
        except Exception:
            conn.execute("ROLLBACK")
            raise
        finally:
            conn.close()


UPGRADE_SPECS = {
    "multitap": {"col": "multitap_level", "base": 100, "mult": 1.6, "offset": 1},
    "energy": {"col": "energy_level", "base": 150, "mult": 1.7, "offset": 1},
    "passive": {"col": "passive_level", "base": 250, "mult": 2.0, "offset": 0},
    "solar": {"col": "solar_level", "base": 900, "mult": 1.85, "offset": 0},
    "rover": {"col": "rover_level", "base": 3200, "mult": 1.9, "offset": 0},
    "dock": {"col": "dock_level", "base": 10000, "mult": 2.0, "offset": 0},
}


def get_upgrade_cost(upgrade_type: str, current_level: int) -> int:
    spec = UPGRADE_SPECS.get(upgrade_type)
    if not spec:
        raise ValueError("Invalid upgrade type")
    return int(spec["base"] * (spec["mult"] ** max(0, current_level - spec["offset"])))


def buy_upgrade(telegram_id: int, upgrade_type: str) -> Dict[str, Any]:
    """Atomic server-authoritative upgrade purchase."""
    spec = UPGRADE_SPECS.get(upgrade_type)
    if not spec:
        return {"ok": False, "error": "Invalid upgrade type"}

    with _db_lock:
        conn = get_connection()
        try:
            cursor = conn.cursor()
            cursor.execute("BEGIN IMMEDIATE")
            row, _, _ = _ensure_user_in_tx(cursor, telegram_id)

            lvl_col = spec["col"]
            current_lvl = row[lvl_col] or 0
            cost = get_upgrade_cost(upgrade_type, current_lvl)
            if (row["balance"] or 0) < cost:
                conn.execute("ROLLBACK")
                return {"ok": False, "error": "Недостаточно энергии", "cost": cost}

            new_balance = row["balance"] - cost
            new_lvl = current_lvl + 1

            if upgrade_type == "energy":
                new_max_energy = (row["max_energy"] or 500) + 100
                cursor.execute(
                    """
                    UPDATE users
                    SET balance = ?, energy_level = ?, max_energy = ?, energy = ?, energy_exact = ?,
                        daily_upgrades = daily_upgrades + 1
                    WHERE telegram_id = ?
                    """,
                    (new_balance, new_lvl, new_max_energy, new_max_energy, float(new_max_energy), telegram_id),
                )
            else:
                cursor.execute(
                    f"UPDATE users SET balance = ?, {lvl_col} = ?, daily_upgrades = daily_upgrades + 1 WHERE telegram_id = ?",
                    (new_balance, new_lvl, telegram_id),
                )

            conn.execute("COMMIT")
            cursor.execute("SELECT * FROM users WHERE telegram_id = ?", (telegram_id,))
            return {"ok": True, "user": _serialize_user(cursor.fetchone())}
        except Exception:
            conn.execute("ROLLBACK")
            raise
        finally:
            conn.close()


def claim_quest(telegram_id: int, task_id: str) -> Dict[str, Any]:
    """Atomic server-authoritative quest claim."""
    if task_id not in ("task2", "task3", "task4"):
        return {"ok": False, "error": "Unknown quest"}

    with _db_lock:
        conn = get_connection()
        try:
            cursor = conn.cursor()
            cursor.execute("BEGIN IMMEDIATE")
            row, _, _ = _ensure_user_in_tx(cursor, telegram_id)
            user = _serialize_user(row)
            claimed = user["claimed_tasks"]

            if claimed.get(task_id):
                conn.execute("ROLLBACK")
                return {"ok": False, "error": "Награда уже получена"}

            reward = 0
            if task_id == "task2" and (row["taps_count"] or 0) >= 50:
                reward = 300
            elif task_id == "task3" and (
                (row["multitap_level"] or 1) > 1
                or (row["energy_level"] or 1) > 1
                or (row["passive_level"] or 0) > 0
                or (row["solar_level"] or 0) > 0
                or (row["rover_level"] or 0) > 0
                or (row["dock_level"] or 0) > 0
            ):
                reward = 500
            elif task_id == "task4" and (row["referrals_count"] or 0) >= 1:
                reward = 1000
            else:
                conn.execute("ROLLBACK")
                return {"ok": False, "error": "Условие квеста ещё не выполнено"}

            claimed[task_id] = True
            cursor.execute(
                "UPDATE users SET balance = balance + ?, claimed_tasks = ? WHERE telegram_id = ?",
                (reward, json.dumps(claimed), telegram_id),
            )
            conn.execute("COMMIT")
            cursor.execute("SELECT * FROM users WHERE telegram_id = ?", (telegram_id,))
            return {"ok": True, "reward": reward, "user": _serialize_user(cursor.fetchone())}
        except Exception:
            conn.execute("ROLLBACK")
            raise
        finally:
            conn.close()


def apply_ad_boost(telegram_id: int, reward_bonus: int = 0) -> Dict[str, Any]:
    """Refills energy tank with cooldown (5 min) and daily cap (5/day)."""
    with _db_lock:
        conn = get_connection()
        try:
            cursor = conn.cursor()
            cursor.execute("BEGIN IMMEDIATE")
            now = int(time.time())
            today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
            row, _, _ = _ensure_user_in_tx(cursor, telegram_id, now=now)

            last_boost = row["last_ad_boost"] or 0
            if now - last_boost < AD_BOOST_COOLDOWN_SEC:
                wait_sec = AD_BOOST_COOLDOWN_SEC - (now - last_boost)
                conn.execute("ROLLBACK")
                return {"ok": False, "error": f"Перезарядка буста: подожди {wait_sec} сек."}

            boosts_today = row["ad_boosts_today"] if row["ad_boost_day"] == today else 0
            if boosts_today >= AD_BOOST_DAILY_LIMIT:
                conn.execute("ROLLBACK")
                return {"ok": False, "error": f"Дневной лимит ({AD_BOOST_DAILY_LIMIT}/день) исчерпан"}

            max_e = max(100, row["max_energy"] or 500)
            cursor.execute(
                """
                UPDATE users
                SET energy = ?,
                    energy_exact = ?,
                    balance = balance + ?,
                    last_ad_boost = ?,
                    ad_boosts_today = ?,
                    ad_boost_day = ?,
                    last_sync = ?
                WHERE telegram_id = ?
                """,
                (max_e, float(max_e), max(0, reward_bonus), now, boosts_today + 1, today, now, telegram_id),
            )
            conn.execute("COMMIT")
            cursor.execute("SELECT * FROM users WHERE telegram_id = ?", (telegram_id,))
            return {"ok": True, "user": _serialize_user(cursor.fetchone())}
        except Exception:
            conn.execute("ROLLBACK")
            raise
        finally:
            conn.close()


def get_leaderboard(limit: int = 50, viewer_id: Optional[int] = None) -> List[Dict[str, Any]]:
    """Returns top pilots ordered by balance without exposing raw telegram_ids."""
    conn = get_connection()
    try:
        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT telegram_id, first_name, username, balance, has_gold_skin
            FROM users
            ORDER BY balance DESC
            LIMIT ?
            """,
            (limit,),
        )
        rows = cursor.fetchall()
    finally:
        conn.close()

    leaderboard = []
    for rank, row in enumerate(rows, 1):
        item = {
            "rank": rank,
            "display_name": row["first_name"]
            or ("@" + row["username"] if row["username"] else f"Пилот #{rank}"),
            "balance": row["balance"],
            "has_gold_skin": bool(row["has_gold_skin"]),
            "is_me": bool(viewer_id is not None and row["telegram_id"] == viewer_id),
        }
        leaderboard.append(item)
    return leaderboard


def get_user_rank(telegram_id: int) -> int:
    conn = get_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("SELECT balance FROM users WHERE telegram_id = ?", (telegram_id,))
        row = cursor.fetchone()
        if not row:
            return 999
        cursor.execute("SELECT COUNT(*) as count FROM users WHERE balance > ?", (row["balance"],))
        return cursor.fetchone()["count"] + 1
    finally:
        conn.close()


def process_stars_purchase(
    telegram_id: int, charge_id: str, item_id: str, stars_amount: int
) -> Dict[str, Any]:
    """Atomically records verified Telegram Stars payment and unlocks perks."""
    item = STARS_CATALOG.get(item_id)
    if not item:
        logger.error(f"Unknown item {item_id} purchased by {telegram_id}")
        return {"status": "error", "message": "Unknown product"}

    with _db_lock:
        conn = get_connection()
        try:
            cursor = conn.cursor()
            cursor.execute("BEGIN IMMEDIATE")
            now = int(time.time())
            _ensure_user_in_tx(cursor, telegram_id, now=now)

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
                        energy = max_energy,
                        energy_exact = CAST(max_energy AS REAL)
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

            conn.execute("COMMIT")
            logger.info(f"Credited {item_id} ({stars_amount} Stars) to user {telegram_id}")
            return {"status": "ok", "item": item["title"]}
        except sqlite3.IntegrityError:
            conn.execute("ROLLBACK")
            logger.warning(f"Duplicate transaction ignored: {charge_id}")
            return {"status": "duplicate"}
        except Exception:
            conn.execute("ROLLBACK")
            raise
        finally:
            conn.close()


def launch_planet(telegram_id: int) -> Dict[str, Any]:
    """Advances player to the next planet expedition stage with milestone reward."""
    with _db_lock:
        conn = get_connection()
        try:
            cursor = conn.cursor()
            cursor.execute("BEGIN IMMEDIATE")
            row, _, _ = _ensure_user_in_tx(cursor, telegram_id)
            stage = row["planet_stage"] or 0
            if stage >= len(PLANETS) - 1:
                conn.execute("ROLLBACK")
                return {"ok": False, "error": "Галактика уже полностью покорена!"}

            spec = PLANETS[stage]
            if (row["balance"] or 0) < spec["goal"]:
                conn.execute("ROLLBACK")
                return {"ok": False, "error": f"Нужно накопить {spec['goal']:,} ⚡"}

            new_stage = stage + 1
            reward = spec["reward"]
            tap_bonus = spec["tap_bonus"]

            cursor.execute(
                """
                UPDATE users
                SET planet_stage = ?,
                    balance = balance + ?,
                    multitap_level = multitap_level + ?
                WHERE telegram_id = ?
                """,
                (new_stage, reward, tap_bonus, telegram_id),
            )
            conn.execute("COMMIT")
            cursor.execute("SELECT * FROM users WHERE telegram_id = ?", (telegram_id,))
            return {
                "ok": True,
                "planet_name": PLANETS[new_stage]["name"],
                "reward": reward,
                "tap_bonus": tap_bonus,
                "user": _serialize_user(cursor.fetchone()),
            }
        except Exception:
            conn.execute("ROLLBACK")
            raise
        finally:
            conn.close()


def trigger_space_event(telegram_id: int, event_type: str) -> Dict[str, Any]:
    """Server-rate-limited in-flight asteroid bonus or 10s x3 turbo flare."""
    if event_type not in ("asteroid", "turbo"):
        return {"ok": False, "error": "Unknown event type"}

    with _db_lock:
        conn = get_connection()
        try:
            cursor = conn.cursor()
            cursor.execute("BEGIN IMMEDIATE")
            now = int(time.time())
            row, _, _ = _ensure_user_in_tx(cursor, telegram_id, now=now)

            if now - (row["last_event_claim"] or 0) < EVENT_COOLDOWN_SEC:
                conn.execute("ROLLBACK")
                return {"ok": False, "error": "Событие перезаряжается"}

            reward = 0
            turbo_until = row["turbo_until"] or 0

            if event_type == "asteroid":
                reward = max(150, min(5000, int((row["balance"] or 0) * 0.03) + (row["multitap_level"] or 1) * 25))
                cursor.execute(
                    "UPDATE users SET balance = balance + ?, last_event_claim = ? WHERE telegram_id = ?",
                    (reward, now, telegram_id),
                )
            else:
                turbo_until = now + 10
                cursor.execute(
                    "UPDATE users SET turbo_until = ?, last_event_claim = ? WHERE telegram_id = ?",
                    (turbo_until, now, telegram_id),
                )

            conn.execute("COMMIT")
            cursor.execute("SELECT * FROM users WHERE telegram_id = ?", (telegram_id,))
            return {
                "ok": True,
                "event_type": event_type,
                "reward": reward,
                "turbo_until": turbo_until,
                "user": _serialize_user(cursor.fetchone()),
            }
        except Exception:
            conn.execute("ROLLBACK")
            raise
        finally:
            conn.close()


def claim_daily_streak(telegram_id: int) -> Dict[str, Any]:
    """Grants daily login streak reward (Day 1..7)."""
    with _db_lock:
        conn = get_connection()
        try:
            cursor = conn.cursor()
            cursor.execute("BEGIN IMMEDIATE")
            row, _, _ = _ensure_user_in_tx(cursor, telegram_id)
            now_dt = datetime.now(timezone.utc)
            today = now_dt.strftime("%Y-%m-%d")
            yesterday = (now_dt - timedelta(days=1)).strftime("%Y-%m-%d")

            if (row["last_streak_day"] or "") == today:
                conn.execute("ROLLBACK")
                return {"ok": False, "error": "Сегодняшний бонус уже получен"}

            prev_streak = row["streak_days"] or 0
            new_streak = ((prev_streak % 7) + 1) if (row["last_streak_day"] or "") == yesterday else 1
            reward = STREAK_REWARDS[new_streak - 1]

            cursor.execute(
                """
                UPDATE users
                SET streak_days = ?, last_streak_day = ?, balance = balance + ?
                WHERE telegram_id = ?
                """,
                (new_streak, today, reward, telegram_id),
            )
            conn.execute("COMMIT")
            cursor.execute("SELECT * FROM users WHERE telegram_id = ?", (telegram_id,))
            return {
                "ok": True,
                "streak_day": new_streak,
                "reward": reward,
                "user": _serialize_user(cursor.fetchone()),
            }
        except Exception:
            conn.execute("ROLLBACK")
            raise
        finally:
            conn.close()


def claim_daily_mission(telegram_id: int, mission_id: str) -> Dict[str, Any]:
    """Claims 24h resetting daily mission."""
    if mission_id not in ("d_taps", "d_upg"):
        return {"ok": False, "error": "Unknown daily mission"}

    with _db_lock:
        conn = get_connection()
        try:
            cursor = conn.cursor()
            cursor.execute("BEGIN IMMEDIATE")
            row, _, _ = _ensure_user_in_tx(cursor, telegram_id)
            user = _serialize_user(row)
            claimed = user["daily_claimed"]

            if claimed.get(mission_id):
                conn.execute("ROLLBACK")
                return {"ok": False, "error": "Награда за сегодня уже получена"}

            reward = 0
            if mission_id == "d_taps" and (row["daily_taps"] or 0) >= 200:
                reward = 600
            elif mission_id == "d_upg" and (row["daily_upgrades"] or 0) >= 1:
                reward = 800
            else:
                conn.execute("ROLLBACK")
                return {"ok": False, "error": "Условие на сегодня ещё не выполнено"}

            claimed[mission_id] = True
            cursor.execute(
                "UPDATE users SET balance = balance + ?, daily_claimed = ? WHERE telegram_id = ?",
                (reward, json.dumps(claimed), telegram_id),
            )
            conn.execute("COMMIT")
            cursor.execute("SELECT * FROM users WHERE telegram_id = ?", (telegram_id,))
            return {"ok": True, "reward": reward, "user": _serialize_user(cursor.fetchone())}
        except Exception:
            conn.execute("ROLLBACK")
            raise
        finally:
            conn.close()


def get_admin_stats() -> Dict[str, Any]:
    """Aggregates operational metrics for the admin /stats command."""
    now = int(time.time())
    day_ago = now - 86400
    today_utc = datetime.now(timezone.utc).strftime("%Y-%m-%d")

    with _db_lock:
        conn = get_connection()
        try:
            cursor = conn.cursor()
            summary = cursor.execute(
                """
                SELECT
                    COUNT(*) AS total_users,
                    SUM(CASE WHEN created_at >= ? THEN 1 ELSE 0 END) AS new_24h,
                    SUM(CASE WHEN last_sync >= ? OR daily_day = ? THEN 1 ELSE 0 END) AS active_24h,
                    SUM(CASE WHEN referrer_id IS NOT NULL THEN 1 ELSE 0 END) AS referred_users,
                    COALESCE(SUM(balance), 0) AS total_balance,
                    COALESCE(SUM(taps_count), 0) AS total_taps,
                    SUM(CASE WHEN streak_days >= 2 THEN 1 ELSE 0 END) AS streak_2plus
                FROM users
                """,
                (day_ago, day_ago, today_utc),
            ).fetchone()

            tx_summary = cursor.execute(
                """
                SELECT
                    COUNT(*) AS orders_count,
                    COALESCE(SUM(stars_amount), 0) AS total_stars
                FROM transactions
                WHERE status = 'COMPLETED'
                """
            ).fetchone()

            planet_rows = cursor.execute(
                """
                SELECT COALESCE(planet_stage, 0) AS stage, COUNT(*) AS cnt
                FROM users
                GROUP BY COALESCE(planet_stage, 0)
                ORDER BY stage ASC
                """
            ).fetchall()

            top_rows = cursor.execute(
                """
                SELECT first_name, username, balance, COALESCE(planet_stage, 0) AS planet_stage
                FROM users
                ORDER BY balance DESC
                LIMIT 5
                """
            ).fetchall()

            planets_breakdown = []
            for r in planet_rows:
                idx = max(0, min(int(r["stage"]), len(PLANETS) - 1))
                planets_breakdown.append({
                    "stage": idx,
                    "name": PLANETS[idx]["name"],
                    "count": int(r["cnt"] or 0),
                })

            top_pilots = []
            for r in top_rows:
                idx = max(0, min(int(r["planet_stage"]), len(PLANETS) - 1))
                top_pilots.append({
                    "name": (r["first_name"] or "Пилот").strip() or "Пилот",
                    "username": (r["username"] or "").strip(),
                    "balance": int(r["balance"] or 0),
                    "planet": PLANETS[idx]["name"],
                })

            return {
                "total_users": int(summary["total_users"] or 0),
                "new_24h": int(summary["new_24h"] or 0),
                "active_24h": int(summary["active_24h"] or 0),
                "referred_users": int(summary["referred_users"] or 0),
                "total_balance": int(summary["total_balance"] or 0),
                "total_taps": int(summary["total_taps"] or 0),
                "streak_2plus": int(summary["streak_2plus"] or 0),
                "orders_count": int(tx_summary["orders_count"] or 0),
                "total_stars": int(tx_summary["total_stars"] or 0),
                "planets": planets_breakdown,
                "top_pilots": top_pilots,
            }
        finally:
            conn.close()


init_db()
