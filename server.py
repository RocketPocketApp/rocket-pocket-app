import hashlib
import hmac
import html
import json
import logging
import time
import urllib.parse
from typing import Optional, Dict, Any

from fastapi import FastAPI, HTTPException, Form, Request
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
import httpx2

import database
from config import BOT_TOKEN, ADMIN_BOT_TOKEN, ADMIN_CHAT_ID
from security_utils import install_secret_redaction

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
install_secret_redaction()
logger = logging.getLogger("secure_backend")

app = FastAPI(
    title="RocketPocket Secure Backend",
    docs_url=None,
    redoc_url=None,
    openapi_url=None,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "https://rocketpocketapp.github.io",
        "https://rp.nwtr.net",
        "http://localhost:8000",
        "http://127.0.0.1:8000",
    ],
    allow_credentials=True,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["*"],
)


@app.middleware("http")
async def add_security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "no-referrer"
    return response


def verify_telegram_init_data(init_data: str, bot_token: str) -> Optional[Dict[str, Any]]:
    """
    Cryptographically verifies Telegram WebApp initData HMAC-SHA256 signature
    and checks timestamp freshness to prevent replay attacks.
    """
    if not init_data or not bot_token:
        return None
    try:
        parsed_data = dict(urllib.parse.parse_qsl(init_data))
        if "hash" not in parsed_data:
            return None
        received_hash = parsed_data.pop("hash")

        auth_date = int(parsed_data.get("auth_date", 0))
        if time.time() - auth_date > 86400:
            logger.warning("Rejected expired Telegram initData")
            return None

        data_check_string = "\n".join(f"{k}={v}" for k, v in sorted(parsed_data.items()))
        secret_key = hmac.new(b"WebAppData", bot_token.encode(), hashlib.sha256).digest()
        calculated_hash = hmac.new(secret_key, data_check_string.encode(), hashlib.sha256).hexdigest()

        if hmac.compare_digest(calculated_hash, received_hash):
            user_obj = json.loads(parsed_data.get("user", "{}"))
            if not isinstance(user_obj.get("id"), int):
                return None
            return user_obj
        return None
    except Exception as e:
        # Do not put the raw initData/query string into logs.
        logger.error("Error validating initData: %s", type(e).__name__)
        return None


sync_rate_limit: Dict[int, float] = {}
feedback_rate_limit: Dict[int, float] = {}
invoice_rate_limit: Dict[int, float] = {}


def _check_rate_limit(cache: Dict[int, float], user_id: int, min_interval: float, now: float) -> bool:
    if len(cache) > 2000:
        cutoff = now - max(60.0, min_interval * 10)
        expired = [k for k, ts in cache.items() if ts < cutoff]
        for k in expired:
            cache.pop(k, None)
    last_ts = cache.get(user_id, 0.0)
    if now - last_ts < min_interval:
        return False
    cache[user_id] = now
    return True


class AuthPayload(BaseModel):
    initData: str = Field(..., max_length=4096)


class SyncTapsPayload(BaseModel):
    initData: str = Field(..., max_length=4096)
    tapsDelta: int = Field(0, ge=0, le=2000)


class UpgradePayload(BaseModel):
    initData: str = Field(..., max_length=4096)
    upgradeType: str = Field(..., pattern="^(multitap|energy|passive|solar|rover|dock)$")


class QuestPayload(BaseModel):
    initData: str = Field(..., max_length=4096)
    taskId: str = Field(..., pattern="^task[234]$")


class BoostPayload(BaseModel):
    initData: str = Field(..., max_length=4096)


class InvoiceRequest(BaseModel):
    initData: str = Field(..., max_length=4096)
    itemId: str = Field(..., max_length=64)


class LeaderboardPayload(BaseModel):
    initData: Optional[str] = Field(None, max_length=4096)


class EventPayload(BaseModel):
    initData: str = Field(..., max_length=4096)
    eventType: str = Field(..., pattern="^(asteroid|turbo)$")


class DailyMissionPayload(BaseModel):
    initData: str = Field(..., max_length=4096)
    missionId: str = Field(..., pattern="^(d_taps|d_upg)$")


@app.post("/api/user-profile")
async def get_user_profile(payload: AuthPayload):
    user = verify_telegram_init_data(payload.initData, BOT_TOKEN)
    if not user:
        raise HTTPException(status_code=401, detail="Invalid cryptographic signature")
    db_user = database.get_or_create_user(
        user["id"], user.get("first_name", "Пилот"), user.get("username", "")
    )
    rank = database.get_user_rank(user["id"])
    return {
        "ok": True,
        "user": db_user,
        "rank": rank,
        "catalog": list(database.STARS_CATALOG.values()),
    }


@app.post("/api/sync")
async def sync_player_progress(payload: SyncTapsPayload):
    user = verify_telegram_init_data(payload.initData, BOT_TOKEN)
    if not user:
        raise HTTPException(status_code=401, detail="Invalid cryptographic signature")

    user_id = user["id"]
    now = time.time()
    if not _check_rate_limit(sync_rate_limit, user_id, 0.8, now):
        raise HTTPException(status_code=429, detail="Too Many Requests")

    updated = database.sync_taps(
        telegram_id=user_id,
        taps_delta=payload.tapsDelta,
        first_name=user.get("first_name", "Пилот"),
        username=user.get("username", ""),
    )
    rank = database.get_user_rank(user_id)
    return {"ok": True, "user": updated, "rank": rank, "server_time": int(now)}


@app.post("/api/buy-upgrade")
async def api_buy_upgrade(payload: UpgradePayload):
    user = verify_telegram_init_data(payload.initData, BOT_TOKEN)
    if not user:
        raise HTTPException(status_code=401, detail="Invalid cryptographic signature")
    res = database.buy_upgrade(user["id"], payload.upgradeType)
    if not res.get("ok"):
        raise HTTPException(status_code=400, detail=res.get("error", "Upgrade failed"))
    return {"ok": True, "user": res["user"], "rank": database.get_user_rank(user["id"])}


@app.post("/api/claim-quest")
async def api_claim_quest(payload: QuestPayload):
    user = verify_telegram_init_data(payload.initData, BOT_TOKEN)
    if not user:
        raise HTTPException(status_code=401, detail="Invalid cryptographic signature")
    res = database.claim_quest(user["id"], payload.taskId)
    if not res.get("ok"):
        raise HTTPException(status_code=400, detail=res.get("error", "Quest claim failed"))
    return {
        "ok": True,
        "reward": res["reward"],
        "user": res["user"],
        "rank": database.get_user_rank(user["id"]),
    }


@app.post("/api/launch-planet")
async def api_launch_planet(payload: AuthPayload):
    user = verify_telegram_init_data(payload.initData, BOT_TOKEN)
    if not user:
        raise HTTPException(status_code=401, detail="Invalid cryptographic signature")
    res = database.launch_planet(user["id"])
    if not res.get("ok"):
        raise HTTPException(status_code=400, detail=res.get("error", "Launch failed"))
    return {
        "ok": True,
        "planet_name": res["planet_name"],
        "reward": res["reward"],
        "tap_bonus": res["tap_bonus"],
        "user": res["user"],
        "rank": database.get_user_rank(user["id"]),
    }


@app.post("/api/trigger-event")
async def api_trigger_event(payload: EventPayload):
    user = verify_telegram_init_data(payload.initData, BOT_TOKEN)
    if not user:
        raise HTTPException(status_code=401, detail="Invalid cryptographic signature")
    res = database.trigger_space_event(user["id"], payload.eventType)
    if not res.get("ok"):
        raise HTTPException(status_code=429, detail=res.get("error", "Event cooldown"))
    return {
        "ok": True,
        "event_type": res["event_type"],
        "reward": res["reward"],
        "turbo_until": res["turbo_until"],
        "user": res["user"],
        "rank": database.get_user_rank(user["id"]),
    }


@app.post("/api/claim-streak")
async def api_claim_streak(payload: AuthPayload):
    user = verify_telegram_init_data(payload.initData, BOT_TOKEN)
    if not user:
        raise HTTPException(status_code=401, detail="Invalid cryptographic signature")
    res = database.claim_daily_streak(user["id"])
    if not res.get("ok"):
        raise HTTPException(status_code=400, detail=res.get("error", "Already claimed today"))
    return {
        "ok": True,
        "streak_day": res["streak_day"],
        "reward": res["reward"],
        "user": res["user"],
        "rank": database.get_user_rank(user["id"]),
    }


@app.post("/api/claim-daily")
async def api_claim_daily(payload: DailyMissionPayload):
    user = verify_telegram_init_data(payload.initData, BOT_TOKEN)
    if not user:
        raise HTTPException(status_code=401, detail="Invalid cryptographic signature")
    res = database.claim_daily_mission(user["id"], payload.missionId)
    if not res.get("ok"):
        raise HTTPException(status_code=400, detail=res.get("error", "Daily mission failed"))
    return {
        "ok": True,
        "reward": res["reward"],
        "user": res["user"],
        "rank": database.get_user_rank(user["id"]),
    }


@app.post("/api/ad-boost")
async def api_ad_boost(payload: BoostPayload):
    user = verify_telegram_init_data(payload.initData, BOT_TOKEN)
    if not user:
        raise HTTPException(status_code=401, detail="Invalid cryptographic signature")
    # Never trust client-supplied bonus; enforce cooldown & daily cap server-side
    res = database.apply_ad_boost(user["id"], reward_bonus=0)
    if not res.get("ok"):
        raise HTTPException(status_code=429, detail=res.get("error", "Boost cooldown"))
    return {"ok": True, "user": res["user"]}


@app.post("/api/create-stars-invoice")
async def create_stars_invoice(payload: InvoiceRequest):
    user = verify_telegram_init_data(payload.initData, BOT_TOKEN)
    if not user:
        raise HTTPException(status_code=401, detail="Invalid cryptographic signature")

    now = time.time()
    if not _check_rate_limit(invoice_rate_limit, user["id"], 3.0, now):
        raise HTTPException(status_code=429, detail="Too Many Requests")

    item = database.STARS_CATALOG.get(payload.itemId)
    if not item:
        raise HTTPException(status_code=400, detail="Unknown Stars item")

    invoice_payload = f"item:{payload.itemId}:user:{user['id']}:time:{int(time.time())}"
    try:
        async with httpx2.AsyncClient(timeout=15.0) as client:
            res = await client.post(
                f"https://api.telegram.org/bot{BOT_TOKEN}/createInvoiceLink",
                json={
                    "title": item["title"],
                    "description": item["description"],
                    "payload": invoice_payload,
                    "currency": "XTR",
                    "prices": [{"label": item["title"], "amount": item["stars"]}],
                },
            )
            data = res.json()
        if data.get("ok"):
            return {"ok": True, "invoiceLink": data["result"], "item": item}
        logger.error(f"createInvoiceLink failed: {data}")
        raise HTTPException(status_code=500, detail="Telegram invoice link error")
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error communicating with Telegram Bot API: {e}")
        raise HTTPException(status_code=500, detail="Bot API error")


@app.get("/api/leaderboard")
async def get_leaderboard_public():
    return {"ok": True, "leaderboard": database.get_leaderboard(50)}


@app.post("/api/leaderboard")
async def get_leaderboard_authed(payload: LeaderboardPayload):
    viewer_id = None
    if payload.initData:
        user = verify_telegram_init_data(payload.initData, BOT_TOKEN)
        if user:
            viewer_id = user["id"]
    return {"ok": True, "leaderboard": database.get_leaderboard(50, viewer_id=viewer_id)}


@app.post("/api/submit-feedback")
async def submit_feedback(
    initData: str = Form(..., max_length=4096),
    text: str = Form("", max_length=500),
    tag: str = Form("Идея", max_length=40),
):
    user = verify_telegram_init_data(initData, BOT_TOKEN)
    if not user:
        raise HTTPException(status_code=401, detail="Invalid cryptographic signature")

    user_id = user["id"]
    now = time.time()
    if not _check_rate_limit(feedback_rate_limit, user_id, 5.0, now):
        raise HTTPException(status_code=429, detail="Wait a few seconds before sending again")

    clean_text = text.strip()[:400]
    if not clean_text:
        raise HTTPException(status_code=400, detail="Feedback text cannot be empty")

    db_user = database.get_or_create_user(
        user_id, user.get("first_name", "Пилот"), user.get("username", "")
    )

    safe_name = html.escape(user.get("first_name", "Пилот"))
    safe_user = f"@{html.escape(user['username'])}" if user.get("username") else "скрыт"
    safe_tag = html.escape(tag[:30])
    safe_text = html.escape(clean_text)

    report_message = (
        f"💡 <b>НОВАЯ ИДЕЯ ДЛЯ ROCKETPOCKET</b>\n\n"
        f"🏷 <b>Категория:</b> #{safe_tag}\n"
        f"👤 <b>Пилот:</b> {safe_name} ({safe_user})\n"
        f"🆔 <b>ID:</b> <code>{user_id}</code>\n"
        f"⚡ <b>Баланс ракеты:</b> {db_user['balance']:,} ⚡\n\n"
        f"📝 <b>ПРЕДЛОЖЕНИЕ:</b>\n"
        f"<i>«{safe_text}»</i>\n\n"
        f"🛰 <i>Отправлено через Центр Управления Полётами (100% Text Feedback).</i>"
    )

    try:
        async with httpx2.AsyncClient(timeout=15.0) as client:
            resp = await client.post(
                f"https://api.telegram.org/bot{ADMIN_BOT_TOKEN}/sendMessage",
                json={"chat_id": ADMIN_CHAT_ID, "text": report_message, "parse_mode": "HTML"},
            )
            if not resp.json().get("ok"):
                raise HTTPException(status_code=502, detail="Admin bot delivery failed")
        return {"ok": True, "status": "success"}
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Failed to forward feedback: {e}")
        raise HTTPException(status_code=500, detail="Backend dispatch error")


@app.get("/api/health")
async def health():
    return {"status": "healthy", "service": "RocketPocket Security Shield & Stars Gateway"}
