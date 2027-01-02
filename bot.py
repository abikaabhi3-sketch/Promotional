import asyncio
import datetime
import gc
import io
import json
import logging
import os
import random
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from flask import Flask, jsonify, render_template_string, request

# =========================================================
# CORE CONFIGURATION
# =========================================================
MASTER_TOKEN = os.environ.get("BOT_TOKEN", "9139653672:AAE8LJZhzQ-G-LfD6BGe3HM9Ae1ubJRImEA")
ADMIN_ID = 8844973990
RENDER_APP_URL = os.environ.get("RENDER_EXTERNAL_URL", "").rstrip("/")

IST_TZ = datetime.timezone(datetime.timedelta(hours=5, minutes=30))

ALL_ALLOWED_UPDATES = [
    "message",
    "edited_message",
    "channel_post",
    "edited_channel_post",
    "callback_query",
    "my_chat_member",
    "chat_member",
    "managed_bot",
]

# =========================================================
# DYNAMIC CONFIGURATION (EDITABLE LIVE VIA /admin)
# =========================================================
BOT_CONFIG = {
    "master_token": MASTER_TOKEN,
    "bot_active": True,
    "premium_enabled": True,
    "ads_enabled": True,
    "adsterra_direct_link": "https://www.profitablecpmrate.com/",
    "adsterra_api_token": "",
    "adsterra_banner_code": "",
    "ad_watch_seconds": 5,
    "passive_ad_seconds": 30,
    "storage_channel_id": "-1006008169219",
    "caption_text": (
        "Hello {mention} 👋\n\n"
        "Manipur New Local Special Free — Loi yengba yarabne, apamba khudingmak ywrabne ✅ 🎉\n\n"
        "👇 <b>Tap the buttons below to watch, unlock, or check your plan:</b>"
    ),
    "premium_caption_text": (
        "💎 <b>PREMIUM CHANNELS</b>\n\n"
        "✨ <i>Select a channel below to view plans & unlock exclusive HD content:</i>"
    ),
    "premium_image_url": "",
    "premium_video_url": "",
    "image_url": "https://i.ibb.co/j9p0TG0Z/IMG-20260616-200109-211.jpg",
    "video_url": "https://collectionstorage-collection-streamer.hf.space/153/video-2026-04-04_08-34-57.mp4?hash=bd3beb",
    "btn1_name": "🌐 iOS WebApp",
    "btn1_url": "https://manipurikhudolcom.blogspot.com",
    "btn2_name": "📲 Android App",
    "apk_url": "https://appteka.store/app/0bar348335",
    "apk_file_id": None,
    "btn3_name": "🔓 Share & Unlock",
    "unlock_url": "https://t.me/+4ZhQCMSJ2jNlOTg1",
    "free_video_limit": 5,
    "premium_batch_limit": 10,
    "upi_id": "ningthibileikol@upi",
    "qr_image_url": "https://api.qrserver.com/v1/create-qr-code/?size=400x400&data=upi://pay?pa=ningthibileikol@upi",
    "qr_file_id": None,
}

# =========================================================
# UNLIMITED SPONSOR ADS LIST (APPENDED LIVE VIA /admin)
# =========================================================
SPONSOR_ADS = [
    {"title": "Sponsor Offer #1", "url": "https://manipurikhudolcom.blogspot.com", "reward": 5},
    {"title": "Sponsor Offer #2", "url": "https://appteka.store/app/0bar348335", "reward": 10},
    {"title": "Sponsor Offer #3", "url": "https://www.profitablecpmrate.com/", "reward": 15},
]

# =========================================================
# PREMIUM CHANNELS CATALOG (VIDEO/AUDIO/PHOTO/FILE/STORY)
# =========================================================
PREMIUM_CHANNELS = {
    "local_premium": {
        "name": "Local Premium",
        "desc": "Exclusive Manipur Local Special HD Collection",
        "plans": [
            {"label": "1 Month", "days": 30, "price": "₹199"},
            {"label": "3 Months", "days": 90, "price": "₹499"},
            {"label": "6 Months", "days": 180, "price": "₹899"},
            {"label": "1 Year", "days": 365, "price": "₹1499"},
        ],
        "videos": [],
    },
    "all_in_one_vip": {
        "name": "All in One VIP",
        "desc": "Complete VIP Access to All Categories & Releases",
        "plans": [
            {"label": "1 Month", "days": 30, "price": "₹299"},
            {"label": "3 Months", "days": 90, "price": "₹699"},
            {"label": "6 Months", "days": 180, "price": "₹1199"},
            {"label": "1 Year", "days": 365, "price": "₹1999"},
        ],
        "videos": [],
    },
    "stories_book": {
        "name": "Stories Book",
        "desc": "Full Series & Written Story Episodes",
        "plans": [
            {"label": "1 Month", "days": 30, "price": "₹149"},
            {"label": "3 Months", "days": 90, "price": "₹399"},
            {"label": "6 Months", "days": 180, "price": "₹699"},
            {"label": "1 Year", "days": 365, "price": "₹1199"},
        ],
        "videos": [],
    },
}

# =========================================================
# LIGHTWEIGHT IN-MEMORY + UNLIMITED CLOUD DOCUMENT DATABASE
# =========================================================
MAX_CACHE_SIZE = 300
MAX_FILE_ID_CACHE = 800

FREE_VIDEOS = []
ALL_USERS = set()
USER_NAMES = {}           # {str(user_id): "First Name"} -> Shown beside User ID everywhere in Admin!
USER_BOTS = {}
USER_STATES = {}
USER_SUBSCRIPTIONS = {}   # {uid_str: {cid: {"activated_at", "expires_at", "plan_label", "price", "idx", "paused": bool, "user_name": str}}}
EXPIRED_SUBSCRIPTIONS = []  # [{"user_id", "user_name", "channel_id", "plan_label", "price", "activated_at", "expires_at"}]
TOTAL_APPROVED_AMOUNT = 0.0
USER_PAYMENT_FLOW = {}
PENDING_PAYMENTS = {}
ACTIVE_PREMIUM_MSGS = {}

PERSISTENT_MENU_ANCHORS = {}
BOT_ID_CACHE = {}
ADMIN_CHAT_BRIDGE = {}
ADMIN_ACTIVE_REPLY_TARGET = {}
ADMIN_PANEL_MSGS = []
RELAY_FILE_ID_CACHE = {}
PROCESSED_UPDATE_IDS = set()

RUNNING_TOKENS = set()
STOPPED_TOKENS = set()
PROCESSED_BOT_IDS = set()
GROUP_BOT_MEMBERS = {}
GROUP_LAST_MSG = {}
PRIVATE_BOT_MSGS = {}

media_toggle = {}
user_cooldown = {}
cb_cooldown = {}
start_cooldown = {}
admin_pending_action = {}
MASTER_BOT_ID = 0
MASTER_BOT_USERNAME = ""
CLOUD_STATE_MSG_ID = 0
CLOUD_SYNC_PENDING = False
COOLDOWN_SECONDS = 1.0

logging.basicConfig(
    format="%(asctime)s - %(levelname)s - %(message)s",
    level=logging.INFO,
)
logger = logging.getLogger("MultiBotEngine")


def format_ist_datetime(ts: float) -> str:
    if not ts:
        return "N/A"
    dt = datetime.datetime.fromtimestamp(ts, tz=IST_TZ)
    return dt.strftime("%d %b %Y, %I:%M %p IST")


def parse_price_amount(price_str: str) -> float:
    m = re.search(r"\d+(?:\.\d+)?", str(price_str or ""))
    return float(m.group()) if m else 0.0


def register_user(user_id: int, first_name: str = ""):
    if user_id and int(user_id) > 0:
        ALL_USERS.add(int(user_id))
        if first_name and str(first_name).strip():
            USER_NAMES[str(user_id)] = str(first_name).strip()


def get_user_display_name(user_id: int, fallback: str = "") -> str:
    uid_str = str(user_id)
    if USER_NAMES.get(uid_str):
        return USER_NAMES[uid_str]
    for b in USER_BOTS.get(uid_str, []):
        if b.get("owner_name"):
            return b["owner_name"]
    if fallback and str(fallback).strip():
        return str(fallback).strip()
    return f"User {user_id}"


def format_user_label(user_id: int, fallback_name: str = "") -> str:
    name = get_user_display_name(user_id, fallback_name)
    return f"{name} (<code>{user_id}</code>)"


def get_all_known_user_ids() -> list[int]:
    ids = set(ALL_USERS)
    for k in USER_STATES.keys():
        if str(k).isdigit():
            ids.add(int(k))
    for k in USER_BOTS.keys():
        if str(k).isdigit():
            ids.add(int(k))
    for k in USER_SUBSCRIPTIONS.keys():
        if str(k).isdigit():
            ids.add(int(k))
    ids.discard(ADMIN_ID)
    return sorted(ids)


def get_active_premium_user_ids() -> list[int]:
    now = time.time()
    out = set()
    for uid_str, subs in USER_SUBSCRIPTIONS.items():
        if not str(uid_str).isdigit():
            continue
        for cid, info in subs.items():
            if info.get("expires_at", 0) > now and not info.get("paused", False) and cid in PREMIUM_CHANNELS:
                out.add(int(uid_str))
    return sorted(out)


def get_free_only_user_ids() -> list[int]:
    prem_ids = set(get_active_premium_user_ids())
    return [uid for uid in get_all_known_user_ids() if uid not in prem_ids]


def build_serialized_state() -> dict:
    clean_free = [
        {
            "type": "video",
            "file_id": v["file_id"],
            "unique_id": v.get("unique_id", ""),
            "uploader_id": int(v.get("uploader_id", ADMIN_ID)),
            "caption": v.get("caption", ""),
        }
        for v in FREE_VIDEOS
    ]
    clean_prem = {}
    for cid, ch in PREMIUM_CHANNELS.items():
        clean_items = []
        for item in ch.get("videos", []):
            if item.get("type") == "story":
                clean_items.append({"type": "story", "text": item.get("text", "")})
            else:
                clean_items.append({"type": item.get("type", "video"), "file_id": item.get("file_id", ""), "caption": item.get("caption", "")})
        clean_prem[cid] = {
            "name": ch["name"],
            "desc": ch.get("desc", ""),
            "plans": ch.get("plans", []),
            "videos": clean_items,
        }
    return {
        "config": {k: v for k, v in BOT_CONFIG.items() if k != "master_token"},
        "sponsor_ads": SPONSOR_ADS,
        "free_videos": clean_free,
        "premium_channels": clean_prem,
        "all_users": list(ALL_USERS),
        "user_names": USER_NAMES,
        "user_bots": USER_BOTS,
        "user_states": USER_STATES,
        "user_subscriptions": USER_SUBSCRIPTIONS,
        "expired_subscriptions": EXPIRED_SUBSCRIPTIONS[-200:],
        "total_approved_amount": TOTAL_APPROVED_AMOUNT,
        "stopped_tokens": list(STOPPED_TOKENS),
        "relay_cache": RELAY_FILE_ID_CACHE,
    }


def apply_loaded_state(data: dict):
    global FREE_VIDEOS, PREMIUM_CHANNELS, USER_BOTS, USER_STATES, USER_SUBSCRIPTIONS, EXPIRED_SUBSCRIPTIONS, TOTAL_APPROVED_AMOUNT, SPONSOR_ADS, STOPPED_TOKENS, ALL_USERS, USER_NAMES, RELAY_FILE_ID_CACHE
    if "config" in data:
        saved_cfg = data["config"]
        saved_cfg["master_token"] = MASTER_TOKEN
        if "premium_enabled" not in saved_cfg:
            saved_cfg["premium_enabled"] = True
        BOT_CONFIG.update(saved_cfg)
    if data.get("sponsor_ads"):
        SPONSOR_ADS = data["sponsor_ads"]
    FREE_VIDEOS = data.get("free_videos", [])
    if data.get("premium_channels"):
        PREMIUM_CHANNELS = data["premium_channels"]
    ALL_USERS = set(int(x) for x in data.get("all_users", []) if str(x).isdigit())
    if isinstance(data.get("user_names"), dict):
        USER_NAMES.update(data["user_names"])
    USER_BOTS = data.get("user_bots", {})
    USER_STATES = data.get("user_states", {})
    USER_SUBSCRIPTIONS = data.get("user_subscriptions", {})
    EXPIRED_SUBSCRIPTIONS = data.get("expired_subscriptions", [])
    TOTAL_APPROVED_AMOUNT = float(data.get("total_approved_amount", 0.0))
    STOPPED_TOKENS = set(data.get("stopped_tokens", []))
    if isinstance(data.get("relay_cache"), dict):
        RELAY_FILE_ID_CACHE.update(data["relay_cache"])


def save_db(sync_cloud: bool = False, immediate: bool = False):
    global CLOUD_SYNC_PENDING
    if sync_cloud:
        if immediate:
            CLOUD_SYNC_PENDING = False
            try:
                loop = asyncio.get_running_loop()
                loop.create_task(sync_state_to_storage_channel())
            except RuntimeError:
                pass
        else:
            CLOUD_SYNC_PENDING = True
            try:
                loop = asyncio.get_running_loop()
                loop.create_task(_debounced_cloud_sync())
            except RuntimeError:
                pass


async def _debounced_cloud_sync():
    global CLOUD_SYNC_PENDING
    await asyncio.sleep(2.0)
    if not CLOUD_SYNC_PENDING:
        return
    CLOUD_SYNC_PENDING = False
    await sync_state_to_storage_channel()


def upload_json_document_sync(token: str, chat_id: int, json_bytes: bytes, caption: str) -> dict:
    boundary = f"----WebKitFormBoundary{random.randint(1000000000, 9999999999)}"
    body_parts = []
    fields = {"chat_id": str(chat_id), "caption": caption, "disable_notification": "true"}
    for k, v in fields.items():
        body_parts.append(f"--{boundary}\r\n".encode("utf-8"))
        body_parts.append(f'Content-Disposition: form-data; name="{k}"\r\n\r\n'.encode("utf-8"))
        body_parts.append(f"{v}\r\n".encode("utf-8"))

    body_parts.append(f"--{boundary}\r\n".encode("utf-8"))
    body_parts.append(
        b'Content-Disposition: form-data; name="document"; filename="multibot_state.json"\r\n'
        b"Content-Type: application/json\r\n\r\n"
    )
    body_parts.append(json_bytes)
    body_parts.append(f"\r\n--{boundary}--\r\n".encode("utf-8"))

    req = urllib.request.Request(
        f"https://api.telegram.org/bot{token}/sendDocument",
        data=b"".join(body_parts),
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=45) as resp:
        return json.loads(resp.read().decode("utf-8"))


async def sync_state_to_storage_channel():
    global CLOUD_STATE_MSG_ID
    ch_id = BOT_CONFIG.get("storage_channel_id")
    if not ch_id:
        return
    try:
        json_bytes = json.dumps(build_serialized_state(), separators=(",", ":")).encode("utf-8")
        res = await asyncio.to_thread(upload_json_document_sync, BOT_CONFIG["master_token"], int(ch_id), json_bytes, "#MASTER_CLOUD_STATE_FILE")
        if res.get("ok"):
            new_mid = res["result"]["message_id"]
            old_mid = CLOUD_STATE_MSG_ID
            CLOUD_STATE_MSG_ID = new_mid
            await tg_async(BOT_CONFIG["master_token"], "pinChatMessage", {"chat_id": int(ch_id), "message_id": new_mid, "disable_notification": True})
            if old_mid and old_mid != new_mid:
                await tg_async(BOT_CONFIG["master_token"], "deleteMessage", {"chat_id": int(ch_id), "message_id": old_mid})
    except Exception as e:
        logger.debug("Cloud document sync error: %s", e)


async def restore_state_from_storage_channel():
    global CLOUD_STATE_MSG_ID
    ch_id = BOT_CONFIG.get("storage_channel_id")
    if not ch_id:
        return
    chat_res = await tg_async(BOT_CONFIG["master_token"], "getChat", {"chat_id": int(ch_id)})
    if not chat_res.get("ok"):
        return
    pinned = chat_res.get("result", {}).get("pinned_message")
    if not pinned:
        return
    CLOUD_STATE_MSG_ID = pinned.get("message_id", 0)
    doc = pinned.get("document")
    if doc and doc.get("file_id"):
        file_info = await tg_async(BOT_CONFIG["master_token"], "getFile", {"file_id": doc["file_id"]})
        if file_info.get("ok"):
            dl_url = f"https://api.telegram.org/file/bot{BOT_CONFIG['master_token']}/{file_info['result']['file_path']}"
            try:
                raw_bytes = await asyncio.to_thread(lambda: urllib.request.urlopen(dl_url, timeout=30).read())
                apply_loaded_state(json.loads(raw_bytes.decode("utf-8")))
                logger.info("CLOUD FILE RESTORE SUCCESS.")
                return
            except Exception as err:
                logger.warning("Failed parsing pinned cloud JSON file: %s", err)
    txt = pinned.get("text", "")
    if txt.startswith("#MASTER_CLOUD_STATE"):
        raw_json = txt.split("\n", 1)[1].strip() if "\n" in txt else ""
        if raw_json:
            try:
                apply_loaded_state(json.loads(raw_json))
            except Exception:
                pass


def find_owner_id_by_bot_token_or_id(token: str = "", bot_id: int = 0) -> int | None:
    for uid_str, bots in USER_BOTS.items():
        for b in bots:
            if (token and b.get("token") == token) or (bot_id and b.get("bot_id") == bot_id):
                return int(uid_str)
    for uid_str, st in USER_STATES.items():
        if (token and st.get("active_personal_token") == token) or (bot_id and st.get("active_personal_bot_id") == bot_id):
            return int(uid_str)
    return None


def find_bot_record_by_id(bot_id: int) -> tuple[int | None, dict | None]:
    for uid_str, bots in USER_BOTS.items():
        for b in bots:
            if int(b.get("bot_id", 0)) == int(bot_id):
                return int(uid_str), b
    return None, None


def cleanup_memory():
    for store in (media_toggle, user_cooldown, cb_cooldown, start_cooldown, GROUP_LAST_MSG, PRIVATE_BOT_MSGS, ADMIN_CHAT_BRIDGE):
        if len(store) > MAX_CACHE_SIZE:
            store.clear()
    if len(PROCESSED_UPDATE_IDS) > 1000:
        PROCESSED_UPDATE_IDS.clear()
    if len(RELAY_FILE_ID_CACHE) > MAX_FILE_ID_CACHE:
        keep = list(RELAY_FILE_ID_CACHE.items())[-400:]
        RELAY_FILE_ID_CACHE.clear()
        RELAY_FILE_ID_CACHE.update(keep)
    if len(PROCESSED_BOT_IDS) > MAX_CACHE_SIZE:
        PROCESSED_BOT_IDS.clear()
    gc.collect()


def get_user_state(user_id: int) -> dict:
    register_user(user_id)
    uid_str = str(user_id)
    if uid_str not in USER_STATES:
        USER_STATES[uid_str] = {
            "has_reward": False,
            "total_free_unlocked": 0,
            "free_watched_idx": 0,
            "pool_cursor": 0,
            "unlocked_groups": [],
            "active_personal_bot_id": 0,
            "active_personal_username": "",
            "active_personal_token": "",
            "active_premium_channel": "",
        }
    st = USER_STATES[uid_str]
    if "total_free_unlocked" not in st:
        st["total_free_unlocked"] = st.pop("free_quota", 0)
    if "free_watched_idx" not in st:
        st["free_watched_idx"] = st.pop("free_idx", 0)
    if "pool_cursor" not in st:
        st["pool_cursor"] = st["free_watched_idx"]
    if "unlocked_groups" not in st:
        st["unlocked_groups"] = []
    return st


def get_active_user_subscriptions(user_id: int) -> dict:
    uid_str = str(user_id)
    subs = USER_SUBSCRIPTIONS.get(uid_str, {})
    now = time.time()
    return {cid: info for cid, info in subs.items() if info.get("expires_at", 0) > now and cid in PREMIUM_CHANNELS}


def generate_suggested_bot_identity(first_name: str):
    clean_base = re.sub(r"[^a-zA-Z0-9]", "", (first_name or "user")).lower()[:10]
    if not clean_base or not clean_base[0].isalpha():
        clean_base = "user" + clean_base
    return f"{first_name if (first_name and first_name.strip() not in ('.', '')) else 'VIP'} Special", f"{clean_base}{random.randint(10000000, 99999999)}bot"


def parse_plans_text(raw_text: str) -> list[dict]:
    parsed = []
    for line in raw_text.splitlines():
        line = line.strip()
        if not line or "|" not in line:
            continue
        parts = [p.strip() for p in line.split("|")]
        if len(parts) < 3:
            continue
        label = parts[0]
        day_match = re.search(r"\d+", parts[1])
        days = int(day_match.group()) if day_match else 30
        price = parts[2]
        if label and price:
            parsed.append({"label": label, "days": max(1, days), "price": price})
    return parsed


# =========================================================
# DIRECT TELEGRAM BOT API ENGINE
# =========================================================
def tg_call(token: str, method: str, payload: dict = None, timeout: int = 25) -> dict:
    url = f"https://api.telegram.org/bot{token}/{method}"
    try:
        data = json.dumps(payload or {}).encode("utf-8")
        req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json"}, method="POST")
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as http_err:
        err_body = http_err.read().decode("utf-8", errors="ignore")
        try:
            parsed = json.loads(err_body)
            parsed["http_status"] = http_err.code
            return parsed
        except Exception:
            return {"ok": False, "error_code": http_err.code, "description": err_body}
    except Exception as err:
        if "timed out" not in str(err).lower():
            logger.debug("TG API %s error: %s", method, err)
        return {"ok": False, "description": str(err)}


async def tg_async(token: str, method: str, payload: dict = None, timeout: int = 25) -> dict:
    return await asyncio.to_thread(tg_call, token, method, payload, timeout)


async def get_cached_bot_id(token: str) -> int:
    cached = BOT_ID_CACHE.get(token)
    if cached:
        return cached["id"]
    me = await tg_async(token, "getMe")
    if me.get("ok"):
        BOT_ID_CACHE[token] = {"id": me["result"]["id"], "username": me["result"]["username"]}
        return me["result"]["id"]
    return 0


def relay_video_via_personal_bot_sync(
    master_token: str,
    personal_token: str,
    master_file_id: str,
    chat_id: int,
    caption: str,
    reply_markup: dict,
    protect_content: bool = False,
) -> dict:
    video_bytes = body_parts = multipart_body = None
    try:
        file_info = tg_call(master_token, "getFile", {"file_id": master_file_id}, timeout=20)
        if not file_info.get("ok"):
            return file_info
        download_url = f"https://api.telegram.org/file/bot{master_token}/{file_info['result']['file_path']}"
        with urllib.request.urlopen(download_url, timeout=45) as dl_resp:
            video_bytes = dl_resp.read()

        boundary = f"----WebKitFormBoundary{random.randint(1000000000, 9999999999)}"
        body_parts = []
        fields = {
            "chat_id": str(chat_id),
            "caption": caption,
            "parse_mode": "HTML",
            "supports_streaming": "true",
            "protect_content": "true" if protect_content else "false",
            "reply_markup": json.dumps(reply_markup),
        }
        for k, v in fields.items():
            body_parts.append(f"--{boundary}\r\nContent-Disposition: form-data; name=\"{k}\"\r\n\r\n{v}\r\n".encode("utf-8"))
        body_parts.append(f"--{boundary}\r\nContent-Disposition: form-data; name=\"video\"; filename=\"video.mp4\"\r\nContent-Type: video/mp4\r\n\r\n".encode("utf-8"))
        body_parts.append(video_bytes)
        body_parts.append(f"\r\n--{boundary}--\r\n".encode("utf-8"))
        multipart_body = b"".join(body_parts)
        del video_bytes, body_parts

        req = urllib.request.Request(
            f"https://api.telegram.org/bot{personal_token}/sendVideo",
            data=multipart_body,
            headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=60) as up_resp:
            return json.loads(up_resp.read().decode("utf-8"))
    except Exception as err:
        return {"ok": False, "description": str(err)}
    finally:
        del video_bytes, body_parts, multipart_body
        gc.collect()


def is_token_revoked_or_deleted(api_res: dict) -> bool:
    if api_res.get("ok"):
        return False
    code = api_res.get("error_code") or api_res.get("http_status")
    desc = (api_res.get("description") or "").lower()
    return code in (401, 404) or "unauthorized" in desc or "not found" in desc


# =========================================================
# PERSISTENT BOTTOM MENU ANCHORS & CLEANUP HELPERS
# =========================================================
def register_bot_in_group(chat_id: int, bot_id: int, is_personal: bool):
    members = GROUP_BOT_MEMBERS.setdefault(chat_id, [])
    if bot_id in members:
        members.remove(bot_id)
    members.insert(0, bot_id) if is_personal else members.append(bot_id)


def unregister_bot_from_group(chat_id: int, bot_id: int):
    members = GROUP_BOT_MEMBERS.get(chat_id, [])
    if bot_id in members:
        members.remove(bot_id)
    if not members:
        GROUP_BOT_MEMBERS.pop(chat_id, None)


def is_bot_designated_group_responder(chat_id: int, bot_id: int, is_personal: bool) -> bool:
    members = GROUP_BOT_MEMBERS.get(chat_id)
    if not members:
        register_bot_in_group(chat_id, bot_id, is_personal)
        return True
    if is_personal and members[0] == MASTER_BOT_ID and bot_id != MASTER_BOT_ID:
        register_bot_in_group(chat_id, bot_id, is_personal=True)
        return True
    return members[0] == bot_id


async def track_private_msg(bot_id: int, chat_id: int, message_id: int):
    lst = PRIVATE_BOT_MSGS.setdefault(f"{bot_id}:{chat_id}", [])
    lst.append(message_id)
    if len(lst) > 30:
        del lst[:-20]


async def clear_previous_private_msgs(token: str, bot_id: int, chat_id: int, user_msg_id: int = 0):
    if user_msg_id:
        asyncio.create_task(tg_async(token, "deleteMessage", {"chat_id": chat_id, "message_id": user_msg_id}))
    key = f"{bot_id}:{chat_id}"
    anchor_id = PERSISTENT_MENU_ANCHORS.get(key)
    for mid in PRIVATE_BOT_MSGS.pop(key, []):
        if anchor_id and mid == anchor_id:
            continue
        asyncio.create_task(tg_async(token, "deleteMessage", {"chat_id": chat_id, "message_id": mid}))


async def clear_previous_admin_msgs(token: str, keep_msg_id: int = 0):
    for mid in list(ADMIN_PANEL_MSGS):
        if keep_msg_id and mid == keep_msg_id:
            continue
        await tg_async(token, "deleteMessage", {"chat_id": ADMIN_ID, "message_id": mid})
    ADMIN_PANEL_MSGS.clear()
    if keep_msg_id:
        ADMIN_PANEL_MSGS.append(keep_msg_id)


async def send_clean_admin_card(token: str, chat_id: int, text: str, reply_markup: dict = None):
    await clear_previous_admin_msgs(token)
    payload = {"chat_id": chat_id, "text": text, "parse_mode": "HTML"}
    if reply_markup:
        payload["reply_markup"] = reply_markup
    res = await tg_async(token, "sendMessage", payload)
    if res.get("ok"):
        ADMIN_PANEL_MSGS.append(res["result"]["message_id"])
    return res


def build_master_bottom_keyboard(user_id: int) -> dict:
    st = get_user_state(user_id)
    all_buttons = []
    if st.get("total_free_unlocked", 0) > 0:
        all_buttons.append({"text": "🎁 My Reward"})
    for cid in get_active_user_subscriptions(user_id):
        all_buttons.append({"text": f"💎 {PREMIUM_CHANNELS.get(cid, {}).get('name', cid)}"})
    if BOT_CONFIG.get("premium_enabled", True):
        all_buttons.append({"text": "💎 Premium"})
    all_buttons.append({"text": "📋 My Plan"})
    return {"keyboard": [all_buttons[i:i + 2] for i in range(0, len(all_buttons), 2)], "resize_keyboard": True, "is_persistent": True}


def build_personal_bot_bottom_keyboard(user_id: int) -> dict:
    all_buttons = [{"text": "🎁 My Reward"}]
    for cid in get_active_user_subscriptions(user_id):
        all_buttons.append({"text": f"💎 {PREMIUM_CHANNELS.get(cid, {}).get('name', cid)}"})
    if BOT_CONFIG.get("premium_enabled", True):
        all_buttons.append({"text": "💎 Premium"})
    all_buttons.append({"text": "📋 My Plan"})
    return {"keyboard": [all_buttons[i:i + 2] for i in range(0, len(all_buttons), 2)], "resize_keyboard": True, "is_persistent": True}


async def ensure_persistent_master_bottom_menu(user_id: int, force_refresh: bool = False):
    if not MASTER_BOT_ID:
        return
    key = f"{MASTER_BOT_ID}:{user_id}"
    existing_anchor = PERSISTENT_MENU_ANCHORS.get(key)
    if existing_anchor and not force_refresh:
        return
    if existing_anchor:
        await tg_async(BOT_CONFIG["master_token"], "deleteMessage", {"chat_id": user_id, "message_id": existing_anchor})
    res = await tg_async(BOT_CONFIG["master_token"], "sendMessage", {"chat_id": user_id, "text": "⚡ <b>Quick Menu Ready</b>", "parse_mode": "HTML", "reply_markup": build_master_bottom_keyboard(user_id)})
    if res.get("ok"):
        PERSISTENT_MENU_ANCHORS[key] = res["result"]["message_id"]


async def ensure_persistent_personal_bottom_menu(token: str, bot_id: int, owner_id: int, force_refresh: bool = False):
    key = f"{bot_id}:{owner_id}"
    existing_anchor = PERSISTENT_MENU_ANCHORS.get(key)
    if existing_anchor and not force_refresh:
        return
    if existing_anchor:
        await tg_async(token, "deleteMessage", {"chat_id": owner_id, "message_id": existing_anchor})
    res = await tg_async(token, "sendMessage", {"chat_id": owner_id, "text": "👑 <b>Personal VIP Control Menu Active</b>", "parse_mode": "HTML", "reply_markup": build_personal_bot_bottom_keyboard(owner_id)})
    if res.get("ok"):
        PERSISTENT_MENU_ANCHORS[key] = res["result"]["message_id"]


async def refresh_all_personal_bottom_menus():
    for uid_str, bots in list(USER_BOTS.items()):
        for b in bots:
            tok, bid = b.get("token"), b.get("bot_id", 0)
            if tok and tok in RUNNING_TOKENS and tok not in STOPPED_TOKENS and bid:
                asyncio.create_task(ensure_persistent_personal_bottom_menu(tok, bid, int(uid_str), force_refresh=True))


async def clear_user_premium_videos(user_id: int):
    for item in ACTIVE_PREMIUM_MSGS.pop(str(user_id), []):
        asyncio.create_task(tg_async(item["bot_token"], "deleteMessage", {"chat_id": item["chat_id"], "message_id": item["message_id"]}))


# =========================================================
# USER-UPLOADED FREE VIDEO CONTRIBUTION (DUPLICATE BLOCK + +1 UNLOCK)
# =========================================================
async def handle_user_free_video_upload(token: str, bot_id: int, bot_username: str, msg: dict) -> bool:
    vid = msg.get("video")
    if not vid:
        return False
    sender = msg.get("from", {})
    uid, chat_id, msg_id = sender.get("id", 0), msg.get("chat", {}).get("id"), msg.get("message_id", 0)
    register_user(uid, sender.get("first_name", ""))
    if not uid or not chat_id or uid == ADMIN_ID:
        return False

    unique_id = vid.get("file_unique_id", "")
    if unique_id and any(v.get("unique_id") == unique_id for v in FREE_VIDEOS):
        await tg_async(token, "deleteMessage", {"chat_id": chat_id, "message_id": msg_id})
        r = await tg_async(token, "sendMessage", {"chat_id": chat_id, "text": "⚠️ <b>Duplicate video deleted!</b>", "parse_mode": "HTML"})
        if r.get("ok"):
            await track_private_msg(bot_id, chat_id, r["result"]["message_id"])
        return True

    ch_id = BOT_CONFIG.get("storage_channel_id")
    if ch_id and token == BOT_CONFIG["master_token"]:
        asyncio.create_task(tg_async(token, "copyMessage", {"chat_id": int(ch_id), "from_chat_id": chat_id, "message_id": msg_id}))

    FREE_VIDEOS.append({"type": "video", "file_id": vid["file_id"], "unique_id": unique_id, "uploader_id": uid, "caption": msg.get("caption") or ""})
    st = get_user_state(uid)
    st["has_reward"] = True
    st["total_free_unlocked"] = st.get("total_free_unlocked", 0) + 1
    save_db(sync_cloud=True, immediate=True)

    if token == BOT_CONFIG["master_token"]:
        await ensure_persistent_master_bottom_menu(uid, force_refresh=True)

    ack_res = await tg_async(
        token,
        "sendMessage",
        {
            "chat_id": chat_id,
            "text": f"✅ <b>Video Added to Free Collection!</b>\n🎁 <b>+1 Free Reward Unlocked!</b> (Total: <code>{st['total_free_unlocked']}</code>)",
            "parse_mode": "HTML",
            "reply_markup": {"inline_keyboard": [[{"text": "▶️ PLAY VIDEOS", "callback_data": "play_free_videos"}], [{"text": "🔙 Back", "callback_data": "back_to_main_reward"}]]},
        },
    )
    if ack_res.get("ok"):
        await track_private_msg(bot_id, chat_id, ack_res["result"]["message_id"])
    return True


# =========================================================
# TWO-WAY LIVE SUPPORT CHAT BRIDGE
# =========================================================
async def forward_user_chat_to_admin(via_token: str, via_bot_username: str, is_personal: bool, msg: dict):
    sender = msg.get("from", {})
    uid = sender.get("id", 0)
    if not uid or uid == ADMIN_ID:
        return
    user_name = sender.get("first_name", "User")
    register_user(uid, user_name)
    header = (
        f"📩 <b>NEW USER MESSAGE</b>\n👤 <b>From:</b> {format_user_label(uid, user_name)}\n🤖 <b>Via:</b> @{via_bot_username}\n"
        f"━━━━━━━━━━━━━━━━━━━━\n{msg.get('text') or msg.get('caption') or '[Media Attached]'}"
    )
    reply_kb = {"inline_keyboard": [[{"text": f"💬 Reply to {user_name}", "callback_data": f"adm_chat_reply:{uid}:{via_bot_username}"}]]}
    sent_admin_msg = await tg_async(BOT_CONFIG["master_token"], "sendMessage", {"chat_id": ADMIN_ID, "text": header, "parse_mode": "HTML", "reply_markup": reply_kb})
    if sent_admin_msg and sent_admin_msg.get("ok"):
        ADMIN_CHAT_BRIDGE[sent_admin_msg["result"]["message_id"]] = {"target_user_id": uid, "via_token": via_token, "via_bot_username": via_bot_username, "user_name": user_name}


async def deliver_admin_reply_to_user(target_info: dict, admin_msg: dict) -> bool:
    text_reply = (admin_msg.get("text") or admin_msg.get("caption") or "").strip()
    if not text_reply:
        return False
    res = await tg_async(target_info["via_token"], "sendMessage", {"chat_id": target_info["target_user_id"], "text": f"💬 <b>Admin Support:</b>\n\n{text_reply}", "parse_mode": "HTML"})
    if res and res.get("ok"):
        await tg_async(BOT_CONFIG["master_token"], "sendMessage", {"chat_id": ADMIN_ID, "text": f"✅ <b>Reply delivered to {target_info['user_name']}</b>!", "parse_mode": "HTML"})
        return True
    return False


# =========================================================
# TARGETED BROADCAST ENGINE (ALL / FREE / PREMIUM)
# =========================================================
async def execute_broadcast(admin_token: str, admin_chat_id: int, msg: dict, target_group: str = "all"):
    if target_group == "free":
        users, label = get_free_only_user_ids(), "FREE USERS"
    elif target_group == "premium":
        users, label = get_active_premium_user_ids(), "PREMIUM USERS"
    else:
        users, label = get_all_known_user_ids(), "ALL USERS"

    if not users:
        await send_clean_admin_card(admin_token, admin_chat_id, f"📭 <b>No {label} found to broadcast!</b>", {"inline_keyboard": [[{"text": "🔙 Back", "callback_data": "adm:broadcast_menu"}]]})
        return

    status_res = await send_clean_admin_card(admin_token, admin_chat_id, f"📢 <b>Broadcasting to {len(users)} {label}...</b>")
    status_mid = status_res["result"]["message_id"] if status_res and status_res.get("ok") else 0
    sent = failed = 0
    text_body, caption_body = msg.get("text") or "", msg.get("caption") or ""
    photo_list, vid = msg.get("photo"), msg.get("video")

    for uid in users:
        res = None
        if photo_list:
            res = await tg_async(BOT_CONFIG["master_token"], "sendPhoto", {"chat_id": uid, "photo": photo_list[-1]["file_id"], "caption": caption_body, "parse_mode": "HTML"})
        elif vid:
            res = await tg_async(BOT_CONFIG["master_token"], "sendVideo", {"chat_id": uid, "video": vid["file_id"], "caption": caption_body, "parse_mode": "HTML"})
        elif text_body:
            res = await tg_async(BOT_CONFIG["master_token"], "sendMessage", {"chat_id": uid, "text": text_body, "parse_mode": "HTML"})
        if res and res.get("ok"):
            sent += 1
        else:
            failed += 1
        await asyncio.sleep(0.08)

    report = f"✅ <b>BROADCAST COMPLETED ({label})</b>\n\n👥 Total: <code>{len(users)}</code> | 📨 Sent: <code>{sent}</code> | ⚠️ Failed: <code>{failed}</code>"
    back_kb = {"inline_keyboard": [[{"text": "🔙 Back to Broadcast", "callback_data": "adm:broadcast_menu"}]]}
    if status_mid:
        await tg_async(admin_token, "editMessageText", {"chat_id": admin_chat_id, "message_id": status_mid, "text": report, "parse_mode": "HTML", "reply_markup": back_kb})
    else:
        await send_clean_admin_card(admin_token, admin_chat_id, report, back_kb)


# =========================================================
# REAL-TIME PERSONAL BOT LIFECYCLE & EXPIRY WATCHDOG
# =========================================================
async def handle_personal_bot_deleted(owner_id: int, deleted_token: str, deleted_username: str = "", notify_user: bool = True):
    uid_str = str(owner_id)
    RUNNING_TOKENS.discard(deleted_token)
    BOT_ID_CACHE.pop(deleted_token, None)
    if uid_str in USER_BOTS:
        USER_BOTS[uid_str] = [b for b in USER_BOTS[uid_str] if b.get("token") != deleted_token]
        if not USER_BOTS[uid_str]:
            USER_BOTS.pop(uid_str, None)
    st = get_user_state(owner_id)
    if st.get("active_personal_token") == deleted_token or not USER_BOTS.get(uid_str):
        st["has_reward"] = False
        st["active_personal_bot_id"] = 0
        st["active_personal_username"] = ""
        st["active_personal_token"] = ""
    save_db(sync_cloud=True, immediate=True)


async def fetch_managed_bot_token_by_bot_id(master_token: str, managed_bot_id: int) -> tuple[str, dict]:
    if not managed_bot_id:
        return "", {}
    res = await tg_async(master_token, "getManagedBotToken", {"user_id": int(managed_bot_id)})
    if res.get("ok") and res.get("result"):
        raw_res = res["result"]
        candidate_token = raw_res if isinstance(raw_res, str) else raw_res.get("token", "")
        if candidate_token and candidate_token != master_token:
            me = await tg_async(candidate_token, "getMe")
            if me.get("ok") and me["result"]["id"] != MASTER_BOT_ID:
                BOT_ID_CACHE[candidate_token] = {"id": me["result"]["id"], "username": me["result"]["username"]}
                return candidate_token, me["result"]
    return "", {}


async def ensure_user_existing_personal_bot(user_id: int, notify_if_deleted: bool = True) -> dict | None:
    uid_str = str(user_id)
    valid_bots = [b for b in USER_BOTS.get(uid_str, []) if b.get("token") and b["token"] != BOT_CONFIG["master_token"]]
    USER_BOTS[uid_str] = valid_bots
    if valid_bots:
        latest = valid_bots[-1]
        if latest["token"] in STOPPED_TOKENS or latest["token"] in RUNNING_TOKENS:
            return latest
        me_check = await tg_async(latest["token"], "getMe")
        if is_token_revoked_or_deleted(me_check):
            await handle_personal_bot_deleted(user_id, latest["token"], latest.get("username", ""), notify_user=notify_if_deleted)
            return None
        asyncio.create_task(bot_polling_worker(latest["token"], owner_id=user_id, bot_username=latest["username"], is_personal=True, drop_old=False))
        return latest
    return None


async def subscription_expiry_watchdog():
    while True:
        try:
            now = time.time()
            changed = False
            for uid_str, subs in list(USER_SUBSCRIPTIONS.items()):
                expired_cids = [cid for cid, info in subs.items() if info.get("expires_at", 0) <= now]
                if expired_cids:
                    changed = True
                    for cid in expired_cids:
                        info = subs.pop(cid)
                        EXPIRED_SUBSCRIPTIONS.append({
                            "user_id": int(uid_str),
                            "user_name": get_user_display_name(int(uid_str), info.get("user_name", "")),
                            "channel_id": cid,
                            "plan_label": info.get("plan_label", "VIP"),
                            "price": info.get("price", "Paid"),
                            "activated_at": info.get("activated_at", 0),
                            "expires_at": info.get("expires_at", now),
                        })
                        await clear_user_premium_videos(int(uid_str))
                        await ensure_persistent_master_bottom_menu(int(uid_str), force_refresh=True)
                if not subs:
                    USER_SUBSCRIPTIONS.pop(uid_str, None)
            if changed:
                save_db(sync_cloud=True, immediate=True)
            cleanup_memory()
        except Exception:
            pass
        await asyncio.sleep(60)


async def send_managed_bot_prompt(token: str, chat_id: int, user_first_name: str, skip_existing_check: bool = False):
    if not skip_existing_check:
        existing = await ensure_user_existing_personal_bot(chat_id, notify_if_deleted=False)
        if existing:
            await send_master_reward_card(chat_id, user_first_name, existing["username"])
            return
    display_name, suggested_username = generate_suggested_bot_identity(user_first_name)
    btn_label = "🤖 Create Personal Bot & Unlock"
    res = await tg_async(
        token,
        "sendMessage",
        {
            "chat_id": chat_id,
            "text": f"🤖 <b>Create Your Personal Bot & Unlock Rewards!</b>\n\n👇 Tap <b>'{btn_label}'</b> below and press <b>Create</b>!\n✨ Username: <code>@{suggested_username}</code>",
            "parse_mode": "HTML",
            "reply_markup": {"keyboard": [[{"text": btn_label, "request_managed_bot": {"request_id": random.randint(100000, 999999999), "suggested_name": display_name, "suggested_username": suggested_username}}]], "resize_keyboard": True, "one_time_keyboard": True},
        },
    )
    if res.get("ok"):
        await track_private_msg(MASTER_BOT_ID, chat_id, res["result"]["message_id"])


# =========================================================
# ADSTERRA MINI APP
# =========================================================
web_app = Flask(__name__)

ADSTERRA_MINI_APP_HTML = """
<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0, maximum-scale=1.0, user-scalable=no">
    <title>Watch & Unlock Rewards</title>
    <script src="https://telegram.org/js/telegram-web-app.js"></script>
    <style>
        :root { --bg: #070b14; --card: rgba(19, 27, 46, 0.92); --text: #f8fafc; --muted: #94a3b8; }
        * { box-sizing: border-box; margin: 0; padding: 0; font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif; }
        body { background: radial-gradient(circle at top, #18223d 0%, var(--bg) 60%); color: var(--text); min-height: 100vh; padding-top: 84px; padding-bottom: 50px; }
        .sticky-bar { position: fixed; top: 0; left: 0; right: 0; z-index: 9999; background: rgba(10, 15, 29, 0.95); backdrop-filter: blur(18px); border-bottom: 1px solid rgba(56, 189, 248, 0.35); padding: 10px 14px; display: flex; align-items: center; justify-content: space-between; gap: 10px; }
        .top-play-btn { border: none; cursor: pointer; font-weight: 800; font-size: 12.5px; padding: 9px 14px; border-radius: 999px; color: #fff; background: linear-gradient(135deg, #10b981, #059669); }
        .feed { max-width: 480px; margin: 0 auto; padding: 12px; display: flex; flex-direction: column; gap: 16px; }
        .ad-card { background: var(--card); border: 1px solid rgba(255,255,255,0.09); border-radius: 20px; overflow: hidden; }
        .ad-header { padding: 10px 14px; font-size: 11.5px; font-weight: 700; display: flex; justify-content: space-between; }
        .ad-frame { width: 100%; height: 250px; border: none; background: #0d1323; }
        .btn-row { display: grid; grid-template-columns: 1fr 1fr; gap: 1px; }
        .ad-btn { width: 100%; border: none; cursor: pointer; background: linear-gradient(135deg, #4f46e5, #7c3aed); color: #fff; padding: 12px 8px; font-size: 12px; font-weight: 800; }
        .share-btn { background: linear-gradient(135deg, #0284c7, #0ea5e9); }
    </style>
</head>
<body>
    <div class="sticky-bar">
        <div><div style="font-size:13px;font-weight:800;">🎬 Watch & Unlock</div><div style="font-size:11px;color:#94a3b8;">Total: <b id="unlockedCounter">{{ current_total }}</b></div></div>
        <button type="button" class="top-play-btn" onclick="playNowAndClose()">▶️ <span id="topCount">{{ current_total }}</span> • Play Now</button>
    </div>
    <div class="feed" id="adFeed"></div>
    <script>
        const tg = window.Telegram && window.Telegram.WebApp ? window.Telegram.WebApp : null;
        if (tg) { tg.ready(); tg.expand(); }
        const sponsors = {{ sponsors_json | safe }};
        const shareUrl = "{{ share_url }}";
        const uid = "{{ uid }}", botType = "{{ bot_type }}", botUsername = "{{ bot_username }}";
        let renderedCount = 0;
        const feed = document.getElementById("adFeed");
        async function claim(bonus) {
            const r = await fetch("/api/verify-ad", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ uid, bonus }) });
            const d = await r.json();
            if (d && typeof d.total_unlocked === "number") { document.getElementById("unlockedCounter").innerText = d.total_unlocked; document.getElementById("topCount").innerText = d.total_unlocked; }
        }
        function addBatch(n) {
            for (let i = 0; i < n; i++) {
                renderedCount++;
                const sp = sponsors[(renderedCount - 1) % sponsors.length];
                const card = document.createElement("div");
                card.className = "ad-card";
                card.innerHTML = `<div class="ad-header"><span>${sp.title} (#${renderedCount})</span><span>+${sp.reward} VIDEOS</span></div><iframe class="ad-frame" src="/ad-slot?idx=${renderedCount}" loading="lazy"></iframe>`;
                const row = document.createElement("div");
                row.className = "btn-row";
                const b1 = document.createElement("button"); b1.className = "ad-btn"; b1.innerText = `▶️ Play (+${sp.reward})`; b1.onclick = () => { if (tg) tg.openLink(sp.url); setTimeout(() => claim(sp.reward), 5000); };
                const b2 = document.createElement("button"); b2.className = "ad-btn share-btn"; b2.innerText = "📤 Share (+5)"; b2.onclick = () => { if (tg) tg.openTelegramLink(shareUrl); claim(5); };
                row.appendChild(b1); row.appendChild(b2); card.appendChild(row); feed.appendChild(card);
            }
        }
        addBatch(Math.max(10, sponsors.length));
        async function playNowAndClose() {
            await fetch("/api/play-unlocked", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ uid, bot_type: botType, bot_username: botUsername }) });
            if (tg) tg.close();
        }
    </script>
</body>
</html>
"""

MAIN_EVENT_LOOP = None


@web_app.route("/")
def home():
    return f"Ningthibi Leikol Multi-Bot Engine Active! Bots: {len(RUNNING_TOKENS)}"


@web_app.route("/ad-slot")
def ad_slot_page():
    banner = (BOT_CONFIG.get("adsterra_banner_code") or "").strip()
    if banner:
        return banner
    return f"<body style='background:#0f172a;color:#38bdf8;font-family:sans-serif;display:flex;align-items:center;justify-content:center;height:100vh;margin:0;'><a style='color:#fff;background:#4f46e5;padding:10px 18px;border-radius:99px;text-decoration:none;' href='{BOT_CONFIG.get('adsterra_direct_link')}' target='_blank'>⚡ View Adsterra Offer</a></body>"


@web_app.route("/ads")
def ads_mini_app():
    uid = request.args.get("uid", "")
    bot_type = request.args.get("bot_type", "master")
    bot_username = request.args.get("bot_username", MASTER_BOT_USERNAME)
    current_total = get_user_state(int(uid)).get("total_free_unlocked", 0) if uid.isdigit() else 0
    return render_template_string(
        ADSTERRA_MINI_APP_HTML,
        sponsors_json=json.dumps(list(SPONSOR_ADS) or [{"title": "Sponsor", "url": BOT_CONFIG.get("adsterra_direct_link"), "reward": 5}]),
        share_url=get_manipuri_share_url(bot_username if bot_type == "personal" else MASTER_BOT_USERNAME),
        uid=uid, bot_type=bot_type, bot_username=bot_username, current_total=current_total,
    )


@web_app.route("/api/verify-ad", methods=["POST"])
def api_verify_ad():
    data = request.get_json(silent=True) or {}
    uid_str = str(data.get("uid", ""))
    if not uid_str.isdigit():
        return jsonify({"ok": False}), 400
    uid = int(uid_str)
    st = get_user_state(uid)
    st["has_reward"] = True
    st["total_free_unlocked"] = st.get("total_free_unlocked", 0) + max(1, int(data.get("bonus", 5)))
    if MAIN_EVENT_LOOP:
        asyncio.run_coroutine_threadsafe(ensure_persistent_master_bottom_menu(uid, force_refresh=True), MAIN_EVENT_LOOP)
    save_db(sync_cloud=True, immediate=True)
    return jsonify({"ok": True, "total_unlocked": st["total_free_unlocked"]})


@web_app.route("/api/play-unlocked", methods=["POST"])
def api_play_unlocked():
    data = request.get_json(silent=True) or {}
    uid_str = str(data.get("uid", ""))
    if uid_str.isdigit() and MAIN_EVENT_LOOP:
        asyncio.run_coroutine_threadsafe(send_unlocked_rewards_from_miniapp(int(uid_str), data.get("bot_type", "master"), data.get("bot_username", MASTER_BOT_USERNAME)), MAIN_EVENT_LOOP)
    return jsonify({"ok": True})


async def send_unlocked_rewards_from_miniapp(user_id: int, bot_type: str, bot_username: str):
    target_token, target_username = BOT_CONFIG["master_token"], MASTER_BOT_USERNAME
    if bot_type == "personal":
        for b_list in USER_BOTS.values():
            for b in b_list:
                if b.get("username", "").lower() == str(bot_username).lower():
                    target_token, target_username = b["token"], b["username"]
                    break
    bot_id = await get_cached_bot_id(target_token)
    await clear_previous_private_msgs(target_token, bot_id, user_id)
    await deliver_free_reward_videos(target_token, user_id, target_username, restart_from_zero=False)


def run_web():
    web_app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 8080)))


# =========================================================
# BUTTON, KEYBOARD & URL BUILDERS
# =========================================================
def get_android_app_url() -> str:
    return BOT_CONFIG.get("apk_url") or "https://appteka.store/app/0bar348335"


def get_ads_mini_app_url(user_id: int, bot_username: str, is_personal: bool) -> str:
    if RENDER_APP_URL:
        return f"{RENDER_APP_URL}/ads?uid={user_id}&bot_type={'personal' if is_personal else 'master'}&bot_username={bot_username}"
    return BOT_CONFIG.get("adsterra_direct_link") or "https://www.profitablecpmrate.com/"


def get_manipuri_share_url(bot_username: str) -> str:
    target_link = f"https://t.me/{bot_username}?start=unlock"
    return f"https://t.me/share/url?url={urllib.parse.quote(target_link, safe='')}&text={urllib.parse.quote('New Viral Videos Group yengfm join twjillo', safe='')}"


def build_two_unlock_row(user_id: int, bot_username: str, is_personal: bool, is_private: bool = True) -> list:
    row = []
    if BOT_CONFIG.get("ads_enabled", True):
        if is_private and RENDER_APP_URL:
            row.append({"text": "🎬 Watch & Unlock", "web_app": {"url": get_ads_mini_app_url(user_id, bot_username, is_personal)}})
        else:
            row.append({"text": "🎬 Watch & Unlock", "url": f"https://t.me/{MASTER_BOT_USERNAME}?start=ads"})
    row.append({"text": "🔓 Share & Unlock", "url": f"https://t.me/{bot_username if is_personal else MASTER_BOT_USERNAME}?startgroup=unlock"})
    return row


def build_main_keyboard(bot_username: str, is_private: bool = True, user_id: int = 0, is_personal: bool = False, owner_id: int = 0) -> dict:
    if is_personal and is_private and user_id == owner_id:
        rows = [[{"text": "📋 My Plan", "callback_data": "my_plan_invoice"}, {"text": "▶️ PLAY VIDEOS", "callback_data": "play_free_videos"}], build_two_unlock_row(user_id, bot_username, True, True)]
        if BOT_CONFIG.get("premium_enabled", True):
            rows.append([{"text": "💎 Premium", "callback_data": "open_premium_store"}])
        return {"inline_keyboard": rows}
    btn1 = {"text": BOT_CONFIG["btn1_name"], "web_app": {"url": BOT_CONFIG["btn1_url"]}} if is_private else {"text": BOT_CONFIG["btn1_name"], "url": BOT_CONFIG["btn1_url"]}
    rows = [[btn1, {"text": BOT_CONFIG["btn2_name"], "url": get_android_app_url()}], build_two_unlock_row(user_id, bot_username, False, is_private)]
    if BOT_CONFIG.get("premium_enabled", True):
        rows.append([{"text": "💎 Premium", "callback_data": "open_premium_store"}] if is_private else [{"text": "💎 Premium", "url": f"https://t.me/{MASTER_BOT_USERNAME}?start=premium"}])
    return {"inline_keyboard": rows}


def build_free_video_card_keyboard(user_id: int, bot_username: str, has_more_free: bool = True, is_personal: bool = True) -> dict:
    rows = [[{"text": "🌐 iOS WebApp", "web_app": {"url": "https://manipurikhudolcom.blogspot.com"}}, {"text": "📲 Android App", "url": get_android_app_url()}]]
    if has_more_free:
        r2 = [{"text": "⏭ Next Video", "callback_data": "next_free_videos"}]
        if BOT_CONFIG.get("premium_enabled", True):
            r2.append({"text": "💎 Premium", "callback_data": "open_premium_store"})
        rows.append(r2)
    else:
        rows.append(build_two_unlock_row(user_id, bot_username, is_personal, True))
        if BOT_CONFIG.get("premium_enabled", True):
            rows.append([{"text": "💎 Premium", "callback_data": "open_premium_store"}])
    rows.append([{"text": "🔙 Back", "callback_data": "back_to_main_reward"}])
    return {"inline_keyboard": rows}


def build_premium_video_keyboard(channel_id: str, bot_username: str, user_id: int, has_more: bool = True, is_personal: bool = True) -> dict:
    next_btn = {"text": "⏭ Next Video", "callback_data": f"prem_next:{channel_id}"} if has_more else {"text": "🔄 Watch Again", "callback_data": f"prem_restart:{channel_id}"}
    share_btn = {"text": "📤 Share", "url": get_manipuri_share_url(bot_username if is_personal else MASTER_BOT_USERNAME)}
    return {"inline_keyboard": [[next_btn, share_btn], [{"text": "🔙 Back", "callback_data": "back_to_main_reward"}]]}


async def send_master_reward_card(chat_id: int, first_name: str, p_username: str, user_msg_id_to_delete: int = 0):
    await clear_previous_private_msgs(BOT_CONFIG["master_token"], MASTER_BOT_ID, chat_id, user_msg_id=user_msg_id_to_delete)
    await ensure_persistent_master_bottom_menu(chat_id, force_refresh=True)
    st = get_user_state(chat_id)
    rows = [[{"text": "🔓 Join Unlock", "url": BOT_CONFIG["unlock_url"]}, {"text": "🔓 Unlock Access", "url": f"https://t.me/{p_username}?start=unlocked"}], build_two_unlock_row(chat_id, p_username, True, True)]
    if BOT_CONFIG.get("premium_enabled", True):
        rows.append([{"text": "💎 Premium", "callback_data": "open_premium_store"}])
    r1 = await tg_async(BOT_CONFIG["master_token"], "sendMessage", {"chat_id": chat_id, "text": f"🎉 <b>Successfully Unlocked Rewards, {first_name}!</b>\n\n✅ @{p_username}\n🎁 <b>Unlocked:</b> <b>{st.get('total_free_unlocked', 5)} Videos</b>", "parse_mode": "HTML", "reply_markup": {"inline_keyboard": rows}})
    if r1.get("ok"):
        await track_private_msg(MASTER_BOT_ID, chat_id, r1["result"]["message_id"])


async def send_my_plan_invoice(token: str, bot_id: int, chat_id: int, user_id: int, user_name: str, bot_username: str):
    USER_PAYMENT_FLOW.pop(str(chat_id), None)
    await clear_previous_private_msgs(token, bot_id, chat_id)
    active_subs = get_active_user_subscriptions(user_id)
    st = get_user_state(user_id)
    total_free, watched_free = st.get("total_free_unlocked", 0), st.get("free_watched_idx", 0)
    lines = [
        "🧾 <b>MY PLAN — FREE & PREMIUM INVOICE</b>\n",
        f"👤 <b>Member:</b> {format_user_label(user_id, user_name)}\n",
        f"🎁 <b>Free Rewards:</b> Unlocked <code>{total_free}</code> | Watched <code>{watched_free}</code> | Left <code>{max(0, total_free - watched_free)}</code>",
        "━━━━━━━━━━━━━━━━━━━━",
        "💎 <b>PREMIUM MEMBERSHIPS</b>",
    ]
    if not active_subs:
        lines.append("• <i>No active Premium subscription.</i>")
    else:
        for idx, (cid, info) in enumerate(active_subs.items(), 1):
            st_lbl = "PAUSED ⏸" if info.get("paused") else "ACTIVE ✅"
            lines.append(f"<b>{idx}. {PREMIUM_CHANNELS[cid]['name']}</b> — <code>{st_lbl}</code>\n   • Plan: {info.get('plan_label')} | {info.get('price')}\n   • Start: {format_ist_datetime(info.get('activated_at', 0))}\n   • End: {format_ist_datetime(info.get('expires_at', 0))}\n━━━━━━━━━━━━━━━━━━━━")
    row1 = ([{"text": "💎 Upgrade / Buy", "callback_data": "open_premium_store"}] if BOT_CONFIG.get("premium_enabled", True) else []) + ([{"text": "▶️ PLAY VIDEOS", "callback_data": "play_free_videos"}] if total_free > 0 else [])
    res = await tg_async(token, "sendMessage", {"chat_id": chat_id, "text": "\n".join(lines), "parse_mode": "HTML", "reply_markup": {"inline_keyboard": [row1, [{"text": "🔙 Back", "callback_data": "back_to_main_reward"}]]}})
    if res.get("ok"):
        await track_private_msg(bot_id, chat_id, res["result"]["message_id"])


async def send_premium_channel_store(token: str, bot_id: int, chat_id: int, user_id: int = 0):
    if not BOT_CONFIG.get("premium_enabled", True):
        await tg_async(token, "sendMessage", {"chat_id": chat_id, "text": "ℹ️ <i>Premium is currently disabled.</i>", "parse_mode": "HTML"})
        return
    await clear_user_premium_videos(user_id or chat_id)
    await clear_previous_private_msgs(token, bot_id, chat_id)
    active_subs = get_active_user_subscriptions(user_id or chat_id)
    lines = [BOT_CONFIG.get("premium_caption_text") or "💎 <b>PREMIUM CHANNELS</b>", ""]
    buttons, row = [], []
    for cid, ch in PREMIUM_CHANNELS.items():
        is_sub = cid in active_subs
        badge = "✅ " if is_sub else "💎 "
        lines.append(f"• <b>{ch['name']}</b> ({len(ch.get('videos', []))} Items){' <code>(PAUSED ⏸)</code>' if is_sub and active_subs[cid].get('paused') else (' <code>(ACTIVE ✅)</code>' if is_sub else '')}")
        row.append({"text": f"{badge}{ch['name']}", "callback_data": f"prem_ch:{cid}"})
        if len(row) == 2:
            buttons.append(row)
            row = []
    if row:
        buttons.append(row)
    buttons.append([{"text": "🔙 Back", "callback_data": "back_to_main_reward"}])
    caption, kb = "\n".join(lines), {"inline_keyboard": buttons}
    res = None
    if BOT_CONFIG.get("premium_video_url"):
        res = await tg_async(token, "sendVideo", {"chat_id": chat_id, "video": BOT_CONFIG["premium_video_url"], "caption": caption, "parse_mode": "HTML", "reply_markup": kb})
    if (not res or not res.get("ok")) and BOT_CONFIG.get("premium_image_url"):
        res = await tg_async(token, "sendPhoto", {"chat_id": chat_id, "photo": BOT_CONFIG["premium_image_url"], "caption": caption, "parse_mode": "HTML", "reply_markup": kb})
    if not res or not res.get("ok"):
        res = await tg_async(token, "sendMessage", {"chat_id": chat_id, "text": caption, "parse_mode": "HTML", "reply_markup": kb})
    if res and res.get("ok"):
        await track_private_msg(bot_id, chat_id, res["result"]["message_id"])


async def send_subscribed_channel_status_card(token: str, bot_id: int, chat_id: int, user_id: int, channel_id: str):
    ch = PREMIUM_CHANNELS.get(channel_id)
    sub = get_active_user_subscriptions(user_id).get(channel_id)
    if not ch or not sub:
        await send_channel_plans_card(token, bot_id, chat_id, channel_id)
        return
    await clear_previous_private_msgs(token, bot_id, chat_id)
    if sub.get("paused"):
        text = f"⏸ <b>SUBSCRIPTION PAUSED — {ch['name']}</b>\n\nYour premium access is currently paused by Admin.\n\n• <b>Plan:</b> {sub.get('plan_label')}\n• <b>End Date:</b> {format_ist_datetime(sub.get('expires_at', 0))}"
        kb = {"inline_keyboard": [[{"text": "🔼 Upgrade Plan", "callback_data": f"prem_upgrade:{channel_id}"}, {"text": "📩 Request Reactivate", "callback_data": f"req_reactivate:{channel_id}"}], [{"text": "🔙 Back", "callback_data": "open_premium_store"}]]}
    else:
        text = f"✅ <b>SUBSCRIBED — {ch['name']}</b>\n\n• <b>Status:</b> <code>ACTIVE ✅</code>\n• <b>Plan:</b> {sub.get('plan_label')}\n• <b>Amount:</b> {sub.get('price')}\n• <b>Start:</b> {format_ist_datetime(sub.get('activated_at', 0))}\n• <b>End:</b> {format_ist_datetime(sub.get('expires_at', 0))}"
        kb = {"inline_keyboard": [[{"text": "▶️ Watch Now", "callback_data": f"prem_watch:{channel_id}"}, {"text": "🔼 Upgrade Plan", "callback_data": f"prem_upgrade:{channel_id}"}], [{"text": "🔙 Back", "callback_data": "open_premium_store"}]]}
    res = await tg_async(token, "sendMessage", {"chat_id": chat_id, "text": text, "parse_mode": "HTML", "reply_markup": kb})
    if res.get("ok"):
        await track_private_msg(bot_id, chat_id, res["result"]["message_id"])


async def send_channel_plans_card(token: str, bot_id: int, chat_id: int, channel_id: str):
    ch = PREMIUM_CHANNELS.get(channel_id)
    if not ch:
        return
    await clear_previous_private_msgs(token, bot_id, chat_id)
    buttons, row = [], []
    for idx, p in enumerate(ch.get("plans", [])):
        row.append({"text": f"⏳ {p['label']} — {p['price']}", "callback_data": f"prem_plan:{channel_id}:{idx}"})
        if len(row) == 2:
            buttons.append(row)
            row = []
    if row:
        buttons.append(row)
    buttons.append([{"text": "🔙 Back", "callback_data": "open_premium_store"}])
    res = await tg_async(token, "sendMessage", {"chat_id": chat_id, "text": f"💎 <b>{ch['name']} — Subscription Plans</b>\n\n👇 Choose your plan below:", "parse_mode": "HTML", "reply_markup": {"inline_keyboard": buttons}})
    if res.get("ok"):
        await track_private_msg(bot_id, chat_id, res["result"]["message_id"])


async def send_payment_qr_card(token: str, bot_id: int, chat_id: int, channel_id: str, plan_idx: int):
    ch = PREMIUM_CHANNELS.get(channel_id)
    if not ch or plan_idx >= len(ch.get("plans", [])):
        return
    plan = ch["plans"][plan_idx]
    await clear_previous_private_msgs(token, bot_id, chat_id)
    upi_id = BOT_CONFIG["upi_id"]
    caption = f"💳 <b>COMPLETE VIP PAYMENT</b>\n\n📺 {ch['name']} | ⏳ {plan['label']} | 💰 <b>{plan['price']}</b>\n🏦 <b>UPI ID:</b> <code>{upi_id}</code>\n\n📲 Directly send Screenshot or UTR number!"
    kb = {"inline_keyboard": [[{"text": "📋 Copy UPI ID", "copy_text": {"text": upi_id}}, {"text": "📤 Submit Proof", "callback_data": f"submit_proof:{channel_id}:{plan_idx}"}], [{"text": "🔙 Back", "callback_data": f"prem_upgrade:{channel_id}"}]]}
    res = await tg_async(token, "sendPhoto", {"chat_id": chat_id, "photo": BOT_CONFIG.get("qr_file_id") or BOT_CONFIG["qr_image_url"], "caption": caption, "parse_mode": "HTML", "reply_markup": kb})
    if not res.get("ok"):
        res = await tg_async(token, "sendMessage", {"chat_id": chat_id, "text": caption, "parse_mode": "HTML", "reply_markup": kb})
    if res.get("ok"):
        await track_private_msg(bot_id, chat_id, res["result"]["message_id"])
    USER_PAYMENT_FLOW[str(chat_id)] = {"channel_id": channel_id, "plan_idx": plan_idx, "awaiting_proof": True, "bot_token": token}


async def handle_user_payment_proof_submission(token: str, bot_id: int, bot_username: str, msg: dict) -> bool:
    sender = msg.get("from", {})
    uid = sender.get("id", 0)
    register_user(uid, sender.get("first_name", ""))
    flow = USER_PAYMENT_FLOW.get(str(uid))
    if not flow or not flow.get("awaiting_proof"):
        return False
    has_photo = bool(msg.get("photo"))
    utr_text = (msg.get("text") or msg.get("caption") or "").strip()
    if utr_text.startswith("/") or utr_text in ("🎁 My Reward", "📋 My Plan", "💎 Premium") or utr_text.startswith("💎 "):
        if not has_photo:
            return False
    if not (has_photo or utr_text):
        return False
    ch_id, plan_idx = flow["channel_id"], flow["plan_idx"]
    ch = PREMIUM_CHANNELS.get(ch_id)
    if not ch:
        return False
    plan = ch["plans"][plan_idx]
    USER_PAYMENT_FLOW.pop(str(uid), None)
    pay_id = f"{uid}_{int(time.time())}"
    PENDING_PAYMENTS[pay_id] = {"user_id": uid, "user_name": sender.get("first_name", "User"), "channel_id": ch_id, "plan_label": plan["label"], "days": plan["days"], "price": plan["price"], "bot_token": token, "bot_username": bot_username}
    await clear_previous_private_msgs(token, bot_id, uid, user_msg_id=msg.get("message_id", 0))
    await tg_async(token, "sendMessage", {"chat_id": uid, "text": "⏳ <b>Payment proof submitted!</b> Admin will verify shortly.", "parse_mode": "HTML", "reply_markup": {"inline_keyboard": [[{"text": "🔙 Back", "callback_data": "back_to_main_reward"}]]}})
    await tg_async(BOT_CONFIG["master_token"], "sendMessage", {"chat_id": ADMIN_ID, "text": f"🔔 <b>NEW PAYMENT REQUEST</b>\n👤 <b>User:</b> {format_user_label(uid, sender.get('first_name', 'User'))}\n📺 {ch['name']} | {plan['label']} ({plan['price']})\n🧾 <code>{utr_text or 'Screenshot'}</code>", "parse_mode": "HTML", "reply_markup": {"inline_keyboard": [[{"text": "✅ Approve", "callback_data": f"pay_ok:{pay_id}"}, {"text": "❌ Decline", "callback_data": f"pay_no:{pay_id}"}]]}})
    return True


# =========================================================
# CONTENT DELIVERY (ALL MEDIA TYPES)
# =========================================================
async def deliver_free_reward_videos(token: str, user_id: int, bot_username: str, restart_from_zero: bool = False):
    state = get_user_state(user_id)
    is_personal = (token != BOT_CONFIG["master_token"])
    bot_id = await get_cached_bot_id(token)
    ordered_pool = [v for v in FREE_VIDEOS if int(v.get("uploader_id", ADMIN_ID)) != int(user_id)] + [v for v in FREE_VIDEOS if int(v.get("uploader_id", ADMIN_ID)) == int(user_id)]
    total_unlocked = state.get("total_free_unlocked", 0)
    if total_unlocked <= 0 or not ordered_pool:
        r = await tg_async(token, "sendMessage", {"chat_id": user_id, "text": "🔒 <b>Unlock Free Rewards using Watch & Unlock or Share & Unlock!</b>", "parse_mode": "HTML", "reply_markup": build_free_video_card_keyboard(user_id, bot_username, False, is_personal)})
        if r.get("ok") and bot_id:
            await track_private_msg(bot_id, user_id, r["result"]["message_id"])
        return
    if restart_from_zero or state.get("free_watched_idx", 0) >= total_unlocked:
        state["free_watched_idx"] = 0
    to_send = min(BOT_CONFIG["free_video_limit"], total_unlocked - state.get("free_watched_idx", 0))
    delivered = attempts = 0
    while delivered < to_send and attempts < max(to_send * 2, len(ordered_pool) + to_send):
        attempts += 1
        vid_item = ordered_pool[state["pool_cursor"] % len(ordered_pool)]
        state["pool_cursor"] += 1
        next_pos = state["free_watched_idx"] + 1
        video_kb = build_free_video_card_keyboard(user_id, bot_username, next_pos < total_unlocked, is_personal)
        cap = f"🎬 <b>Free Reward Video #{next_pos} / {total_unlocked}</b>"
        sent_res = await tg_async(token, "sendVideo", {"chat_id": user_id, "video": vid_item["file_id"], "caption": cap, "parse_mode": "HTML", "reply_markup": video_kb}) if not is_personal else None
        if is_personal:
            ck = f"{bot_username}:{vid_item['file_id']}"
            if RELAY_FILE_ID_CACHE.get(ck):
                sent_res = await tg_async(token, "sendVideo", {"chat_id": user_id, "video": RELAY_FILE_ID_CACHE[ck], "caption": cap, "parse_mode": "HTML", "reply_markup": video_kb})
            if not sent_res or not sent_res.get("ok"):
                sent_res = await asyncio.to_thread(relay_video_via_personal_bot_sync, BOT_CONFIG["master_token"], token, vid_item["file_id"], user_id, cap, video_kb, False)
                if sent_res.get("ok") and sent_res.get("result", {}).get("video", {}).get("file_id"):
                    RELAY_FILE_ID_CACHE[ck] = sent_res["result"]["video"]["file_id"]
        if sent_res and sent_res.get("ok"):
            state["free_watched_idx"] = next_pos
            delivered += 1
            if bot_id:
                await track_private_msg(bot_id, user_id, sent_res["result"]["message_id"])
    save_db(sync_cloud=True)


async def deliver_premium_channel_videos(token: str, user_id: int, bot_username: str, channel_id: str, restart_from_zero: bool = False):
    active_subs = get_active_user_subscriptions(user_id)
    is_personal = (token != BOT_CONFIG["master_token"])
    bot_id = await get_cached_bot_id(token)
    if channel_id not in active_subs:
        await send_premium_channel_store(token, bot_id, user_id, user_id=user_id)
        return
    sub_info = active_subs[channel_id]
    if sub_info.get("paused"):
        await send_subscribed_channel_status_card(token, bot_id, user_id, user_id, channel_id)
        return

    ch = PREMIUM_CHANNELS.get(channel_id)
    if not ch:
        return
    await clear_user_premium_videos(user_id)
    await clear_previous_private_msgs(token, bot_id, user_id)

    pool = ch.get("videos", [])
    if not pool:
        r = await tg_async(token, "sendMessage", {"chat_id": user_id, "text": f"💎 <b>{ch['name']}</b> — No contents uploaded yet.", "parse_mode": "HTML", "reply_markup": build_premium_video_keyboard(channel_id, bot_username, user_id, False, is_personal)})
        if r.get("ok"):
            ACTIVE_PREMIUM_MSGS.setdefault(str(user_id), []).append({"bot_token": token, "chat_id": user_id, "message_id": r["result"]["message_id"]})
        return
    if restart_from_zero or sub_info.get("idx", 0) >= len(pool):
        sub_info["idx"] = 0
    to_send = min(BOT_CONFIG.get("premium_batch_limit", 10), len(pool) - sub_info["idx"])
    video_kb = build_premium_video_keyboard(channel_id, bot_username, user_id, sub_info["idx"] + to_send < len(pool), is_personal)

    for _ in range(to_send):
        item = pool[sub_info["idx"]]
        sub_info["idx"] += 1
        itype = item.get("type", "video")
        cap = item.get("caption") or f"💎 <b>{ch['name']}</b>"
        sent_res = None
        if itype == "story":
            sent_res = await tg_async(token, "sendMessage", {"chat_id": user_id, "text": f"📖 <b>{ch['name']}</b>\n\n{item.get('text', '')}", "parse_mode": "HTML", "protect_content": True, "reply_markup": video_kb})
        elif itype == "photo":
            sent_res = await tg_async(token, "sendPhoto", {"chat_id": user_id, "photo": item["file_id"], "caption": cap, "parse_mode": "HTML", "protect_content": True, "reply_markup": video_kb})
        elif itype == "audio":
            sent_res = await tg_async(token, "sendAudio", {"chat_id": user_id, "audio": item["file_id"], "caption": cap, "parse_mode": "HTML", "protect_content": True, "reply_markup": video_kb})
        elif itype == "document":
            sent_res = await tg_async(token, "sendDocument", {"chat_id": user_id, "document": item["file_id"], "caption": cap, "parse_mode": "HTML", "protect_content": True, "reply_markup": video_kb})
        else:
            if not is_personal:
                sent_res = await tg_async(token, "sendVideo", {"chat_id": user_id, "video": item["file_id"], "caption": cap, "parse_mode": "HTML", "protect_content": True, "reply_markup": video_kb})
            else:
                sent_res = await asyncio.to_thread(relay_video_via_personal_bot_sync, BOT_CONFIG["master_token"], token, item["file_id"], user_id, cap, video_kb, True)
        if sent_res and sent_res.get("ok"):
            ACTIVE_PREMIUM_MSGS.setdefault(str(user_id), []).append({"bot_token": token, "chat_id": user_id, "message_id": sent_res["result"]["message_id"]})
    save_db(sync_cloud=True)


# =========================================================
# ADMIN CONTROL PANEL (USER NAME + ID, BOTTOM BACK BUTTON, CURRENT VALUES)
# =========================================================
def get_admin_panel():
    total_bots = sum(len(v) for v in USER_BOTS.values())
    active_subs_cnt = sum(len(get_active_user_subscriptions(int(u))) for u in USER_SUBSCRIPTIONS if str(u).isdigit())
    user_uploads_cnt = len([v for v in FREE_VIDEOS if int(v.get("uploader_id", ADMIN_ID)) != ADMIN_ID])
    text = (
        "🛠 <b>MASTER ADMIN CONTROL PANEL</b>\n"
        f"👥 <b>Users:</b> <code>{len(get_all_known_user_ids())}</code> | 💎 <b>Active Subs:</b> <code>{active_subs_cnt}</code> | 💰 <b>Revenue:</b> <code>₹{int(TOTAL_APPROVED_AMOUNT)}</code>\n"
        f"🎬 <b>Free Pool:</b> <code>{len(FREE_VIDEOS)}</code> (User Uploads: <code>{user_uploads_cnt}</code>) | 🤖 <b>Personal Bots:</b> <code>{total_bots}</code>\n"
        f"📡 <b>Bot:</b> {'🟢 ON' if BOT_CONFIG['bot_active'] else '🔴 OFF'} | 💎 <b>Premium:</b> {'🟢 ON' if BOT_CONFIG.get('premium_enabled', True) else '🔴 OFF'}"
    )
    kb = {
        "inline_keyboard": [
            [{"text": "🔴 Turn Bot OFF" if BOT_CONFIG["bot_active"] else "🟢 Turn Bot ON", "callback_data": "adm:toggle_bot"}],
            [{"text": "💳 Subscriptions", "callback_data": "adm:subs_menu"}, {"text": "🎬 Users Contents", "callback_data": "adm:users_contents"}],
            [{"text": "📢 Broadcast", "callback_data": "adm:broadcast_menu"}, {"text": "💎 Premium Channels", "callback_data": "adm:prem_menu"}],
            [{"text": "🎬 Upload Free Videos", "callback_data": "adm:upload_free"}, {"text": "📺 Adsterra & Sponsors", "callback_data": "adm:ads_menu"}],
            [{"text": f"🤖 Personal Bots ({total_bots})", "callback_data": "adm:user_bots"}, {"text": "➕ Restore Personal Bot", "callback_data": "adm:add_pbot"}],
            [{"text": "📝 Edit Reply Text", "callback_data": "adm:reply_text_menu"}, {"text": "💳 UPI & QR Code", "callback_data": "adm:upi_menu"}],
            [{"text": "🔢 Batch Limits", "callback_data": "adm:limits_menu"}, {"text": "🔑 Change Bot Token", "callback_data": "adm:edit_token"}],
            [{"text": "📢 Storage Channel ID", "callback_data": "adm:edit_channel"}, {"text": "❌ Close Panel", "callback_data": "adm:close"}],
        ]
    }
    return text, kb


def get_admin_broadcast_menu():
    text = (
        "📢 <b>BROADCAST MANAGER</b>\n\n"
        f"• <b>All Users:</b> <code>{len(get_all_known_user_ids())}</code>\n"
        f"• <b>Free Users:</b> <code>{len(get_free_only_user_ids())}</code>\n"
        f"• <b>Premium Users:</b> <code>{len(get_active_premium_user_ids())}</code>\n\n"
        "👇 <b>Choose who should receive your broadcast:</b>"
    )
    kb = {
        "inline_keyboard": [
            [{"text": "👥 All Users", "callback_data": "adm:bc_target:all"}],
            [{"text": "🎁 Free Users", "callback_data": "adm:bc_target:free"}, {"text": "💎 Premium Users", "callback_data": "adm:bc_target:premium"}],
            [{"text": "🔙 Back to Admin Panel", "callback_data": "adm:back"}],
        ]
    }
    return text, kb


def get_admin_subs_menu():
    active_cnt = sum(len(get_active_user_subscriptions(int(u))) for u in USER_SUBSCRIPTIONS if str(u).isdigit())
    text = (
        "💳 <b>SUBSCRIPTIONS OVERVIEW</b>\n\n"
        f"• <b>Total Active Subscriptions:</b> <code>{active_cnt}</code>\n"
        f"• <b>Total Expired Subscriptions:</b> <code>{len(EXPIRED_SUBSCRIPTIONS)}</code>\n"
        f"• <b>Total Approved Payment Amount:</b> <code>₹{int(TOTAL_APPROVED_AMOUNT)}</code>"
    )
    kb = {
        "inline_keyboard": [
            [{"text": f"🟢 Active ({active_cnt})", "callback_data": "adm:subs_active"}, {"text": f"🔴 Expired ({len(EXPIRED_SUBSCRIPTIONS)})", "callback_data": "adm:subs_expired"}],
            [{"text": "🔙 Back to Admin Panel", "callback_data": "adm:back"}],
        ]
    }
    return text, kb


async def send_admin_users_contents_cards(token: str, chat_id: int):
    """Shows user-uploaded videos with Uploader Name + ID, and places the Back button BELOW all contents."""
    await clear_previous_admin_msgs(token)
    user_items = [(i, v) for i, v in enumerate(FREE_VIDEOS) if int(v.get("uploader_id", ADMIN_ID)) != ADMIN_ID]
    if not user_items:
        await send_clean_admin_card(token, chat_id, "🎬 <b>USERS UPLOADED CONTENTS</b>\n\n<i>No user-uploaded videos yet.</i>", {"inline_keyboard": [[{"text": "🔙 Back to Admin Panel", "callback_data": "adm:back"}]]})
        return
    hdr = await tg_async(token, "sendMessage", {"chat_id": chat_id, "text": f"🎬 <b>USERS UPLOADED CONTENTS ({len(user_items)})</b>", "parse_mode": "HTML"})
    if hdr.get("ok"):
        ADMIN_PANEL_MSGS.append(hdr["result"]["message_id"])
    for idx, item in user_items[-10:]:
        u_id = int(item.get("uploader_id", 0))
        kb = {"inline_keyboard": [[{"text": "🗑 Delete", "callback_data": f"adm:ucont_del:{idx}"}]]}
        r = await tg_async(token, "sendVideo", {"chat_id": chat_id, "video": item["file_id"], "caption": f"👤 <b>Uploader:</b> {format_user_label(u_id)} | #{idx+1}", "parse_mode": "HTML", "reply_markup": kb})
        if r.get("ok"):
            ADMIN_PANEL_MSGS.append(r["result"]["message_id"])
    # Back button strictly BELOW all content cards!
    ftr = await tg_async(token, "sendMessage", {"chat_id": chat_id, "text": "👇 <i>End of user contents list:</i>", "parse_mode": "HTML", "reply_markup": {"inline_keyboard": [[{"text": "🔙 Back to Admin Panel", "callback_data": "adm:back"}]]}})
    if ftr.get("ok"):
        ADMIN_PANEL_MSGS.append(ftr["result"]["message_id"])


async def send_admin_active_subs_cards(token: str, chat_id: int):
    """Shows Active subscriber cards with User Name + ID, and places Back button BELOW all cards."""
    await clear_previous_admin_msgs(token)
    cards = []
    for uid_str, subs in USER_SUBSCRIPTIONS.items():
        if not str(uid_str).isdigit():
            continue
        for cid, info in subs.items():
            if info.get("expires_at", 0) > time.time():
                cards.append((int(uid_str), cid, info))
    if not cards:
        await send_clean_admin_card(token, chat_id, "🟢 <b>ACTIVE SUBSCRIPTIONS</b>\n\n<i>No active subscribers right now.</i>", {"inline_keyboard": [[{"text": "🔙 Back to Subscriptions", "callback_data": "adm:subs_menu"}]]})
        return
    hdr = await tg_async(token, "sendMessage", {"chat_id": chat_id, "text": f"🟢 <b>ACTIVE SUBSCRIBERS ({len(cards)})</b>", "parse_mode": "HTML"})
    if hdr.get("ok"):
        ADMIN_PANEL_MSGS.append(hdr["result"]["message_id"])
    for uid, cid, info in cards[:20]:
        paused = info.get("paused", False)
        text = (
            f"👤 <b>User:</b> {format_user_label(uid, info.get('user_name', ''))}\n"
            f"📺 <b>Channel:</b> {PREMIUM_CHANNELS.get(cid, {}).get('name', cid)}\n"
            f"⏳ <b>Plan:</b> {info.get('plan_label')} ({info.get('price')})\n"
            f"🗓 <b>End:</b> {format_ist_datetime(info.get('expires_at', 0))}\n"
            f"📡 <b>State:</b> <code>{'PAUSED ⏸' if paused else 'ACTIVE ✅'}</code>"
        )
        toggle_btn = {"text": "▶️ Resume", "callback_data": f"adm:sub_resume:{uid}:{cid}"} if paused else {"text": "⏸ Pause", "callback_data": f"adm:sub_pause:{uid}:{cid}"}
        r = await tg_async(token, "sendMessage", {"chat_id": chat_id, "text": text, "parse_mode": "HTML", "reply_markup": {"inline_keyboard": [[toggle_btn, {"text": "❌ Cancel", "callback_data": f"adm:sub_cancel:{uid}:{cid}"}]]}})
        if r.get("ok"):
            ADMIN_PANEL_MSGS.append(r["result"]["message_id"])
    ftr = await tg_async(token, "sendMessage", {"chat_id": chat_id, "text": "👇 <i>End of active subscribers list:</i>", "parse_mode": "HTML", "reply_markup": {"inline_keyboard": [[{"text": "🔙 Back to Subscriptions", "callback_data": "adm:subs_menu"}]]}})
    if ftr.get("ok"):
        ADMIN_PANEL_MSGS.append(ftr["result"]["message_id"])


async def send_admin_expired_subs_cards(token: str, chat_id: int):
    """Shows Expired subscriber cards with User Name + ID, and places Back button BELOW all cards."""
    await clear_previous_admin_msgs(token)
    if not EXPIRED_SUBSCRIPTIONS:
        await send_clean_admin_card(token, chat_id, "🔴 <b>EXPIRED SUBSCRIPTIONS</b>\n\n<i>No expired subscriptions recorded yet.</i>", {"inline_keyboard": [[{"text": "🔙 Back to Subscriptions", "callback_data": "adm:subs_menu"}]]})
        return
    hdr = await tg_async(token, "sendMessage", {"chat_id": chat_id, "text": f"🔴 <b>EXPIRED SUBSCRIBERS ({len(EXPIRED_SUBSCRIPTIONS)})</b>", "parse_mode": "HTML"})
    if hdr.get("ok"):
        ADMIN_PANEL_MSGS.append(hdr["result"]["message_id"])
    for item in EXPIRED_SUBSCRIPTIONS[-15:]:
        uid, cid = item["user_id"], item["channel_id"]
        text = (
            f"👤 <b>User:</b> {format_user_label(uid, item.get('user_name', ''))}\n"
            f"📺 <b>Channel:</b> {PREMIUM_CHANNELS.get(cid, {}).get('name', cid)}\n"
            f"⏳ <b>Plan:</b> {item.get('plan_label')} ({item.get('price')})\n"
            f"⏰ <b>Expired:</b> {format_ist_datetime(item.get('expires_at', 0))}"
        )
        r = await tg_async(token, "sendMessage", {"chat_id": chat_id, "text": text, "parse_mode": "HTML", "reply_markup": {"inline_keyboard": [[{"text": "📩 Send Reactivate Request", "callback_data": f"adm:exp_react:{uid}:{cid}"}]]}})
        if r.get("ok"):
            ADMIN_PANEL_MSGS.append(r["result"]["message_id"])
    ftr = await tg_async(token, "sendMessage", {"chat_id": chat_id, "text": "👇 <i>End of expired subscribers list:</i>", "parse_mode": "HTML", "reply_markup": {"inline_keyboard": [[{"text": "🔙 Back to Subscriptions", "callback_data": "adm:subs_menu"}]]}})
    if ftr.get("ok"):
        ADMIN_PANEL_MSGS.append(ftr["result"]["message_id"])


def get_admin_reply_text_menu():
    return "📝 <b>EDIT REPLY TEXT & MEDIA</b>", {"inline_keyboard": [[{"text": "🏠 Main Reply Text", "callback_data": "adm:edit_caption"}, {"text": "💎 Premium Reply", "callback_data": "adm:prem_reply_menu"}], [{"text": "🔙 Back", "callback_data": "adm:back"}]]}


def get_admin_prem_reply_menu():
    return f"💎 <b>PREMIUM REPLY</b>\n• Image: <code>{BOT_CONFIG.get('premium_image_url') or 'None'}</code>\n• Video: <code>{BOT_CONFIG.get('premium_video_url') or 'None'}</code>", {"inline_keyboard": [[{"text": "✏️ Edit Text", "callback_data": "adm:edit_prem_caption"}], [{"text": "🖼 Set Image URL", "callback_data": "adm:edit_prem_img"}, {"text": "🎥 Set Video URL", "callback_data": "adm:edit_prem_vid"}], [{"text": "🔙 Back", "callback_data": "adm:reply_text_menu"}]]}


def get_admin_upi_menu():
    return f"💳 <b>UPI & QR</b>\n• UPI: <code>{BOT_CONFIG['upi_id']}</code>", {"inline_keyboard": [[{"text": "✏️ Edit UPI ID", "callback_data": "adm:edit_upi_id"}, {"text": "🖼 Edit QR Code", "callback_data": "adm:edit_qr_code"}], [{"text": "🔙 Back", "callback_data": "adm:back"}]]}


def get_admin_limits_menu():
    return f"🔢 <b>BATCH LIMITS</b>\n• Free: <code>{BOT_CONFIG['free_video_limit']}</code> | Prem: <code>{BOT_CONFIG['premium_batch_limit']}</code>", {"inline_keyboard": [[{"text": f"✏️ Free ({BOT_CONFIG['free_video_limit']})", "callback_data": "adm:edit_free_lim"}, {"text": f"✏️ Premium ({BOT_CONFIG['premium_batch_limit']})", "callback_data": "adm:edit_prem_lim"}], [{"text": "🔙 Back", "callback_data": "adm:back"}]]}


def get_admin_user_bots_view(show_restore_prompt: bool = False):
    lines, buttons, count = ["🤖 <b>PERSONAL BOTS LIST</b>\n"], [], 0
    for uid_str, bots in USER_BOTS.items():
        uid_int = int(uid_str) if str(uid_str).isdigit() else 0
        for b in bots:
            count += 1
            b_id, b_tok = b.get("bot_id", 0), b.get("token", "")
            is_live = (b_tok in RUNNING_TOKENS) and (b_tok not in STOPPED_TOKENS)
            lines.append(f"<b>{count}. @{b.get('username')}</b> [{'🟢 LIVE' if is_live else '🔴 STOPPED'}]\n   • Owner: {format_user_label(uid_int, b.get('owner_name', ''))}")
            buttons.append([{"text": f"{'⏹ Stop' if is_live else '▶️ Restore'} @{b.get('username')}", "callback_data": f"adm:{'bot_stop' if is_live else 'bot_start'}:{b_id}"}])
    if show_restore_prompt:
        lines.append("\nSend <code>OwnerUserID | BotToken</code> to restore.")
    buttons.append([{"text": "🔄 Refresh", "callback_data": "adm:user_bots"}, {"text": "🔙 Back", "callback_data": "adm:back"}])
    return "\n".join(lines)[:4000], {"inline_keyboard": buttons}


def get_admin_ads_menu():
    return f"📺 <b>ADSTERRA & SPONSORS ({len(SPONSOR_ADS)})</b>", {"inline_keyboard": [[{"text": "🔴 Disable Ads" if BOT_CONFIG.get("ads_enabled", True) else "🟢 Enable Ads", "callback_data": "adm:toggle_ads"}], [{"text": "➕ Add Sponsor URL", "callback_data": "adm:add_sponsor"}, {"text": "🗑 Clear Sponsors", "callback_data": "adm:clear_sponsors"}], [{"text": "🧩 Adsterra Banner/JS", "callback_data": "adm:edit_ad_banner"}, {"text": "🔗 Direct URL", "callback_data": "adm:edit_ad_link"}], [{"text": "🔙 Back", "callback_data": "adm:back"}]]}


def get_admin_premium_menu():
    buttons = [[{"text": "🔴 Disable Premium" if BOT_CONFIG.get("premium_enabled", True) else "🟢 Enable Premium", "callback_data": "adm:toggle_premium"}]]
    for cid, ch in PREMIUM_CHANNELS.items():
        buttons.append([{"text": f"⚙️ {ch['name']} ({len(ch.get('videos', []))} items)", "callback_data": f"adm:pch_view:{cid}"}])
    buttons.append([{"text": "➕ Add New Premium Channel", "callback_data": "adm:new_pch"}])
    buttons.append([{"text": "🔙 Back", "callback_data": "adm:back"}])
    return f"💎 <b>PREMIUM CHANNELS</b>\nStatus: {'🟢 ON' if BOT_CONFIG.get('premium_enabled', True) else '🔴 OFF'}", {"inline_keyboard": buttons}


def get_single_channel_admin_view(cid: str):
    ch = PREMIUM_CHANNELS.get(cid)
    if not ch:
        return get_admin_premium_menu()
    plans_txt = "\n".join([f"   • <b>{p['label']}</b> — {p['days']}d — <b>{p['price']}</b>" for p in ch.get("plans", [])])
    return f"💎 <b>{ch['name']}</b>\n📝 {ch.get('desc', '')}\n🎬 Items: <code>{len(ch.get('videos', []))}</code>\n\n💰 <b>Plans:</b>\n{plans_txt}", {"inline_keyboard": [[{"text": "✏️ Name", "callback_data": f"adm:ed_pch_name:{cid}"}, {"text": "📝 Desc", "callback_data": f"adm:ed_pch_desc:{cid}"}], [{"text": "💰 Plans", "callback_data": f"adm:pl_pch:{cid}"}, {"text": "📤 Upload All Media", "callback_data": f"adm:up_pch:{cid}"}], [{"text": "🗑 Delete", "callback_data": f"adm:del_pch:{cid}"}], [{"text": "🔙 Back", "callback_data": "adm:prem_menu"}]]}


async def handle_admin_callback(token: str, chat_id: int, message_id: int, cb_id: str, data: str):
    parts = data.split(":")
    action = parts[1]
    back_kb = {"inline_keyboard": [[{"text": "🔙 Back", "callback_data": "adm:back"}]]}

    if action == "users_contents":
        await tg_async(token, "answerCallbackQuery", {"callback_query_id": cb_id})
        await send_admin_users_contents_cards(token, chat_id)
        return
    if action == "ucont_del" and len(parts) > 2:
        idx = int(parts[2])
        if 0 <= idx < len(FREE_VIDEOS):
            FREE_VIDEOS.pop(idx)
            save_db(sync_cloud=True, immediate=True)
        await tg_async(token, "answerCallbackQuery", {"callback_query_id": cb_id, "text": "Deleted!"})
        await tg_async(token, "deleteMessage", {"chat_id": chat_id, "message_id": message_id})
        return
    if action == "subs_active":
        await tg_async(token, "answerCallbackQuery", {"callback_query_id": cb_id})
        await send_admin_active_subs_cards(token, chat_id)
        return
    if action == "subs_expired":
        await tg_async(token, "answerCallbackQuery", {"callback_query_id": cb_id})
        await send_admin_expired_subs_cards(token, chat_id)
        return
    if action in ("sub_pause", "sub_resume") and len(parts) > 3:
        t_uid, cid = int(parts[2]), parts[3]
        sub = USER_SUBSCRIPTIONS.get(str(t_uid), {}).get(cid)
        if sub:
            sub["paused"] = (action == "sub_pause")
            save_db(sync_cloud=True, immediate=True)
        await tg_async(token, "answerCallbackQuery", {"callback_query_id": cb_id, "text": "Updated!"})
        await send_admin_active_subs_cards(token, chat_id)
        return
    if action == "sub_cancel" and len(parts) > 3:
        t_uid, cid = int(parts[2]), parts[3]
        sub = USER_SUBSCRIPTIONS.get(str(t_uid), {}).pop(cid, None)
        if sub:
            EXPIRED_SUBSCRIPTIONS.append({
                "user_id": t_uid,
                "user_name": get_user_display_name(t_uid, sub.get("user_name", "")),
                "channel_id": cid,
                "plan_label": sub.get("plan_label"),
                "price": sub.get("price"),
                "activated_at": sub.get("activated_at", 0),
                "expires_at": time.time(),
            })
            save_db(sync_cloud=True, immediate=True)
            await ensure_persistent_master_bottom_menu(t_uid, force_refresh=True)
        await tg_async(token, "answerCallbackQuery", {"callback_query_id": cb_id, "text": "Cancelled & Expired!"})
        await send_admin_active_subs_cards(token, chat_id)
        return
    if action == "exp_react" and len(parts) > 3:
        t_uid, cid = int(parts[2]), parts[3]
        ch_name = PREMIUM_CHANNELS.get(cid, {}).get("name", cid)
        res = await tg_async(
            BOT_CONFIG["master_token"],
            "sendMessage",
            {
                "chat_id": t_uid,
                "text": f"⏳ <b>Plan Expired — {ch_name}</b>\n\nWould you like to reactivate your VIP subscription?",
                "parse_mode": "HTML",
                "reply_markup": {"inline_keyboard": [[{"text": "🔄 Reactivate", "callback_data": f"prem_upgrade:{cid}"}, {"text": "❌ Cancel", "callback_data": "back_to_main_reward"}]]},
            },
        )
        # Track the Reactivate message so clicking Reactivate/Cancel deletes it automatically!
        if res.get("ok") and MASTER_BOT_ID:
            await track_private_msg(MASTER_BOT_ID, t_uid, res["result"]["message_id"])
        await tg_async(token, "answerCallbackQuery", {"callback_query_id": cb_id, "text": "Reactivate message sent!"})
        return

    await clear_previous_admin_msgs(token, keep_msg_id=message_id)
    if action == "subs_menu":
        await tg_async(token, "answerCallbackQuery", {"callback_query_id": cb_id})
        t, kb = get_admin_subs_menu()
        await tg_async(token, "editMessageText", {"chat_id": chat_id, "message_id": message_id, "text": t, "parse_mode": "HTML", "reply_markup": kb})
    elif action == "broadcast_menu":
        admin_pending_action.pop(ADMIN_ID, None)
        await tg_async(token, "answerCallbackQuery", {"callback_query_id": cb_id})
        t, kb = get_admin_broadcast_menu()
        await tg_async(token, "editMessageText", {"chat_id": chat_id, "message_id": message_id, "text": t, "parse_mode": "HTML", "reply_markup": kb})
    elif action == "bc_target" and len(parts) > 2:
        target = parts[2]
        admin_pending_action[ADMIN_ID] = f"broadcast:{target}"
        await tg_async(token, "answerCallbackQuery", {"callback_query_id": cb_id})
        await tg_async(token, "editMessageText", {"chat_id": chat_id, "message_id": message_id, "text": f"📢 Send Text/Photo/Video to broadcast to <b>{target.upper()} USERS</b>:", "parse_mode": "HTML", "reply_markup": back_kb})
    elif action == "toggle_bot":
        BOT_CONFIG["bot_active"] = not BOT_CONFIG["bot_active"]
        save_db(sync_cloud=True, immediate=True)
        await tg_async(token, "answerCallbackQuery", {"callback_query_id": cb_id})
        t, kb = get_admin_panel()
        await tg_async(token, "editMessageText", {"chat_id": chat_id, "message_id": message_id, "text": t, "parse_mode": "HTML", "reply_markup": kb})
    elif action == "toggle_premium":
        BOT_CONFIG["premium_enabled"] = not BOT_CONFIG.get("premium_enabled", True)
        save_db(sync_cloud=True, immediate=True)
        await refresh_all_personal_bottom_menus()
        await tg_async(token, "answerCallbackQuery", {"callback_query_id": cb_id})
        t, kb = get_admin_premium_menu()
        await tg_async(token, "editMessageText", {"chat_id": chat_id, "message_id": message_id, "text": t, "parse_mode": "HTML", "reply_markup": kb})
    elif action == "toggle_ads":
        BOT_CONFIG["ads_enabled"] = not BOT_CONFIG.get("ads_enabled", True)
        save_db(sync_cloud=True, immediate=True)
        await tg_async(token, "answerCallbackQuery", {"callback_query_id": cb_id})
        t, kb = get_admin_ads_menu()
        await tg_async(token, "editMessageText", {"chat_id": chat_id, "message_id": message_id, "text": t, "parse_mode": "HTML", "reply_markup": kb})
    elif action == "clear_sponsors":
        SPONSOR_ADS.clear()
        save_db(sync_cloud=True, immediate=True)
        await tg_async(token, "answerCallbackQuery", {"callback_query_id": cb_id})
        t, kb = get_admin_ads_menu()
        await tg_async(token, "editMessageText", {"chat_id": chat_id, "message_id": message_id, "text": t, "parse_mode": "HTML", "reply_markup": kb})
    elif action == "reply_text_menu":
        await tg_async(token, "answerCallbackQuery", {"callback_query_id": cb_id})
        t, kb = get_admin_reply_text_menu()
        await tg_async(token, "editMessageText", {"chat_id": chat_id, "message_id": message_id, "text": t, "parse_mode": "HTML", "reply_markup": kb})
    elif action == "prem_reply_menu":
        await tg_async(token, "answerCallbackQuery", {"callback_query_id": cb_id})
        t, kb = get_admin_prem_reply_menu()
        await tg_async(token, "editMessageText", {"chat_id": chat_id, "message_id": message_id, "text": t, "parse_mode": "HTML", "reply_markup": kb})
    elif action == "upi_menu":
        await tg_async(token, "answerCallbackQuery", {"callback_query_id": cb_id})
        t, kb = get_admin_upi_menu()
        await tg_async(token, "editMessageText", {"chat_id": chat_id, "message_id": message_id, "text": t, "parse_mode": "HTML", "reply_markup": kb})
    elif action == "limits_menu":
        await tg_async(token, "answerCallbackQuery", {"callback_query_id": cb_id})
        t, kb = get_admin_limits_menu()
        await tg_async(token, "editMessageText", {"chat_id": chat_id, "message_id": message_id, "text": t, "parse_mode": "HTML", "reply_markup": kb})
    elif action == "ads_menu":
        await tg_async(token, "answerCallbackQuery", {"callback_query_id": cb_id})
        t, kb = get_admin_ads_menu()
        await tg_async(token, "editMessageText", {"chat_id": chat_id, "message_id": message_id, "text": t, "parse_mode": "HTML", "reply_markup": kb})
    elif action == "prem_menu":
        await tg_async(token, "answerCallbackQuery", {"callback_query_id": cb_id})
        t, kb = get_admin_premium_menu()
        await tg_async(token, "editMessageText", {"chat_id": chat_id, "message_id": message_id, "text": t, "parse_mode": "HTML", "reply_markup": kb})
    elif action == "pch_view" and len(parts) > 2:
        await tg_async(token, "answerCallbackQuery", {"callback_query_id": cb_id})
        t, kb = get_single_channel_admin_view(parts[2])
        await tg_async(token, "editMessageText", {"chat_id": chat_id, "message_id": message_id, "text": t, "parse_mode": "HTML", "reply_markup": kb})
    elif action == "del_pch" and len(parts) > 2:
        PREMIUM_CHANNELS.pop(parts[2], None)
        save_db(sync_cloud=True, immediate=True)
        await tg_async(token, "answerCallbackQuery", {"callback_query_id": cb_id})
        t, kb = get_admin_premium_menu()
        await tg_async(token, "editMessageText", {"chat_id": chat_id, "message_id": message_id, "text": t, "parse_mode": "HTML", "reply_markup": kb})
    elif action in ("ed_pch_name", "ed_pch_desc", "pl_pch", "up_pch") and len(parts) > 2:
        cid = parts[2]
        admin_pending_action[ADMIN_ID] = f"{action}:{cid}"
        await tg_async(token, "answerCallbackQuery", {"callback_query_id": cb_id})
        hint = "Send Video, Audio/Music, Photo, File/Document, or Story Script text now!" if action == "up_pch" else f"Send new value for <b>{action}</b>:"
        await tg_async(token, "editMessageText", {"chat_id": chat_id, "message_id": message_id, "text": hint, "parse_mode": "HTML", "reply_markup": {"inline_keyboard": [[{"text": "🔙 Back", "callback_data": f"adm:pch_view:{cid}"}]]}})
    elif action == "user_bots":
        await tg_async(token, "answerCallbackQuery", {"callback_query_id": cb_id})
        t, kb = get_admin_user_bots_view(False)
        await tg_async(token, "editMessageText", {"chat_id": chat_id, "message_id": message_id, "text": t, "parse_mode": "HTML", "reply_markup": kb})
    elif action == "add_pbot":
        admin_pending_action[ADMIN_ID] = "add_pbot"
        await tg_async(token, "answerCallbackQuery", {"callback_query_id": cb_id})
        t, kb = get_admin_user_bots_view(True)
        await tg_async(token, "editMessageText", {"chat_id": chat_id, "message_id": message_id, "text": t, "parse_mode": "HTML", "reply_markup": kb})
    elif action == "bot_stop" and len(parts) > 2:
        _, rec = find_bot_record_by_id(int(parts[2]))
        if rec and rec.get("token"):
            STOPPED_TOKENS.add(rec["token"])
            RUNNING_TOKENS.discard(rec["token"])
            save_db(sync_cloud=True, immediate=True)
        await tg_async(token, "answerCallbackQuery", {"callback_query_id": cb_id})
        t, kb = get_admin_user_bots_view(False)
        await tg_async(token, "editMessageText", {"chat_id": chat_id, "message_id": message_id, "text": t, "parse_mode": "HTML", "reply_markup": kb})
    elif action == "bot_start" and len(parts) > 2:
        owner_uid, rec = find_bot_record_by_id(int(parts[2]))
        if rec and rec.get("token") and owner_uid:
            STOPPED_TOKENS.discard(rec["token"])
            save_db(sync_cloud=True, immediate=True)
            asyncio.create_task(bot_polling_worker(rec["token"], owner_id=owner_uid, bot_username=rec.get("username", ""), is_personal=True, drop_old=False))
        await tg_async(token, "answerCallbackQuery", {"callback_query_id": cb_id})
        t, kb = get_admin_user_bots_view(False)
        await tg_async(token, "editMessageText", {"chat_id": chat_id, "message_id": message_id, "text": t, "parse_mode": "HTML", "reply_markup": kb})
    elif action == "back":
        admin_pending_action.pop(ADMIN_ID, None)
        await tg_async(token, "answerCallbackQuery", {"callback_query_id": cb_id})
        t, kb = get_admin_panel()
        await tg_async(token, "editMessageText", {"chat_id": chat_id, "message_id": message_id, "text": t, "parse_mode": "HTML", "reply_markup": kb})
    elif action == "close":
        admin_pending_action.pop(ADMIN_ID, None)
        ADMIN_PANEL_MSGS.clear()
        await tg_async(token, "deleteMessage", {"chat_id": chat_id, "message_id": message_id})
    elif action in ("edit_prem_caption", "edit_prem_img", "edit_prem_vid", "edit_upi_id", "edit_qr_code", "edit_free_lim", "edit_prem_lim", "add_sponsor", "edit_ad_banner", "edit_ad_link", "upload_free", "edit_caption", "edit_channel", "edit_token", "new_pch"):
        admin_pending_action[ADMIN_ID] = action
        await tg_async(token, "answerCallbackQuery", {"callback_query_id": cb_id})
        prompts = {
            "edit_token": f"🔑 <b>Current Master Bot Token:</b>\n<code>{BOT_CONFIG['master_token']}</code>\n\n✍️ Send new Master Bot Token:",
            "edit_channel": f"📢 <b>Current Storage Channel ID:</b>\n<code>{BOT_CONFIG['storage_channel_id']}</code>\n\n✍️ Send new Storage Channel ID:",
            "upload_free": f"🎬 <b>Current Free Videos in Pool:</b> <code>{len(FREE_VIDEOS)}</code>\n\n📤 Send or forward videos now! (Type <code>clear</code> to reset)",
            "edit_caption": f"📝 <b>Current Main Reply Text:</b>\n<blockquote>{BOT_CONFIG['caption_text']}</blockquote>\n\n✍️ Send new Reply Text:",
            "edit_upi_id": f"✏️ <b>Current UPI ID:</b> <code>{BOT_CONFIG['upi_id']}</code>\n\n✍️ Send new UPI ID:",
            "edit_qr_code": f"🖼 <b>Current QR Code:</b> <code>{'Custom Photo ✅' if BOT_CONFIG.get('qr_file_id') else BOT_CONFIG['qr_image_url']}</code>\n\nSend new QR photo or URL:",
            "edit_free_lim": f"🔢 <b>Current Free Limit:</b> <code>{BOT_CONFIG['free_video_limit']}</code>\n\nSend new Free Batch Limit:",
            "edit_prem_lim": f"🔢 <b>Current Premium Limit:</b> <code>{BOT_CONFIG['premium_batch_limit']}</code>\n\nSend new Premium Batch Limit:",
            "edit_ad_link": f"🔗 <b>Current Adsterra Direct URL:</b>\n<code>{BOT_CONFIG['adsterra_direct_link']}</code>\n\nSend new Direct URL:",
            "edit_prem_caption": f"💎 <b>Current Premium Message:</b>\n<blockquote>{BOT_CONFIG.get('premium_caption_text', '')}</blockquote>\n\nSend new Premium Message:",
            "edit_prem_img": f"🖼 <b>Current Premium Image URL:</b> <code>{BOT_CONFIG.get('premium_image_url') or 'None'}</code>\n\nSend Image URL (or <code>clear</code>):",
            "edit_prem_vid": f"🎥 <b>Current Premium Video URL:</b> <code>{BOT_CONFIG.get('premium_video_url') or 'None'}</code>\n\nSend Video URL (or <code>clear</code>):",
            "add_sponsor": "➕ Paste Sponsor URL (or <code>Title | URL | Reward</code>):",
            "edit_ad_banner": "🧩 Paste your Adsterra Banner / Native Banner HTML/JS snippet:",
            "new_pch": "➕ Send new channel as <code>Channel Name | Description</code>:",
        }
        await tg_async(token, "editMessageText", {"chat_id": chat_id, "message_id": message_id, "text": prompts.get(action, f"✍️ Send new value for <b>{action}</b>:"), "parse_mode": "HTML", "reply_markup": back_kb})


async def handle_admin_payment_decision(token: str, chat_id: int, message_id: int, cb_id: str, data: str):
    global TOTAL_APPROVED_AMOUNT
    action, pay_id = data.split(":", 1)
    pay = PENDING_PAYMENTS.pop(pay_id, None)
    await tg_async(token, "answerCallbackQuery", {"callback_query_id": cb_id})
    await tg_async(token, "deleteMessage", {"chat_id": chat_id, "message_id": message_id})
    if not pay:
        return
    uid, ch_id, p_token, p_username = pay["user_id"], pay["channel_id"], pay["bot_token"], pay["bot_username"]
    if action == "pay_ok":
        now_ts = time.time()
        TOTAL_APPROVED_AMOUNT += parse_price_amount(pay["price"])
        u_name = get_user_display_name(uid, pay.get("user_name", ""))
        register_user(uid, u_name)
        USER_SUBSCRIPTIONS.setdefault(str(uid), {})[ch_id] = {
            "activated_at": now_ts,
            "expires_at": now_ts + pay["days"] * 86400,
            "plan_label": pay["plan_label"],
            "price": pay["price"],
            "idx": 0,
            "paused": False,
            "user_name": u_name,
        }
        save_db(sync_cloud=True, immediate=True)
        await ensure_persistent_master_bottom_menu(uid, force_refresh=True)
        await deliver_premium_channel_videos(p_token, uid, p_username, ch_id)
    else:
        await tg_async(p_token, "sendMessage", {"chat_id": uid, "text": "❌ <b>Payment Verification Failed.</b>", "parse_mode": "HTML"})


async def process_admin_message(token: str, msg: dict) -> bool:
    if msg.get("from", {}).get("id") != ADMIN_ID:
        return False
    chat_id, msg_id = msg["chat"]["id"], msg.get("message_id", 0)
    text_in = (msg.get("text") or "").strip()
    pending = admin_pending_action.get(ADMIN_ID)
    back_kb = {"inline_keyboard": [[{"text": "🔙 Back", "callback_data": "adm:back"}]]}

    if text_in.startswith("/admin"):
        admin_pending_action.pop(ADMIN_ID, None)
        await tg_async(token, "deleteMessage", {"chat_id": chat_id, "message_id": msg_id})
        t, kb = get_admin_panel()
        await send_clean_admin_card(token, chat_id, t, kb)
        return True

    if pending and pending.startswith("broadcast:"):
        target = pending.split(":", 1)[1]
        admin_pending_action.pop(ADMIN_ID, None)
        await execute_broadcast(token, chat_id, msg, target)
        return True

    if msg.get("reply_to_message") and ADMIN_CHAT_BRIDGE.get(msg["reply_to_message"].get("message_id")):
        await deliver_admin_reply_to_user(ADMIN_CHAT_BRIDGE[msg["reply_to_message"]["message_id"]], msg)
        return True

    if ADMIN_ACTIVE_REPLY_TARGET.get(ADMIN_ID) and not pending:
        await deliver_admin_reply_to_user(ADMIN_ACTIVE_REPLY_TARGET.pop(ADMIN_ID), msg)
        return True

    if pending and pending.startswith("up_pch:"):
        cid = pending.split(":", 1)[1]
        ch = PREMIUM_CHANNELS.get(cid)
        if ch:
            entry = None
            if msg.get("video"):
                entry = {"type": "video", "file_id": msg["video"]["file_id"], "caption": msg.get("caption") or ""}
            elif msg.get("photo"):
                entry = {"type": "photo", "file_id": msg["photo"][-1]["file_id"], "caption": msg.get("caption") or ""}
            elif msg.get("audio"):
                entry = {"type": "audio", "file_id": msg["audio"]["file_id"], "caption": msg.get("caption") or ""}
            elif msg.get("document"):
                entry = {"type": "document", "file_id": msg["document"]["file_id"], "caption": msg.get("caption") or ""}
            elif text_in:
                entry = {"type": "story", "text": text_in}
            if entry:
                ch.setdefault("videos", []).append(entry)
                save_db(sync_cloud=True, immediate=True)
                await send_clean_admin_card(token, chat_id, f"✅ Added ({entry['type']}) to <b>{ch['name']}</b>! Total: <code>{len(ch['videos'])}</code>", {"inline_keyboard": [[{"text": "🔙 Back", "callback_data": f"adm:pch_view:{cid}"}]]})
                return True

    if msg.get("video") and pending == "upload_free":
        FREE_VIDEOS.append({"type": "video", "file_id": msg["video"]["file_id"], "unique_id": msg["video"].get("file_unique_id", ""), "uploader_id": ADMIN_ID, "caption": ""})
        save_db(sync_cloud=True, immediate=True)
        await send_clean_admin_card(token, chat_id, f"✅ Added Free Video! Total: <code>{len(FREE_VIDEOS)}</code>", back_kb)
        return True

    if msg.get("photo") and pending == "edit_qr_code":
        BOT_CONFIG["qr_file_id"] = msg["photo"][-1]["file_id"]
        save_db(sync_cloud=True, immediate=True)
        admin_pending_action.pop(ADMIN_ID, None)
        t, kb = get_admin_upi_menu()
        await send_clean_admin_card(token, chat_id, "✅ QR Updated!\n\n" + t, kb)
        return True

    if not pending or not text_in:
        return False

    if pending.startswith("ed_pch_name:"):
        cid = pending.split(":", 1)[1]
        if cid in PREMIUM_CHANNELS:
            PREMIUM_CHANNELS[cid]["name"] = text_in
    elif pending.startswith("ed_pch_desc:"):
        cid = pending.split(":", 1)[1]
        if cid in PREMIUM_CHANNELS:
            PREMIUM_CHANNELS[cid]["desc"] = text_in
    elif pending.startswith("pl_pch:"):
        cid = pending.split(":", 1)[1]
        new_plans = parse_plans_text(text_in)
        if new_plans and cid in PREMIUM_CHANNELS:
            PREMIUM_CHANNELS[cid]["plans"] = new_plans
    elif pending == "new_pch":
        cname, cdesc = [x.strip() for x in text_in.split("|", 1)] if "|" in text_in else (text_in, "VIP Exclusive Channel")
        slug = re.sub(r"[^a-z0-9]+", "_", cname.lower()).strip("_") or f"ch_{random.randint(100,999)}"
        PREMIUM_CHANNELS[slug] = {"name": cname, "desc": cdesc, "plans": [{"label": "1 Month", "days": 30, "price": "₹199"}], "videos": []}
    elif pending == "edit_prem_caption":
        BOT_CONFIG["premium_caption_text"] = text_in
    elif pending == "edit_prem_img":
        BOT_CONFIG["premium_image_url"] = "" if text_in.lower() == "clear" else text_in
    elif pending == "edit_prem_vid":
        BOT_CONFIG["premium_video_url"] = "" if text_in.lower() == "clear" else text_in
    elif pending == "edit_upi_id":
        BOT_CONFIG["upi_id"] = text_in
    elif pending == "edit_free_lim" and text_in.isdigit():
        BOT_CONFIG["free_video_limit"] = max(1, int(text_in))
    elif pending == "edit_prem_lim" and text_in.isdigit():
        BOT_CONFIG["premium_batch_limit"] = max(1, int(text_in))
    elif pending == "add_sponsor":
        parts = [x.strip() for x in text_in.split("|")]
        title, url = (parts[0], parts[1]) if len(parts) > 1 else (f"Sponsor #{len(SPONSOR_ADS)+1}", parts[0])
        SPONSOR_ADS.append({"title": title, "url": url, "reward": int(parts[2]) if len(parts) > 2 and parts[2].isdigit() else 5})
    elif pending == "edit_ad_banner":
        BOT_CONFIG["adsterra_banner_code"] = text_in
    elif pending == "edit_ad_link":
        BOT_CONFIG["adsterra_direct_link"] = text_in
    elif pending == "edit_caption":
        BOT_CONFIG["caption_text"] = text_in
    elif pending == "edit_channel":
        BOT_CONFIG["storage_channel_id"] = text_in
    elif pending == "edit_token":
        BOT_CONFIG["master_token"] = text_in
        save_db(sync_cloud=True, immediate=True)
        os.environ["BOT_TOKEN"] = text_in
        os._exit(0)

    save_db(sync_cloud=True, immediate=True)
    admin_pending_action.pop(ADMIN_ID, None)
    t, kb = get_admin_panel()
    await send_clean_admin_card(token, chat_id, "✅ <b>Updated & Saved!</b>\n\n" + t, kb)
    return True


# =========================================================
# CORE REPLY ENGINE & POLLING WORKER
# =========================================================
async def send_main_media_reply(token: str, bot_id: int, bot_username: str, msg: dict, is_personal: bool = False, owner_id: int = 0):
    chat_id = msg.get("chat", {}).get("id")
    if not chat_id or not BOT_CONFIG["bot_active"]:
        return
    sender = msg.get("from", {})
    user_id = sender.get("id", 0)
    register_user(user_id, sender.get("first_name", ""))
    if user_id == bot_id:
        return
    is_private = msg["chat"].get("type") == "private"
    if not is_private and not is_bot_designated_group_responder(chat_id, bot_id, is_personal):
        return
    cd_key = f"group:{chat_id}" if not is_private else f"{bot_id}:{chat_id}"
    if time.time() - user_cooldown.get(cd_key, 0) < COOLDOWN_SECONDS:
        return
    user_cooldown[cd_key] = time.time()
    caption = BOT_CONFIG["caption_text"].format(mention=f'<a href="tg://user?id={user_id}">{sender.get("first_name", "Friend")}</a>')
    if not is_private:
        prev_grp = GROUP_LAST_MSG.pop(chat_id, None)
        if prev_grp:
            asyncio.create_task(tg_async(prev_grp["bot_token"], "deleteMessage", {"chat_id": chat_id, "message_id": prev_grp["message_id"]}))
    else:
        await clear_previous_private_msgs(token, bot_id, chat_id)
    kb = build_main_keyboard(bot_username, is_private, user_id, is_personal, owner_id)
    res = await tg_async(token, "sendPhoto", {"chat_id": chat_id, "photo": BOT_CONFIG["image_url"], "caption": caption, "parse_mode": "HTML", "reply_markup": kb})
    if not res.get("ok"):
        res = await tg_async(token, "sendMessage", {"chat_id": chat_id, "text": caption, "parse_mode": "HTML", "reply_markup": kb})
    if res.get("ok"):
        if not is_private:
            GROUP_LAST_MSG[chat_id] = {"bot_token": token, "message_id": res["result"]["message_id"]}
        else:
            await track_private_msg(bot_id, chat_id, res["result"]["message_id"])


async def process_managed_bot_creation(update_obj: dict):
    managed_info = update_obj.get("managed_bot")
    msg_obj = update_obj.get("message") or {}
    msg_managed = msg_obj.get("managed_bot_created")
    if not managed_info and not msg_managed:
        return
    bot_data = (managed_info or msg_managed).get("bot", {})
    creator_data = (managed_info or {}).get("user") or msg_obj.get("from", {})
    user_id, first_name, new_bot_id = creator_data.get("id"), creator_data.get("first_name", "Friend"), bot_data.get("id")
    register_user(user_id, first_name)
    if not user_id or not new_bot_id or new_bot_id in PROCESSED_BOT_IDS:
        return
    PROCESSED_BOT_IDS.add(new_bot_id)
    new_token, verified_info = await fetch_managed_bot_token_by_bot_id(BOT_CONFIG["master_token"], new_bot_id)
    if not new_token:
        return
    actual_username = verified_info.get("username") or bot_data.get("username", "")
    st = get_user_state(user_id)
    STOPPED_TOKENS.discard(new_token)
    USER_BOTS[str(user_id)] = [{"bot_id": new_bot_id, "token": new_token, "username": actual_username, "name": bot_data.get("first_name", "Personal Bot"), "owner_name": first_name}]
    st["has_reward"] = True
    if st.get("total_free_unlocked", 0) <= 0:
        st["total_free_unlocked"] = BOT_CONFIG["free_video_limit"]
    st["active_personal_bot_id"], st["active_personal_username"], st["active_personal_token"] = new_bot_id, actual_username, new_token
    save_db(sync_cloud=True, immediate=True)
    asyncio.create_task(bot_polling_worker(new_token, owner_id=user_id, bot_username=actual_username, is_personal=True, drop_old=False))
    await send_master_reward_card(user_id, first_name, actual_username)


async def bot_polling_worker(token: str, owner_id: int, bot_username: str = "", is_personal: bool = False, drop_old: bool = False):
    if (is_personal and token in STOPPED_TOKENS) or token in RUNNING_TOKENS:
        return
    RUNNING_TOKENS.add(token)
    me_res = await tg_async(token, "getMe")
    if not me_res.get("ok"):
        RUNNING_TOKENS.discard(token)
        return
    bot_id, bot_username = me_res["result"]["id"], me_res["result"]["username"]
    BOT_ID_CACHE[token] = {"id": bot_id, "username": bot_username}
    if not is_personal:
        global MASTER_BOT_ID, MASTER_BOT_USERNAME
        MASTER_BOT_ID, MASTER_BOT_USERNAME = bot_id, bot_username
    await tg_async(token, "deleteWebhook", {"drop_pending_updates": drop_old})
    offset = 0
    while True:
        if is_personal and token in STOPPED_TOKENS:
            RUNNING_TOKENS.discard(token)
            break
        try:
            updates_res = await tg_async(token, "getUpdates", {"offset": offset, "timeout": 15, "allowed_updates": ALL_ALLOWED_UPDATES}, timeout=20)
            if not updates_res.get("ok"):
                if updates_res.get("error_code") == 409:
                    await asyncio.sleep(5)
                    continue
                if is_personal and is_token_revoked_or_deleted(updates_res):
                    await handle_personal_bot_deleted(owner_id, token, bot_username, True)
                    break
                await asyncio.sleep(2)
                continue

            for upd in updates_res.get("result", []):
                upd_id = upd["update_id"]
                offset = upd_id + 1
                dk = f"{bot_id}:{upd_id}"
                if dk in PROCESSED_UPDATE_IDS:
                    continue
                PROCESSED_UPDATE_IDS.add(dk)

                if not is_personal and ("managed_bot" in upd or "managed_bot_created" in upd.get("message", {})):
                    await process_managed_bot_creation(upd)
                    continue

                if "callback_query" in upd:
                    cq = upd["callback_query"]
                    cb_id, cb_data, from_user = cq["id"], cq.get("data", ""), cq.get("from", {})
                    uid, first_name = from_user.get("id"), from_user.get("first_name", "Friend")
                    register_user(uid, first_name)
                    c_chat_id, c_msg_id = cq.get("message", {}).get("chat", {}).get("id"), cq.get("message", {}).get("message_id")
                    cb_key = f"{bot_id}:{uid}:{cb_data}"
                    if time.time() - cb_cooldown.get(cb_key, 0) < 0.8:
                        await tg_async(token, "answerCallbackQuery", {"callback_query_id": cb_id})
                        continue
                    cb_cooldown[cb_key] = time.time()

                    if not is_personal and cb_data.startswith("adm:") and uid == ADMIN_ID:
                        await handle_admin_callback(token, c_chat_id, c_msg_id, cb_id, cb_data)
                        continue
                    if not is_personal and (cb_data.startswith("pay_ok:") or cb_data.startswith("pay_no:")) and uid == ADMIN_ID:
                        await handle_admin_payment_decision(token, c_chat_id, c_msg_id, cb_id, cb_data)
                        continue
                    if is_personal and uid != owner_id:
                        await tg_async(token, "answerCallbackQuery", {"callback_query_id": cb_id, "text": "🔒 Private bot!", "show_alert": True})
                        continue
                    await tg_async(token, "answerCallbackQuery", {"callback_query_id": cb_id})

                    if cb_data.startswith("req_reactivate:"):
                        cid = cb_data.split(":", 1)[1]
                        await tg_async(token, "deleteMessage", {"chat_id": c_chat_id, "message_id": c_msg_id})
                        await tg_async(BOT_CONFIG["master_token"], "sendMessage", {"chat_id": ADMIN_ID, "text": f"📩 <b>REACTIVATE REQUEST</b>\n👤 <b>User:</b> {format_user_label(uid, first_name)}\n📺 Channel: {PREMIUM_CHANNELS.get(cid, {}).get('name', cid)}", "parse_mode": "HTML", "reply_markup": {"inline_keyboard": [[{"text": "✅ Reactivate", "callback_data": f"adm:sub_resume:{uid}:{cid}"}, {"text": "❌ Cancel", "callback_data": f"adm:sub_cancel:{uid}:{cid}"}]]}})
                        await tg_async(token, "sendMessage", {"chat_id": c_chat_id, "text": "✅ <b>Reactivation request sent to Admin!</b>", "parse_mode": "HTML"})
                    elif cb_data == "trigger_create_bot":
                        await send_managed_bot_prompt(token, uid, first_name)
                    elif cb_data == "my_plan_invoice":
                        await send_my_plan_invoice(token, bot_id, c_chat_id, uid, first_name, bot_username)
                    elif cb_data in ("play_free_videos", "next_free_videos"):
                        await clear_previous_private_msgs(token, bot_id, c_chat_id)
                        await deliver_free_reward_videos(token, uid, bot_username)
                    elif cb_data == "back_to_main_reward":
                        await tg_async(token, "deleteMessage", {"chat_id": c_chat_id, "message_id": c_msg_id})
                        await clear_user_premium_videos(uid)
                        await clear_previous_private_msgs(token, bot_id, c_chat_id)
                        await send_main_media_reply(token, bot_id, bot_username, {"chat": {"id": c_chat_id, "type": "private"}, "from": from_user}, is_personal, owner_id)
                    elif cb_data == "open_premium_store":
                        await send_premium_channel_store(token, bot_id, c_chat_id, uid)
                    elif cb_data.startswith("prem_ch:"):
                        cid = cb_data.split(":", 1)[1]
                        await (send_subscribed_channel_status_card(token, bot_id, c_chat_id, uid, cid) if cid in get_active_user_subscriptions(uid) else send_channel_plans_card(token, bot_id, c_chat_id, cid))
                    elif cb_data.startswith("prem_watch:"):
                        await deliver_premium_channel_videos(token, uid, bot_username, cb_data.split(":", 1)[1], False)
                    elif cb_data.startswith("prem_upgrade:"):
                        await tg_async(token, "deleteMessage", {"chat_id": c_chat_id, "message_id": c_msg_id})
                        await send_channel_plans_card(token, bot_id, c_chat_id, cb_data.split(":", 1)[1])
                    elif cb_data.startswith("prem_plan:"):
                        _, cid, pidx = cb_data.split(":", 2)
                        await send_payment_qr_card(token, bot_id, c_chat_id, cid, int(pidx))
                    elif cb_data.startswith("prem_next:"):
                        await deliver_premium_channel_videos(token, uid, bot_username, cb_data.split(":", 1)[1], False)
                    elif cb_data.startswith("prem_restart:"):
                        await deliver_premium_channel_videos(token, uid, bot_username, cb_data.split(":", 1)[1], True)
                    continue

                if "my_chat_member" in upd:
                    mcm = upd["my_chat_member"]
                    chat = mcm.get("chat", {})
                    if chat.get("type") in ("group", "supergroup"):
                        register_bot_in_group(chat["id"], bot_id, is_personal) if mcm.get("new_chat_member", {}).get("status") in ("member", "administrator") else unregister_bot_from_group(chat["id"], bot_id)
                    continue

                msg = upd.get("message") or upd.get("edited_message") or upd.get("channel_post")
                if not msg:
                    continue
                if not is_personal and await process_admin_message(token, msg):
                    continue

                chat_id, msg_id = msg["chat"]["id"], msg.get("message_id", 0)
                is_private = msg["chat"].get("type") == "private"
                uid, first_name = msg.get("from", {}).get("id", 0), msg.get("from", {}).get("first_name", "Friend")
                register_user(uid, first_name)
                text_in = (msg.get("text") or "").strip()

                if is_private and await handle_user_payment_proof_submission(token, bot_id, bot_username, msg):
                    continue
                if is_private and await handle_user_free_video_upload(token, bot_id, bot_username, msg):
                    continue
                if is_private and uid and uid != ADMIN_ID and not text_in.startswith("/") and text_in not in ("🎁 My Reward", "📋 My Plan", "💎 Premium") and not text_in.startswith("💎 "):
                    await forward_user_chat_to_admin(token, bot_username, is_personal, msg)

                if is_private and ((not is_personal) or uid == owner_id):
                    if text_in == "🎁 My Reward":
                        await clear_user_premium_videos(uid)
                        await clear_previous_private_msgs(token, bot_id, chat_id, msg_id)
                        await deliver_free_reward_videos(token, uid, bot_username)
                        continue
                    if text_in == "📋 My Plan":
                        await clear_user_premium_videos(uid)
                        await clear_previous_private_msgs(token, bot_id, chat_id, msg_id)
                        await send_my_plan_invoice(token, bot_id, chat_id, uid, first_name, bot_username)
                        continue
                    if text_in == "💎 Premium":
                        await clear_user_premium_videos(uid)
                        await clear_previous_private_msgs(token, bot_id, chat_id, msg_id)
                        await send_premium_channel_store(token, bot_id, chat_id, uid)
                        continue
                    if text_in.startswith("💎 "):
                        sel = text_in[2:].strip().lower()
                        for cid in get_active_user_subscriptions(uid):
                            if PREMIUM_CHANNELS.get(cid, {}).get("name", "").lower() == sel:
                                await clear_user_premium_videos(uid)
                                await clear_previous_private_msgs(token, bot_id, chat_id, msg_id)
                                await deliver_premium_channel_videos(token, uid, bot_username, cid)
                                break
                        continue

                if text_in.startswith("/start"):
                    if time.time() - start_cooldown.get(f"{bot_id}:{uid}", 0) < 1.2:
                        continue
                    start_cooldown[f"{bot_id}:{uid}"] = time.time()
                    if not is_personal and is_private:
                        await clear_user_premium_videos(uid)
                        await ensure_persistent_master_bottom_menu(uid, True)
                        existing = await ensure_user_existing_personal_bot(uid, True)
                        await (send_master_reward_card(chat_id, first_name, existing["username"], msg_id) if existing else send_main_media_reply(token, bot_id, bot_username, msg, False, 0))
                        continue
                    if is_personal and is_private and uid == owner_id:
                        await clear_user_premium_videos(uid)
                        await clear_previous_private_msgs(token, bot_id, chat_id, msg_id)
                        await ensure_persistent_personal_bottom_menu(token, bot_id, uid, True)
                        await send_main_media_reply(token, bot_id, bot_username, msg, True, owner_id)
                        continue

                await send_main_media_reply(token, bot_id, bot_username, msg, is_personal, owner_id)
        except Exception as loop_err:
            logger.error("Polling error on @%s: %s", bot_username, loop_err)
            await asyncio.sleep(2)


async def async_main():
    global MAIN_EVENT_LOOP
    MAIN_EVENT_LOOP = asyncio.get_running_loop()
    await restore_state_from_storage_channel()
    asyncio.create_task(subscription_expiry_watchdog())
    for uid_str, bots in list(USER_BOTS.items()):
        for b in bots:
            if b.get("token") and b["token"] != BOT_CONFIG["master_token"] and b["token"] not in STOPPED_TOKENS:
                asyncio.create_task(bot_polling_worker(b["token"], int(uid_str), b["username"], True, False))
    await bot_polling_worker(BOT_CONFIG["master_token"], ADMIN_ID, "", False, True)


if __name__ == "__main__":
    threading.Thread(target=run_web, daemon=True).start()
    print("==========================================================")
    print("RAW MULTI-BOT + AUTO-DELETE REACTIVATE & USER NAMES LIVE")
    print("==========================================================")
    asyncio.run(async_main())
