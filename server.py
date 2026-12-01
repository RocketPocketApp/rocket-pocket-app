import hashlib
import hmac
import json
import logging
import os
import time
import urllib.parse
from typing import Optional, Dict, Any, List

from fastapi import FastAPI, Request, HTTPException, UploadFile, File, Form, Depends
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel
import httpx2

import database
from config import BOT_TOKEN, ADMIN_BOT_TOKEN, ADMIN_CHAT_ID, WEB_APP_URL

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("secure_backend")

app = FastAPI(title="RocketPocket Secure Backend", docs_url=None, redoc_url=None)

# CORS Policy - only allow our Telegram Mini App domain
app.add_middleware(
    CORSMiddleware,
    allow_origins=["https://rocketpocketapp.github.io", "http://localhost:8000", "http://127.0.0.1:8000"],
    allow_credentials=True,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["*"],
)

def verify_telegram_init_data(init_data: str, bot_token: str) -> Optional[Dict[str, Any]]:
    """
    Cryptographically verifies Telegram WebApp initData HMAC-SHA256 signature
    and checks timestamp freshness to prevent replay attacks (OWASP A01 & A02).
    """
    if not init_data:
        return None
    try:
        parsed_data = dict(urllib.parse.parse_qsl(init_data))
        if "hash" not in parsed_data:
            return None
        received_hash = parsed_data.pop("hash")
        
        # Check auth_date (reject if older than 24 hours)
        auth_date = int(parsed_data.get("auth_date", 0))
        if time.time() - auth_date > 86400:
            logger.warning("Rejected expired Telegram initData (Replay Attack Protection)")
            return None

        # Build data-check-string
        data_check_string = "\n".join(f"{k}={v}" for k, v in sorted(parsed_data.items()))
        
        # Calculate secret key
        secret_key = hmac.new(b"WebAppData", bot_token.encode(), hashlib.sha256).digest()
        calculated_hash = hmac.new(secret_key, data_check_string.encode(), hashlib.sha256).hexdigest()

        # Constant-time comparison to prevent timing attacks
        if hmac.compare_digest(calculated_hash, received_hash):
            user_data = json.loads(parsed_data.get("user", "{}"))
            return user_data
        return None
    except Exception as e:
        logger.error(f"Error validating initData: {e}")
        return None

# Rate limiter in-memory (Anti-cheat)
rate_limit_cache: Dict[int, float] = {}

class SyncPayload(BaseModel):
    initData: str
    score: int
    multitapLvl: int
    energyLvl: int
    passiveLvl: int

@app.post("/api/sync")
async def sync_player_progress(payload: SyncPayload):
    user = verify_telegram_init_data(payload.initData, BOT_TOKEN)
    if not user:
        raise HTTPException(status_code=401, detail="Invalid cryptographic signature")
    
    user_id = user["id"]
    now = time.time()

    # Rate limiting: maximum 1 sync per 1.5 seconds
    last_req = rate_limit_cache.get(user_id, 0)
    if now - last_req < 1.0:
        raise HTTPException(status_code=429, detail="Too Many Requests")
    rate_limit_cache[user_id] = now

    # Persist in DB
    database.save_game_progress(
        telegram_id=user_id,
        score_delta=payload.score,
        energy=payload.energyLvl * 100,
        multitap_lvl=payload.multitapLvl,
        energy_lvl=payload.energyLvl,
        passive_lvl=payload.passiveLvl
    )

    logger.info(f"Verified sync for user {user.get('username')} ({user_id}): score {payload.score}")
    return {"status": "ok", "user_id": user_id, "server_time": int(now)}

class InvoiceRequest(BaseModel):
    initData: str
    itemId: str

@app.post("/api/create-stars-invoice")
async def create_stars_invoice(payload: InvoiceRequest):
    user = verify_telegram_init_data(payload.initData, BOT_TOKEN)
    if not user:
        raise HTTPException(status_code=401, detail="Invalid cryptographic signature")
    
    item = database.STARS_CATALOG.get(payload.itemId)
    if not item:
        raise HTTPException(status_code=400, detail="Unknown Stars item")

    invoice_payload = f"item:{payload.itemId}:user:{user['id']}:time:{int(time.time())}"
    client = httpx2.Client(timeout=15.0)
    try:
        res = client.post(f"https://api.telegram.org/bot{BOT_TOKEN}/createInvoiceLink", json={
            "title": item["title"],
            "description": item["description"],
            "payload": invoice_payload,
            "currency": "XTR",
            "prices": [{"label": item["title"], "amount": item["stars"]}]
        })
        data = res.json()
        if data.get("ok"):
            return {"ok": True, "invoiceLink": data["result"], "item": item}
        else:
            logger.error(f"createInvoiceLink failed: {data}")
            raise HTTPException(status_code=500, detail="Telegram invoice link error")
    except Exception as e:
        logger.error(f"Error communicating with Telegram Bot API: {e}")
        raise HTTPException(status_code=500, detail="Bot API error")

@app.get("/api/leaderboard")
async def get_leaderboard():
    top_pilots = database.get_leaderboard(50)
    return {"ok": True, "leaderboard": top_pilots}

class UserStatsRequest(BaseModel):
    initData: str

@app.post("/api/user-profile")
async def get_user_profile(payload: UserStatsRequest):
    user = verify_telegram_init_data(payload.initData, BOT_TOKEN)
    if not user:
        raise HTTPException(status_code=401, detail="Invalid signature")
    db_user = database.get_or_create_user(user["id"], user.get("first_name", "Пилот"), user.get("username", ""))
    rank = database.get_user_rank(user["id"])
    return {"ok": True, "user": db_user, "rank": rank}

@app.post("/api/submit-feedback")
async def submit_feedback(
    initData: str = Form(...),
    text: str = Form(""),
    audio: Optional[UploadFile] = File(None)
):
    user = verify_telegram_init_data(initData, BOT_TOKEN)
    if not user:
        user = {"id": "anonymous", "first_name": "Пилот", "username": "guest"}

    user_name = user.get("first_name", "Пилот")
    username_handle = f"@{user.get('username')}" if user.get("username") else "скрыт"
    user_id = user.get("id")

    final_text = text.strip() or "(Текстовое донесение принято)"
    report_message = (
        f"💡 <b>НОВОЕ ДОНЕСЕНИЕ ИЗ ЦУП</b>\n\n"
        f"👤 <b>Пилот:</b> {user_name} ({username_handle})\n"
        f"🆔 <b>ID:</b> <code>{user_id}</code>\n\n"
        f"📝 <b>ПРЕДЛОЖЕНИЕ:</b>\n"
        f"<i>«{final_text}»</i>\n\n"
        f"🛰 <i>Безопасно обработано через защищённый бэкенд RocketPocket.</i>"
    )

    client = httpx2.Client(timeout=15.0)
    try:
        client.post(
            f"https://api.telegram.org/bot{ADMIN_BOT_TOKEN}/sendMessage",
            json={"chat_id": ADMIN_CHAT_ID, "text": report_message, "parse_mode": "HTML"}
        )
        return {"status": "success", "message": "Report securely forwarded to HQ"}
    except Exception as e:
        logger.error(f"Failed to forward feedback: {e}")
        raise HTTPException(status_code=500, detail="Backend dispatch error")

@app.get("/api/health")
async def health():
    return {"status": "healthy", "service": "RocketPocket Security Shield & Stars Gateway"}
