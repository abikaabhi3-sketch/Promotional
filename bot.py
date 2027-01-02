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
# PREMIUM CHANNELS CATALOG (VIDEO / FILE / AUDIO / PHOTO / STORY)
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
USER_BOTS = {}
USER_STATES = {}
USER_SUBSCRIPTIONS = {}   # {uid_str: {cid: {"activated_at", "expires_at", "plan_label", "price", "idx", "paused": bool}}}
EXPIRED_SUBSCRIPTIONS = {}  # {uid_str: {cid: {"plan_label", "price", "expired_at", "activated_at"}}}
TOTAL_APPROVED_AMOUNT = 0   # Cumulative approved revenue in INR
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


def parse_price_amount(price_str: str) -> int:
    m = re.search(r"\d+", str(price_str or ""))
    return int(m.group()) if m else 0


def register_user(user_id: int):
    if user_id and int(user_id) > 0:
        ALL_USERS.add(int(user_id))


def get_all_known_user_ids() -> list[int]:
    ids = set(ALL_USERS)
    for store in (USER_STATES, USER_BOTS, USER_SUBSCRIPTIONS, EXPIRED_SUBSCRIPTIONS):
        for k in store.keys():
            if str(k).isdigit():
                ids.add(int(k))
    ids.discard(ADMIN_ID)
    return sorted(ids)


def get_premium_user_ids() -> list[int]:
    prem_ids = set()
    now = time.time()
    for uid_str, subs in USER_SUBSCRIPTIONS.items():
        if str(uid_str).isdigit() and any(info.get("expires_at", 0) > now for info in subs.values()):
            prem_ids.add(int(uid_str))
    prem_ids.discard(ADMIN_ID)
    return sorted(prem_ids)


def get_free_user_ids() -> list[int]:
    prem = set(get_premium_user_ids())
    return [uid for uid in get_all_known_user_ids() if uid not in prem]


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
            clean_items.append(dict(item))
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
        "user_bots": USER_BOTS,
        "user_states": USER_STATES,
        "user_subscriptions": USER_SUBSCRIPTIONS,
        "expired_subscriptions": EXPIRED_SUBSCRIPTIONS,
        "total_approved_amount": TOTAL_APPROVED_AMOUNT,
        "stopped_tokens": list(STOPPED_TOKENS),
        "relay_cache": RELAY_FILE_ID_CACHE,
    }


def apply_loaded_state(data: dict):
    global FREE_VIDEOS, PREMIUM_CHANNELS, USER_BOTS, USER_STATES, USER_SUBSCRIPTIONS, EXPIRED_SUBSCRIPTIONS, TOTAL_APPROVED_AMOUNT, SPONSOR_ADS, STOPPED_TOKENS, ALL_USERS, RELAY_FILE_ID_CACHE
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
    USER_BOTS = data.get("user_bots", {})
    USER_STATES = data.get("user_states", {})
    USER_SUBSCRIPTIONS = data.get("user_subscriptions", {})
    EXPIRED_SUBSCRIPTIONS = data.get("expired_subscriptions", {})
    TOTAL_APPROVED_AMOUNT = int(data.get("total_approved_amount", 0))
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
    for k, v in {"chat_id": str(chat_id), "caption": caption, "disable_notification": "true"}.items():
        body_parts.append(f"--{boundary}\r\n".encode("utf-8"))
        body_parts.append(f'Content-Disposition: form-data; name="{k}"\r\n\r\n'.encode("utf-8"))
        body_parts.append(f"{v}\r\n".encode("utf-8"))
    body_parts.append(f"--{boundary}\r\n".encode("utf-8"))
    body_parts.append(b'Content-Disposition: form-data; name="document"; filename="multibot_state.json"\r\nContent-Type: application/json\r\n\r\n')
    body_parts.append(json_bytes)
    body_parts.append(f"\r\n--{boundary}--\r\n".encode("utf-8"))
    req = urllib.request.Request(f"https://api.telegram.org/bot{token}/sendDocument", data=b"".join(body_parts), headers={"Content-Type": f"multipart/form-data; boundary={boundary}"}, method="POST")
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
                logger.info("CLOUD FILE RESTORE SUCCESS: %d personal bots restored.", sum(len(v) for v in USER_BOTS.values()))
                return
            except Exception as err:
                logger.warning("Failed parsing pinned cloud JSON file: %s", err)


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
    return f"{first_name or 'VIP'} Special", f"{clean_base}{random.randint(10000000, 99999999)}bot"


def parse_plans_text(raw_text: str) -> list[dict]:
    parsed = []
    for line in raw_text.splitlines():
        line = line.strip()
        if not line or "|" not in line:
            continue
        parts = [p.strip() for p in line.split("|")]
        if len(parts) < 3:
            continue
        day_match = re.search(r"\d+", parts[1])
        days = int(day_match.group()) if day_match else 30
        if parts[0] and parts[2]:
            parsed.append({"label": parts[0], "days": max(1, days), "price": parts[2]})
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


def relay_video_via_personal_bot_sync(master_token: str, personal_token: str, master_file_id: str, chat_id: int, caption: str, reply_markup: dict, protect_content: bool = False) -> dict:
    video_bytes, body_parts, multipart_body = None, None, None
    try:
        file_info = tg_call(master_token, "getFile", {"file_id": master_file_id}, timeout=20)
        if not file_info.get("ok"):
            return file_info
        download_url = f"https://api.telegram.org/file/bot{master_token}/{file_info['result']['file_path']}"
        with urllib.request.urlopen(download_url, timeout=45) as dl_resp:
            video_bytes = dl_resp.read()
        boundary = f"----WebKitFormBoundary{random.randint(1000000000, 9999999999)}"
        body_parts = []
        for k, v in {"chat_id": str(chat_id), "caption": caption, "parse_mode": "HTML", "supports_streaming": "true", "protect_content": "true" if protect_content else "false", "reply_markup": json.dumps(reply_markup)}.items():
            body_parts.append(f"--{boundary}\r\n".encode("utf-8"))
            body_parts.append(f'Content-Disposition: form-data; name="{k}"\r\n\r\n'.encode("utf-8"))
            body_parts.append(f"{v}\r\n".encode("utf-8"))
        body_parts.append(f"--{boundary}\r\n".encode("utf-8"))
        body_parts.append(b'Content-Disposition: form-data; name="video"; filename="video.mp4"\r\nContent-Type: video/mp4\r\n\r\n')
        body_parts.append(video_bytes)
        body_parts.append(f"\r\n--{boundary}--\r\n".encode("utf-8"))
        multipart_body = b"".join(body_parts)
        del video_bytes, body_parts
        req = urllib.request.Request(f"https://api.telegram.org/bot{personal_token}/sendVideo", data=multipart_body, headers={"Content-Type": f"multipart/form-data; boundary={boundary}"}, method="POST")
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
    return (api_res.get("error_code") or api_res.get("http_status")) in (401, 404) or "unauthorized" in (api_res.get("description") or "").lower()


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
    if not uid or not chat_id or uid == ADMIN_ID:
        return False
    unique_id, file_id = vid.get("file_unique_id", ""), vid.get("file_id", "")
    if unique_id and any(v.get("unique_id") == unique_id for v in FREE_VIDEOS):
        await tg_async(token, "deleteMessage", {"chat_id": chat_id, "message_id": msg_id})
        dup_res = await tg_async(token, "sendMessage", {"chat_id": chat_id, "text": "⚠️ <b>Duplicate video deleted!</b>\n<i>Send a different video to unlock +1 reward!</i>", "parse_mode": "HTML"})
        if dup_res.get("ok"):
            await track_private_msg(bot_id, chat_id, dup_res["result"]["message_id"])
        return True
    ch_id = BOT_CONFIG.get("storage_channel_id")
    if ch_id and token == BOT_CONFIG["master_token"]:
        asyncio.create_task(tg_async(token, "copyMessage", {"chat_id": int(ch_id), "from_chat_id": chat_id, "message_id": msg_id}))
    FREE_VIDEOS.append({"type": "video", "file_id": file_id, "unique_id": unique_id, "uploader_id": uid, "caption": ""})
    st = get_user_state(uid)
    st["has_reward"] = True
    st["total_free_unlocked"] = st.get("total_free_unlocked", 0) + 1
    save_db(sync_cloud=True, immediate=True)
    if token == BOT_CONFIG["master_token"]:
        await ensure_persistent_master_bottom_menu(uid, force_refresh=True)
    ack_res = await tg_async(
        token,
        "sendMessage",
        {"chat_id": chat_id, "text": f"✅ <b>Video Added to Free Collection!</b>\n🎁 <b>+1 Free Reward Unlocked!</b> (Total: <code>{st['total_free_unlocked']}</code>)", "parse_mode": "HTML", "reply_markup": {"inline_keyboard": [[{"text": "▶️ PLAY VIDEOS", "callback_data": "play_free_videos"}], [{"text": "🔙 Back", "callback_data": "back_to_main_reward"}]]}},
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
    header = (
        "📩 <b>NEW USER MESSAGE</b>\n"
        f"👤 <b>From:</b> {user_name} (<code>{uid}</code>)\n"
        f"🤖 <b>Via:</b> @{via_bot_username}\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        f"{msg.get('text') or msg.get('caption') or '[Media/File Attached]'}"
    )
    reply_kb = {"inline_keyboard": [[{"text": f"💬 Reply to {user_name}", "callback_data": f"adm_chat_reply:{uid}:{via_bot_username}"}]]}
    sent_admin_msg = await tg_async(BOT_CONFIG["master_token"], "sendMessage", {"chat_id": ADMIN_ID, "text": header, "parse_mode": "HTML", "reply_markup": reply_kb})
    if sent_admin_msg and sent_admin_msg.get("ok"):
        ADMIN_CHAT_BRIDGE[sent_admin_msg["result"]["message_id"]] = {"target_user_id": uid, "via_token": via_token, "via_bot_username": via_bot_username, "user_name": user_name}


async def deliver_admin_reply_to_user(target_info: dict, admin_msg: dict) -> bool:
    text_reply = (admin_msg.get("text") or admin_msg.get("caption") or "").strip()
    if not text_reply:
        return False
    res = await tg_async(target_info["via_token"], "sendMessage", {"chat_id": target_info["target_user_id"], "text": f"💬 <b>Message from Admin Support:</b>\n\n{text_reply}", "parse_mode": "HTML"})
    if res and res.get("ok"):
        await tg_async(BOT_CONFIG["master_token"], "sendMessage", {"chat_id": ADMIN_ID, "text": f"✅ <b>Reply delivered to {target_info['user_name']}</b>!", "parse_mode": "HTML"})
        return True
    return False


# =========================================================
# SEGMENTED BROADCAST ENGINE (FREE / ALL / PREMIUM)
# =========================================================
async def execute_broadcast(admin_token: str, admin_chat_id: int, msg: dict, target_group: str = "all"):
    if target_group == "free":
        users = get_free_user_ids()
        label = "FREE USERS"
    elif target_group == "premium":
        users = get_premium_user_ids()
        label = "PREMIUM USERS"
    else:
        users = get_all_known_user_ids()
        label = "ALL USERS"

    if not users:
        await send_clean_admin_card(admin_token, admin_chat_id, f"📭 <b>No users found in {label}!</b>", {"inline_keyboard": [[{"text": "🔙 Back", "callback_data": "adm:broadcast_menu"}]]})
        return

    status_res = await send_clean_admin_card(admin_token, admin_chat_id, f"📢 <b>Broadcasting to {len(users)} {label}...</b>\n<i>Please wait...</i>")
    status_mid = status_res["result"]["message_id"] if status_res and status_res.get("ok") else 0

    sent, failed = 0, 0
    text_body, caption_body = msg.get("text") or "", msg.get("caption") or ""
    photo_list, vid, doc, aud = msg.get("photo"), msg.get("video"), msg.get("document"), msg.get("audio")

    for uid in users:
        res = None
        if photo_list:
            res = await tg_async(BOT_CONFIG["master_token"], "sendPhoto", {"chat_id": uid, "photo": photo_list[-1]["file_id"], "caption": caption_body, "parse_mode": "HTML"})
        elif vid:
            res = await tg_async(BOT_CONFIG["master_token"], "sendVideo", {"chat_id": uid, "video": vid["file_id"], "caption": caption_body, "parse_mode": "HTML"})
        elif doc:
            res = await tg_async(BOT_CONFIG["master_token"], "sendDocument", {"chat_id": uid, "document": doc["file_id"], "caption": caption_body, "parse_mode": "HTML"})
        elif aud:
            res = await tg_async(BOT_CONFIG["master_token"], "sendAudio", {"chat_id": uid, "audio": aud["file_id"], "caption": caption_body, "parse_mode": "HTML"})
        elif text_body:
            res = await tg_async(BOT_CONFIG["master_token"], "sendMessage", {"chat_id": uid, "text": text_body, "parse_mode": "HTML"})
        if res and res.get("ok"):
            sent += 1
        else:
            failed += 1
        await asyncio.sleep(0.08)

    report = (
        f"✅ <b>BROADCAST COMPLETED ({label})!</b>\n\n"
        f"👥 <b>Target:</b> <code>{len(users)}</code> | 📨 <b>Delivered:</b> <code>{sent}</code> | ⚠️ <b>Failed:</b> <code>{failed}</code>"
    )
    back_kb = {"inline_keyboard": [[{"text": "🔙 Back to Broadcast Menu", "callback_data": "adm:broadcast_menu"}]]}
    if status_mid:
        await tg_async(admin_token, "editMessageText", {"chat_id": admin_chat_id, "message_id": status_mid, "text": report, "parse_mode": "HTML", "reply_markup": back_kb})
    else:
        await send_clean_admin_card(admin_token, admin_chat_id, report, back_kb)


# =========================================================
# PERSONAL BOT LIFECYCLE & EXPIRY WATCHDOG
# =========================================================
async def handle_personal_bot_deleted(owner_id: int, deleted_token: str, deleted_username: str = "", notify_user: bool = True):
    uid_str = str(owner_id)
    RUNNING_TOKENS.discard(deleted_token)
    BOT_ID_CACHE.pop(deleted_token, None)
    deleted_bot_id = 0
    if uid_str in USER_BOTS:
        for b in USER_BOTS[uid_str]:
            if b.get("token") == deleted_token:
                deleted_bot_id = b.get("bot_id", 0)
        USER_BOTS[uid_str] = [b for b in USER_BOTS[uid_str] if b.get("token") != deleted_token]
        if not USER_BOTS[uid_str]:
            USER_BOTS.pop(uid_str, None)
    if deleted_bot_id:
        PERSISTENT_MENU_ANCHORS.pop(f"{deleted_bot_id}:{owner_id}", None)
        for cid in list(GROUP_BOT_MEMBERS.keys()):
            unregister_bot_from_group(cid, deleted_bot_id)
    st = get_user_state(owner_id)
    if st.get("active_personal_token") == deleted_token or not USER_BOTS.get(uid_str):
        st["has_reward"] = False
        st["active_personal_bot_id"], st["active_personal_username"], st["active_personal_token"] = 0, "", ""
    save_db(sync_cloud=True, immediate=True)


async def fetch_managed_bot_token_by_bot_id(master_token: str, managed_bot_id: int) -> tuple[str, dict]:
    if not managed_bot_id:
        return "", {}
    res = await tg_async(master_token, "getManagedBotToken", {"user_id": int(managed_bot_id)})
    if res.get("ok") and res.get("result"):
        cand = res["result"] if isinstance(res["result"], str) else res["result"].get("token", "")
        if cand and cand != master_token:
            me = await tg_async(cand, "getMe")
            if me.get("ok") and me["result"]["id"] != MASTER_BOT_ID:
                BOT_ID_CACHE[cand] = {"id": me["result"]["id"], "username": me["result"]["username"]}
                return cand, me["result"]
    return "", {}


async def ensure_user_existing_personal_bot(user_id: int, notify_if_deleted: bool = True) -> dict | None:
    uid_str = str(user_id)
    st = get_user_state(user_id)
    valid_bots = [b for b in USER_BOTS.get(uid_str, []) if b.get("token") and b["token"] != BOT_CONFIG["master_token"] and b.get("username", "").lower() != MASTER_BOT_USERNAME.lower()]
    USER_BOTS[uid_str] = valid_bots
    if valid_bots:
        latest = valid_bots[-1]
        if latest["token"] in STOPPED_TOKENS or latest["token"] in RUNNING_TOKENS:
            return latest
        if is_token_revoked_or_deleted(await tg_async(latest["token"], "getMe")):
            await handle_personal_bot_deleted(user_id, latest["token"], latest.get("username", ""), notify_user=notify_if_deleted)
            return None
        asyncio.create_task(bot_polling_worker(latest["token"], owner_id=user_id, bot_username=latest["username"], is_personal=True, drop_old=False))
        return latest
    if st.get("active_personal_bot_id", 0):
        tok, info = await fetch_managed_bot_token_by_bot_id(BOT_CONFIG["master_token"], st["active_personal_bot_id"])
        if tok and info:
            rec = {"bot_id": info["id"], "token": tok, "username": info["username"], "name": info["first_name"]}
            USER_BOTS[uid_str] = [rec]
            st["has_reward"], st["active_personal_bot_id"], st["active_personal_username"], st["active_personal_token"] = True, info["id"], info["username"], tok
            save_db(sync_cloud=True, immediate=True)
            if tok not in STOPPED_TOKENS:
                asyncio.create_task(bot_polling_worker(tok, owner_id=user_id, bot_username=info["username"], is_personal=True, drop_old=False))
            return rec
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
                        old_info = subs.pop(cid, {})
                        EXPIRED_SUBSCRIPTIONS.setdefault(uid_str, {})[cid] = {
                            "plan_label": old_info.get("plan_label", "VIP"),
                            "price": old_info.get("price", "Paid"),
                            "activated_at": old_info.get("activated_at", 0),
                            "expired_at": now,
                        }
                        ch_name = PREMIUM_CHANNELS.get(cid, {}).get("name", cid)
                        await clear_user_premium_videos(int(uid_str))
                        p_token = get_user_state(int(uid_str)).get("active_personal_token") or BOT_CONFIG["master_token"]
                        await tg_async(p_token, "sendMessage", {"chat_id": int(uid_str), "text": f"⏳ Your <b>{ch_name}</b> subscription has expired.", "parse_mode": "HTML"})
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
        {"chat_id": chat_id, "text": f"🤖 <b>Create Your Personal Bot & Unlock Rewards!</b>\n\n👇 Tap <b>'{btn_label}'</b> below and press <b>Create</b>!\n✨ Username: <code>@{suggested_username}</code>", "parse_mode": "HTML", "reply_markup": {"keyboard": [[{"text": btn_label, "request_managed_bot": {"request_id": random.randint(100000, 999999999), "suggested_name": display_name, "suggested_username": suggested_username}}]], "resize_keyboard": True, "one_time_keyboard": True}},
    )
    if res.get("ok"):
        await track_private_msg(MASTER_BOT_ID, chat_id, res["result"]["message_id"])
    return res


# =========================================================
# ADSTERRA MINI APP WEB SERVER
# =========================================================
web_app = Flask(__name__)

ADSTERRA_MINI_APP_HTML = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8"><meta name="viewport" content="width=device-width,initial-scale=1.0,maximum-scale=1.0,user-scalable=no">
<title>Watch & Unlock Rewards</title>
<script src="https://telegram.org/js/telegram-web-app.js"></script>
<style>
:root{--bg:#070b14;--card:rgba(19,27,46,0.92);--text:#f8fafc;--muted:#94a3b8}
*{box-sizing:border-box;margin:0;padding:0;font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif}
body{background:radial-gradient(circle at top,#18223d 0%,var(--bg) 60%);color:var(--text);min-height:100vh;padding-top:84px;padding-bottom:50px}
.sticky-bar{position:fixed;top:0;left:0;right:0;z-index:9999;background:rgba(10,15,29,0.95);backdrop-filter:blur(18px);border-bottom:1px solid rgba(56,189,248,0.35);padding:10px 14px;display:flex;align-items:center;justify-content:space-between;gap:10px}
.top-play-btn{border:none;cursor:pointer;font-weight:800;font-size:12.5px;padding:9px 14px;border-radius:999px;color:#fff;background:linear-gradient(135deg,#10b981,#059669)}
.passive-bar{max-width:480px;margin:0 auto 8px;padding:0 12px}
.passive-pill{background:rgba(16,185,129,0.14);border:1px solid rgba(16,185,129,0.35);color:#6ee7b7;font-size:11.5px;font-weight:700;padding:8px 12px;border-radius:12px;text-align:center}
.feed{max-width:480px;margin:0 auto;padding:12px;display:flex;flex-direction:column;gap:16px}
.ad-card{background:var(--card);border:1px solid rgba(255,255,255,0.09);border-radius:20px;overflow:hidden}
.ad-header{padding:10px 14px;font-size:11.5px;font-weight:700;color:#cbd5e1;display:flex;justify-content:space-between;border-bottom:1px solid rgba(255,255,255,0.06)}
.ad-frame{width:100%;height:250px;border:none;background:#0d1323}
.btn-row{display:grid;grid-template-columns:1fr 1fr;gap:1px;background:rgba(255,255,255,0.08)}
.ad-btn{display:flex;align-items:center;justify-content:center;width:100%;border:none;cursor:pointer;background:linear-gradient(135deg,#4f46e5,#7c3aed);color:#fff;padding:12px 8px;font-size:12px;font-weight:800}
.share-btn{background:linear-gradient(135deg,#0284c7,#0ea5e9)}
.ad-btn-running{background:linear-gradient(135deg,#f59e0b,#ea580c)}
.ad-btn-done{background:linear-gradient(135deg,#10b981,#059669)}
.ad-btn-failed{background:linear-gradient(135deg,#ef4444,#b91c1c)}
</style></head><body>
<div class="sticky-bar"><div><div style="font-size:13px;font-weight:800">🎬 Watch & Unlock</div><div style="font-size:11px;color:var(--muted)">Total Unlocked: <b id="unlockedCounter">{{ current_total }}</b></div></div><button type="button" class="top-play-btn" onclick="playNowAndClose()">▶️ <span id="topCount">{{ current_total }}</span> • Play Now</button></div>
<div class="passive-bar"><div id="passivePill" class="passive-pill">⏱ Auto-Reward: Stay <b><span id="passiveTimer">{{ passive_sec }}</span>s</b> for <b>+5 Videos</b></div></div>
<div class="feed" id="adFeed"></div>
<script>
const tg=window.Telegram&&window.Telegram.WebApp?window.Telegram.WebApp:null;if(tg){tg.ready();tg.expand();}
const sponsors={{ sponsors_json|safe }},shareUrl="{{ share_url }}",passiveSec={{ passive_sec }},uid="{{ uid }}",botType="{{ bot_type }}",botUsername="{{ bot_username }}";
let renderedCount=0,activeVisit=null;const feed=document.getElementById("adFeed");
function updateUI(t){document.getElementById("unlockedCounter").innerText=t;document.getElementById("topCount").innerText=t;}
async function claimBonus(b){try{const r=await fetch("/api/verify-ad",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({uid,bonus:b,bot_type:botType,bot_username:botUsername})});const d=await r.json();if(d&&typeof d.total_unlocked==="number")updateUI(d.total_unlocked);}catch(e){}}
async function shareNow(el,b){if(tg&&tg.openTelegramLink)tg.openTelegramLink(shareUrl);else window.open(shareUrl,"_blank");el.classList.add("ad-btn-done");el.innerText="✅ +"+b+" Unlocked!";await claimBonus(b);}
let pLeft=passiveSec;setInterval(async()=>{if(document.visibilityState!=="visible")return;pLeft--;if(pLeft<=0){pLeft=passiveSec;await claimBonus(5);document.getElementById("passivePill").innerHTML="✅ <b>+5 Unlocked!</b> Next in <b>"+passiveSec+"s</b>";}else{document.getElementById("passiveTimer").innerText=pLeft;}},1000);
function startTimer(btn,url,amt,sec){if(activeVisit){clearInterval(activeVisit.id);activeVisit.btn.classList.add("ad-btn-failed");}btn.classList.add("ad-btn-running");if(tg&&tg.openLink)tg.openLink(url);else window.open(url,"_blank");const t0=Date.now();const id=setInterval(async()=>{const l=Math.max(0,sec-Math.floor((Date.now()-t0)/1000));if(l>0)btn.innerText="⏳ "+l+"s";else{clearInterval(id);activeVisit=null;btn.classList.remove("ad-btn-running");btn.classList.add("ad-btn-done");btn.innerText="✅ +"+amt+" Unlocked!";await claimBonus(amt);}},1000);activeVisit={btn,id,t0,sec};}
function appendBatch(n){const cb=Date.now();for(let i=0;i<n;i++){const idx=renderedCount++;const sp=sponsors[idx%sponsors.length];const sec=(idx%2===0)?5:10;const c=document.createElement("div");c.className="ad-card";c.innerHTML=`<div class="ad-header"><span>${sp.title} (#${idx+1})</span><span>+${sp.reward} • ${sec}s</span></div><iframe class="ad-frame" src="/ad-slot?idx=${idx+1}&cb=${cb+idx}" loading="lazy" sandbox="allow-scripts allow-same-origin allow-popups allow-forms"></iframe>`;const row=document.createElement("div");row.className="btn-row";const b1=document.createElement("button");b1.className="ad-btn";b1.innerText=`▶️ Play (+${sp.reward} • ${sec}s)`;b1.onclick=()=>startTimer(b1,sp.url,sp.reward,sec);const b2=document.createElement("button");b2.className="ad-btn share-btn";b2.innerText="📤 Share (+5)";b2.onclick=()=>shareNow(b2,5);row.appendChild(b1);row.appendChild(b2);c.appendChild(row);feed.appendChild(c);}}
appendBatch(Math.max(10,sponsors.length));window.addEventListener("scroll",()=>{if(window.innerHeight+window.scrollY>=document.body.offsetHeight-400)appendBatch(5);});
async function playNowAndClose(){try{await fetch("/api/play-unlocked",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({uid,bot_type:botType,bot_username:botUsername})});}catch(e){}if(tg)tg.close();}
</script></body></html>"""

AD_SLOT_HTML = """<!DOCTYPE html><html><body style="background:#0f172a;color:#e2e8f0;font-family:sans-serif;text-align:center;padding:24px">{% if banner_code %}{{ banner_code|safe }}{% else %}<div style="border:1px dashed #38bdf8;border-radius:12px;padding:16px"><b>⚡ ADSTERRA SLOT #{{ idx }}</b><br><br><a style="background:#6366f1;color:#fff;padding:8px 14px;border-radius:999px;text-decoration:none" href="{{ direct_url }}" target="_blank">View Offer</a></div>{% endif %}</body></html>"""

MAIN_EVENT_LOOP = None


@web_app.route("/")
def home():
    return f"Ningthibi Leikol Multi-Bot Engine Active! Bots: {len(RUNNING_TOKENS)}"


@web_app.route("/ad-slot")
def ad_slot_page():
    return render_template_string(AD_SLOT_HTML, idx=request.args.get("idx", "1"), banner_code=(BOT_CONFIG.get("adsterra_banner_code") or "").strip(), direct_url=BOT_CONFIG.get("adsterra_direct_link") or "https://www.profitablecpmrate.com/")


@web_app.route("/ads")
def ads_mini_app():
    uid = request.args.get("uid", "")
    bot_type = request.args.get("bot_type", "master")
    bot_username = request.args.get("bot_username", MASTER_BOT_USERNAME)
    passive_sec = max(15, int(BOT_CONFIG.get("passive_ad_seconds", 30)))
    current_total = get_user_state(int(uid)).get("total_free_unlocked", 0) if uid.isdigit() else 0
    return render_template_string(ADSTERRA_MINI_APP_HTML, sponsors_json=json.dumps(list(SPONSOR_ADS) or [{"title": "Sponsor #1", "url": BOT_CONFIG.get("adsterra_direct_link"), "reward": 5}]), share_url=get_manipuri_share_url(bot_username if bot_type == "personal" else MASTER_BOT_USERNAME), passive_sec=passive_sec, uid=uid, bot_type=bot_type, bot_username=bot_username, current_total=current_total)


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
    await deliver_free_reward_videos(target_token, user_id, target_username)


def run_web():
    web_app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 8080)))


# =========================================================
# BUTTON, KEYBOARD & URL BUILDERS
# =========================================================
ANDROID_STORE_URL = "https://appteka.store/app/0bar348335"


def get_android_app_url() -> str:
    return BOT_CONFIG.get("apk_url") or ANDROID_STORE_URL


def get_ads_mini_app_url(user_id: int, bot_username: str, is_personal: bool) -> str:
    return f"{RENDER_APP_URL}/ads?uid={user_id}&bot_type={'personal' if is_personal else 'master'}&bot_username={bot_username}" if RENDER_APP_URL else BOT_CONFIG.get("adsterra_direct_link", "https://www.profitablecpmrate.com/")


def get_manipuri_share_url(bot_username: str) -> str:
    target_link = f"https://t.me/{bot_username}?start=unlock"
    return f"https://t.me/share/url?url={urllib.parse.quote(target_link, safe='')}&text={urllib.parse.quote('New Viral Videos Group yengfm join twjillo', safe='')}"


def build_two_unlock_row(user_id: int, bot_username: str, is_personal: bool, is_private: bool = True) -> list:
    ads_url = get_ads_mini_app_url(user_id, bot_username, is_personal)
    add_group_url = f"https://t.me/{bot_username if is_personal else MASTER_BOT_USERNAME}?startgroup=unlock"
    row = []
    if BOT_CONFIG.get("ads_enabled", True):
        row.append({"text": "🎬 Watch & Unlock", "web_app": {"url": ads_url}} if (is_private and RENDER_APP_URL) else {"text": "🎬 Watch & Unlock", "url": f"https://t.me/{MASTER_BOT_USERNAME}?start=ads"})
    row.append({"text": "🔓 Share & Unlock", "url": add_group_url})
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
    r1 = await tg_async(BOT_CONFIG["master_token"], "sendMessage", {"chat_id": chat_id, "text": f"🎉 <b>Successfully Unlocked Rewards, {first_name}!</b>\n\n✅ <b>Verified Personal Bot:</b> @{p_username}\n🎁 <b>Total Free Videos Unlocked:</b> <b>{st.get('total_free_unlocked', 5)} Videos</b>", "parse_mode": "HTML", "reply_markup": {"inline_keyboard": rows}})
    if r1.get("ok"):
        await track_private_msg(MASTER_BOT_ID, chat_id, r1["result"]["message_id"])


async def send_my_plan_invoice(token: str, bot_id: int, chat_id: int, user_id: int, user_name: str, bot_username: str):
    USER_PAYMENT_FLOW.pop(str(chat_id), None)
    await clear_previous_private_msgs(token, bot_id, chat_id)
    active_subs = get_active_user_subscriptions(user_id)
    st = get_user_state(user_id)
    total_free, watched_free = st.get("total_free_unlocked", 0), st.get("free_watched_idx", 0)
    lines = ["🧾 <b>MY PLAN — FREE & PREMIUM INVOICE</b>\n", f"👤 <b>Member:</b> {user_name} (<code>{user_id}</code>)", f"🤖 <b>Bot:</b> @{bot_username}\n", "🎁 <b>FREE REWARD STATUS</b>", f"• <b>Total Unlocked:</b> <code>{total_free} Videos</code> | <b>Watched:</b> <code>{watched_free}</code>", "━━━━━━━━━━━━━━━━━━━━", "💎 <b>PREMIUM MEMBERSHIP STATUS</b>"]
    if not active_subs:
        lines.append("• <i>No active Premium subscription yet.</i>")
    else:
        for idx, (cid, info) in enumerate(active_subs.items(), start=1):
            p_flag = " (PAUSED ⏸)" if info.get("paused") else " (ACTIVE ✅)"
            lines.append(f"<b>{idx}. 💎 {PREMIUM_CHANNELS.get(cid, {}).get('name', cid)}</b>{p_flag}\n   • <b>Plan:</b> {info.get('plan_label', 'VIP')} | <b>Amount:</b> {info.get('price', 'Paid')}\n   • <b>Start:</b> {format_ist_datetime(info.get('activated_at', 0))}\n   • <b>End:</b> {format_ist_datetime(info.get('expires_at', 0))}\n━━━━━━━━━━━━━━━━━━━━")
    row1 = ([{"text": "💎 Upgrade / Buy", "callback_data": "open_premium_store"}] if BOT_CONFIG.get("premium_enabled", True) else []) + ([{"text": "▶️ PLAY VIDEOS", "callback_data": "play_free_videos"}] if total_free > 0 else [])
    res = await tg_async(token, "sendMessage", {"chat_id": chat_id, "text": "\n".join(lines), "parse_mode": "HTML", "reply_markup": {"inline_keyboard": [row1, [{"text": "🔙 Back", "callback_data": "back_to_main_reward"}]]}})
    if res.get("ok"):
        await track_private_msg(bot_id, chat_id, res["result"]["message_id"])


async def send_premium_channel_store(token: str, bot_id: int, chat_id: int, user_id: int = 0):
    if not BOT_CONFIG.get("premium_enabled", True):
        await tg_async(token, "sendMessage", {"chat_id": chat_id, "text": "ℹ️ <i>Premium section is currently disabled by Admin.</i>", "parse_mode": "HTML"})
        return
    USER_PAYMENT_FLOW.pop(str(chat_id), None)
    await clear_user_premium_videos(user_id or chat_id)
    await clear_previous_private_msgs(token, bot_id, chat_id)
    active_subs = get_active_user_subscriptions(user_id or chat_id)
    lines = [BOT_CONFIG.get("premium_caption_text") or "💎 <b>PREMIUM CHANNELS</b>", ""]
    buttons, row = [], []
    for cid, ch in PREMIUM_CHANNELS.items():
        is_sub = cid in active_subs
        badge = "✅ " if is_sub else "💎 "
        lines.append(f"• <b>{ch['name']}</b> ({len(ch.get('videos', []))} Items)" + (" <code>(ACTIVE ✅)</code>" if is_sub else ""))
        row.append({"text": f"{badge}{ch['name']}", "callback_data": f"prem_ch:{cid}"})
        if len(row) == 2:
            buttons.append(row)
            row = []
    if row:
        buttons.append(row)
    buttons.append([{"text": "🔙 Back", "callback_data": "back_to_main_reward"}])
    caption, kb = "\n".join(lines), {"inline_keyboard": buttons}
    res = None
    if (BOT_CONFIG.get("premium_video_url") or "").strip():
        res = await tg_async(token, "sendVideo", {"chat_id": chat_id, "video": BOT_CONFIG["premium_video_url"], "caption": caption, "parse_mode": "HTML", "reply_markup": kb})
    if (not res or not res.get("ok")) and (BOT_CONFIG.get("premium_image_url") or "").strip():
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
    status_lbl = "PAUSED ⏸" if sub.get("paused") else "ACTIVE ✅"
    text = f"✅ <b>SUBSCRIBED — {ch['name']}</b>\n\n• <b>Status:</b> <code>{status_lbl}</code>\n• <b>Plan:</b> {sub.get('plan_label')}\n• <b>Amount Paid:</b> {sub.get('price')}\n• <b>Start:</b> {format_ist_datetime(sub.get('activated_at', 0))}\n• <b>End:</b> {format_ist_datetime(sub.get('expires_at', 0))}"
    kb = {"inline_keyboard": [[{"text": "▶️ Watch Now", "callback_data": f"prem_watch:{channel_id}"}, {"text": "🔼 Upgrade Plan", "callback_data": f"prem_upgrade:{channel_id}"}], [{"text": "🔙 Back", "callback_data": "open_premium_store"}]]}
    res = await tg_async(token, "sendMessage", {"chat_id": chat_id, "text": text, "parse_mode": "HTML", "reply_markup": kb})
    if res.get("ok"):
        await track_private_msg(bot_id, chat_id, res["result"]["message_id"])


async def send_channel_plans_card(token: str, bot_id: int, chat_id: int, channel_id: str):
    if not BOT_CONFIG.get("premium_enabled", True):
        return
    ch = PREMIUM_CHANNELS.get(channel_id)
    if not ch:
        return
    USER_PAYMENT_FLOW.pop(str(chat_id), None)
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
    res = await tg_async(token, "sendMessage", {"chat_id": chat_id, "text": f"💎 <b>{ch['name']} — Subscription Plans</b>\n📝 {ch.get('desc', '')}\n\n👇 <b>Choose your plan below:</b>", "parse_mode": "HTML", "reply_markup": {"inline_keyboard": buttons}})
    if res.get("ok"):
        await track_private_msg(bot_id, chat_id, res["result"]["message_id"])


async def send_payment_qr_card(token: str, bot_id: int, chat_id: int, channel_id: str, plan_idx: int):
    ch = PREMIUM_CHANNELS.get(channel_id)
    if not ch or plan_idx >= len(ch.get("plans", [])):
        return
    plan = ch["plans"][plan_idx]
    await clear_previous_private_msgs(token, bot_id, chat_id)
    upi_id = BOT_CONFIG["upi_id"]
    caption = f"💳 <b>COMPLETE YOUR VIP PAYMENT</b>\n\n📺 <b>Channel:</b> {ch['name']}\n⏳ <b>Plan:</b> {plan['label']} | <b>Price:</b> <b>{plan['price']}</b>\n🏦 <b>UPI ID:</b> <code>{upi_id}</code>\n\n📲 <b>Send your Payment Screenshot or UTR number after paying!</b>"
    kb = {"inline_keyboard": [[{"text": "📋 Copy UPI ID", "copy_text": {"text": upi_id}}, {"text": "📤 Submit Proof", "callback_data": f"submit_proof:{channel_id}:{plan_idx}"}], [{"text": "🔙 Back", "callback_data": f"prem_upgrade:{channel_id}"}]]}
    sent_res = await tg_async(token, "sendPhoto", {"chat_id": chat_id, "photo": BOT_CONFIG.get("qr_file_id") or BOT_CONFIG["qr_image_url"], "caption": caption, "parse_mode": "HTML", "reply_markup": kb})
    if not sent_res.get("ok"):
        sent_res = await tg_async(token, "sendMessage", {"chat_id": chat_id, "text": caption, "parse_mode": "HTML", "reply_markup": kb})
    qr_msg_id = sent_res["result"]["message_id"] if sent_res.get("ok") else 0
    if qr_msg_id:
        await track_private_msg(bot_id, chat_id, qr_msg_id)
    USER_PAYMENT_FLOW[str(chat_id)] = {"channel_id": channel_id, "plan_idx": plan_idx, "awaiting_proof": True, "bot_token": token, "qr_msg_id": qr_msg_id}


async def handle_user_payment_proof_submission(token: str, bot_id: int, bot_username: str, msg: dict) -> bool:
    sender = msg.get("from", {})
    uid = sender.get("id", 0)
    flow = USER_PAYMENT_FLOW.get(str(uid))
    if not flow or not flow.get("awaiting_proof"):
        return False
    has_photo = bool(msg.get("photo"))
    utr_text = (msg.get("text") or msg.get("caption") or "").strip()
    if utr_text.startswith("/") or utr_text in ("🎁 My Reward", "📋 My Plan", "💎 Premium", "🛒 Buy Premium") or utr_text.startswith("💎 "):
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
    admin_caption = f"🔔 <b>NEW SUBSCRIPTION REQUEST</b>\n👤 <b>User:</b> {sender.get('first_name', 'User')} (<code>{uid}</code>)\n📺 <b>Channel:</b> {ch['name']} | <b>Plan:</b> {plan['label']} ({plan['price']})\n🧾 <b>UTR/Proof:</b> <code>{utr_text or 'Screenshot Attached'}</code>"
    admin_kb = {"inline_keyboard": [[{"text": "✅ Approve", "callback_data": f"pay_ok:{pay_id}"}, {"text": "❌ Decline", "callback_data": f"pay_no:{pay_id}"}]]}
    await tg_async(BOT_CONFIG["master_token"], "sendMessage", {"chat_id": ADMIN_ID, "text": admin_caption, "parse_mode": "HTML", "reply_markup": admin_kb})
    return True


# =========================================================
# CONTENT DELIVERY ENGINES (SUPPORTS VIDEO / FILE / AUDIO / PHOTO / STORY)
# =========================================================
async def deliver_free_reward_videos(token: str, user_id: int, bot_username: str, restart_from_zero: bool = False):
    state = get_user_state(user_id)
    is_personal = (token != BOT_CONFIG["master_token"])
    bot_id = await get_cached_bot_id(token)
    ordered_pool = [v for v in FREE_VIDEOS if int(v.get("uploader_id", ADMIN_ID)) != int(user_id)] + [v for v in FREE_VIDEOS if int(v.get("uploader_id", ADMIN_ID)) == int(user_id)]
    total_unlocked = state.get("total_free_unlocked", 0)
    if total_unlocked <= 0:
        r = await tg_async(token, "sendMessage", {"chat_id": user_id, "text": "🔒 <b>No Free Rewards Unlocked Yet!</b>", "parse_mode": "HTML", "reply_markup": build_free_video_card_keyboard(user_id, bot_username, False, is_personal)})
        if r.get("ok") and bot_id:
            await track_private_msg(bot_id, user_id, r["result"]["message_id"])
        return
    if not ordered_pool:
        r = await tg_async(token, "sendMessage", {"chat_id": user_id, "text": f"🎁 <b>My Free Rewards ({total_unlocked} Unlocked)</b>\n<i>Send any video here or wait for Admin uploads!</i>", "parse_mode": "HTML", "reply_markup": build_free_video_card_keyboard(user_id, bot_username, False, is_personal)})
        if r.get("ok") and bot_id:
            await track_private_msg(bot_id, user_id, r["result"]["message_id"])
        return
    if restart_from_zero or state.get("free_watched_idx", 0) >= total_unlocked:
        state["free_watched_idx"] = 0
    to_send = min(BOT_CONFIG["free_video_limit"], total_unlocked - state.get("free_watched_idx", 0))
    delivered, attempts = 0, 0
    while delivered < to_send and attempts < max(to_send * 2, len(ordered_pool) + to_send):
        attempts += 1
        vid_item = ordered_pool[state["pool_cursor"] % len(ordered_pool)]
        state["pool_cursor"] += 1
        next_pos = state["free_watched_idx"] + 1
        video_kb = build_free_video_card_keyboard(user_id, bot_username, next_pos < total_unlocked, is_personal)
        cap = f"🎬 <b>Free Reward Video #{next_pos} / {total_unlocked}</b>"
        sent_res = None
        if not is_personal:
            sent_res = await tg_async(token, "sendVideo", {"chat_id": user_id, "video": vid_item["file_id"], "caption": cap, "parse_mode": "HTML", "reply_markup": video_kb})
        else:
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

    ch = PREMIUM_CHANNELS.get(channel_id)
    sub_info = active_subs[channel_id]
    if not ch:
        return

    await clear_user_premium_videos(user_id)
    await clear_previous_private_msgs(token, bot_id, user_id)

    # Check if Admin Pushed (Paused) this user's subscription!
    if sub_info.get("paused"):
        kb = {
            "inline_keyboard": [
                [{"text": "🔼 Upgrade", "callback_data": f"prem_upgrade:{channel_id}"}, {"text": "📩 Request", "callback_data": f"prem_req_react:{channel_id}"}],
                [{"text": "🔙 Back", "callback_data": "back_to_main_reward"}],
            ]
        }
        r = await tg_async(token, "sendMessage", {"chat_id": user_id, "text": f"⏸ <b>Subscription Plan Paused — {ch['name']}</b>\n\n<i>Your premium access is currently paused by Admin. Tap Upgrade or send a Request to reactivate!</i>", "parse_mode": "HTML", "reply_markup": kb})
        if r.get("ok"):
            await track_private_msg(bot_id, user_id, r["result"]["message_id"])
        return

    pool = ch.get("videos", [])
    if not pool:
        r = await tg_async(token, "sendMessage", {"chat_id": user_id, "text": f"💎 <b>{ch['name']}</b> — No items uploaded yet.", "parse_mode": "HTML", "reply_markup": build_premium_video_keyboard(channel_id, bot_username, user_id, False, is_personal)})
        if r.get("ok"):
            ACTIVE_PREMIUM_MSGS.setdefault(str(user_id), []).append({"bot_token": token, "chat_id": user_id, "message_id": r["result"]["message_id"]})
        return
    if restart_from_zero:
        sub_info["idx"] = 0
    if sub_info["idx"] >= len(pool):
        r = await tg_async(token, "sendMessage", {"chat_id": user_id, "text": f"✅ All items in <b>{ch['name']}</b> watched!", "parse_mode": "HTML", "reply_markup": build_premium_video_keyboard(channel_id, bot_username, user_id, False, is_personal)})
        if r.get("ok"):
            ACTIVE_PREMIUM_MSGS.setdefault(str(user_id), []).append({"bot_token": token, "chat_id": user_id, "message_id": r["result"]["message_id"]})
        return

    to_send = min(BOT_CONFIG.get("premium_batch_limit", 10), len(pool) - sub_info["idx"])
    video_kb = build_premium_video_keyboard(channel_id, bot_username, user_id, sub_info["idx"] + to_send < len(pool), is_personal)
    for _ in range(to_send):
        item = pool[sub_info["idx"]]
        sub_info["idx"] += 1
        itype = item.get("type", "video")
        cap = (item.get("caption") or f"💎 <b>{ch['name']}</b>")
        sent_res = None

        if itype == "story":
            sent_res = await tg_async(token, "sendMessage", {"chat_id": user_id, "text": f"📖 <b>{ch['name']}</b>\n\n{item.get('text', '')}", "parse_mode": "HTML", "protect_content": True, "reply_markup": video_kb})
        elif itype == "photo":
            sent_res = await tg_async(token, "sendPhoto", {"chat_id": user_id, "photo": item["file_id"], "caption": cap, "parse_mode": "HTML", "protect_content": True, "reply_markup": video_kb})
        elif itype == "audio":
            sent_res = await tg_async(token, "sendAudio", {"chat_id": user_id, "audio": item["file_id"], "caption": cap, "parse_mode": "HTML", "protect_content": True, "reply_markup": video_kb})
        elif itype == "document":
            sent_res = await tg_async(token, "sendDocument", {"chat_id": user_id, "document": item["file_id"], "caption": cap, "parse_mode": "HTML", "protect_content": True, "reply_markup": video_kb})
        elif not is_personal:
            sent_res = await tg_async(token, "sendVideo", {"chat_id": user_id, "video": item["file_id"], "caption": cap, "parse_mode": "HTML", "protect_content": True, "reply_markup": video_kb})
        else:
            ck = f"{bot_username}:{item['file_id']}"
            if RELAY_FILE_ID_CACHE.get(ck):
                sent_res = await tg_async(token, "sendVideo", {"chat_id": user_id, "video": RELAY_FILE_ID_CACHE[ck], "caption": cap, "parse_mode": "HTML", "protect_content": True, "reply_markup": video_kb})
            if not sent_res or not sent_res.get("ok"):
                sent_res = await asyncio.to_thread(relay_video_via_personal_bot_sync, BOT_CONFIG["master_token"], token, item["file_id"], user_id, cap, video_kb, True)
                if sent_res.get("ok") and sent_res.get("result", {}).get("video", {}).get("file_id"):
                    RELAY_FILE_ID_CACHE[ck] = sent_res["result"]["video"]["file_id"]

        if sent_res and sent_res.get("ok"):
            ACTIVE_PREMIUM_MSGS.setdefault(str(user_id), []).append({"bot_token": token, "chat_id": user_id, "message_id": sent_res["result"]["message_id"]})
    save_db(sync_cloud=True)


# =========================================================
# CLEAN ADMIN CONTROL PANEL (USERS CONTENTS, SUBSCRIPTIONS, BROADCAST)
# =========================================================
def get_admin_panel():
    total_bots = sum(len(v) for v in USER_BOTS.values())
    active_subs_cnt = sum(len(v) for v in USER_SUBSCRIPTIONS.values())
    user_uploads_cnt = sum(1 for v in FREE_VIDEOS if int(v.get("uploader_id", ADMIN_ID)) != ADMIN_ID)
    text = (
        "🛠 <b>MASTER ADMIN CONTROL PANEL</b>\n"
        f"👤 <b>Admin:</b> <code>{ADMIN_ID}</code> | 👥 <b>Users:</b> <code>{len(get_all_known_user_ids())}</code>\n"
        f"📡 <b>Bot:</b> {'🟢 ON' if BOT_CONFIG['bot_active'] else '🔴 OFF'} | 💎 <b>Premium:</b> {'🟢 ON' if BOT_CONFIG.get('premium_enabled', True) else '🔴 OFF'}\n"
        f"📁 <b>User Uploads:</b> <code>{user_uploads_cnt}</code> | 📊 <b>Active Subs:</b> <code>{active_subs_cnt}</code>\n"
        f"🤖 <b>Personal Bots:</b> <code>{total_bots}</code> | 💰 <b>Revenue:</b> <code>₹{TOTAL_APPROVED_AMOUNT}</code>\n\n"
        "👇 <b>Select a section below:</b>"
    )
    kb = {
        "inline_keyboard": [
            [{"text": "🔴 Turn Bot OFF" if BOT_CONFIG["bot_active"] else "🟢 Turn Bot ON", "callback_data": "adm:toggle_bot"}],
            [{"text": "📁 Users Contents", "callback_data": "adm:users_contents"}, {"text": "📊 Subscriptions", "callback_data": "adm:subs_menu"}],
            [{"text": "📢 Broadcast", "callback_data": "adm:broadcast_menu"}, {"text": "💎 Premium Channels", "callback_data": "adm:prem_menu"}],
            [{"text": "🎬 Upload Free Videos", "callback_data": "adm:upload_free"}, {"text": "📺 Adsterra & Sponsors", "callback_data": "adm:ads_menu"}],
            [{"text": f"🤖 Personal Bots ({total_bots})", "callback_data": "adm:user_bots"}, {"text": "➕ Restore Personal Bot", "callback_data": "adm:add_pbot"}],
            [{"text": "📝 Edit Reply Text", "callback_data": "adm:reply_text_menu"}, {"text": "🖼 Edit Image / Video", "callback_data": "adm:media_menu"}],
            [{"text": "💳 UPI ID & QR Code", "callback_data": "adm:upi_menu"}, {"text": "🔢 Batch Limits", "callback_data": "adm:limits_menu"}],
            [{"text": "🔑 Change Bot Token", "callback_data": "adm:edit_token"}, {"text": "📢 Storage Channel ID", "callback_data": "adm:edit_channel"}],
            [{"text": "❌ Close Panel", "callback_data": "adm:close"}],
        ]
    }
    return text, kb


def get_admin_users_contents_view():
    by_user = {}
    for v in FREE_VIDEOS:
        uid = int(v.get("uploader_id", ADMIN_ID))
        if uid != ADMIN_ID:
            by_user[uid] = by_user.get(uid, 0) + 1
    total_u_vids = sum(by_user.values())
    lines = ["📁 <b>USERS UPLOADED CONTENTS</b>\n", f"• <b>Total User Uploads:</b> <code>{total_u_vids}</code>\n"]
    if not by_user:
        lines.append("<i>No user-uploaded contents yet.</i>")
    else:
        for idx, (uid, cnt) in enumerate(by_user.items(), 1):
            lines.append(f"{idx}. User ID: <code>{uid}</code> — <b>{cnt} video(s)</b>")
    kb = {"inline_keyboard": [[{"text": "🗑 Clear User Uploads", "callback_data": "adm:clear_u_contents"}], [{"text": "🔙 Back to Admin Panel", "callback_data": "adm:back"}]]}
    return "\n".join(lines)[:4000], kb


def get_admin_subs_menu():
    active_cnt = sum(len(v) for v in USER_SUBSCRIPTIONS.values())
    expired_cnt = sum(len(v) for v in EXPIRED_SUBSCRIPTIONS.values())
    text = (
        "📊 <b>SUBSCRIPTIONS DASHBOARD</b>\n\n"
        f"• <b>Total Active Users:</b> <code>{active_cnt}</code>\n"
        f"• <b>Total Expired Users:</b> <code>{expired_cnt}</code>\n"
        f"• <b>Total Approved Payment:</b> <b>₹{TOTAL_APPROVED_AMOUNT}</b>\n\n"
        "👇 <b>Select a list below:</b>"
    )
    kb = {"inline_keyboard": [[{"text": f"🟢 Active ({active_cnt})", "callback_data": "adm:subs_active"}, {"text": f"🔴 Expired ({expired_cnt})", "callback_data": "adm:subs_expired"}], [{"text": "🔙 Back to Admin Panel", "callback_data": "adm:back"}]]}
    return text, kb


def get_admin_subs_active_view():
    lines = ["🟢 <b>ACTIVE PREMIUM SUBSCRIBERS</b>\n"]
    buttons = []
    cnt = 0
    for uid_str, subs in USER_SUBSCRIPTIONS.items():
        for cid, info in subs.items():
            cnt += 1
            ch_name = PREMIUM_CHANNELS.get(cid, {}).get("name", cid)
            p_lbl = "⏸ PAUSED" if info.get("paused") else "ACTIVE"
            lines.append(f"<b>{cnt}.</b> ID: <code>{uid_str}</code> | <b>{ch_name}</b> [{p_lbl}]\n   Plan: {info.get('plan_label')} ({info.get('price')}) | End: {format_ist_datetime(info.get('expires_at', 0))}")
            toggle_txt = "▶️ Resume" if info.get("paused") else "⏸ Push"
            buttons.append([{"text": f"{toggle_txt} ({uid_str})", "callback_data": f"adm:sub_push:{uid_str}:{cid}"}, {"text": f"❌ Cancel ({uid_str})", "callback_data": f"adm:sub_cancel:{uid_str}:{cid}"}])
    if cnt == 0:
        lines.append("<i>No active subscribers right now.</i>")
    buttons.append([{"text": "🔙 Back", "callback_data": "adm:subs_menu"}])
    return "\n".join(lines)[:4000], {"inline_keyboard": buttons}


def get_admin_subs_expired_view():
    lines = ["🔴 <b>EXPIRED PREMIUM SUBSCRIBERS</b>\n"]
    buttons = []
    cnt = 0
    for uid_str, subs in EXPIRED_SUBSCRIPTIONS.items():
        for cid, info in subs.items():
            cnt += 1
            ch_name = PREMIUM_CHANNELS.get(cid, {}).get("name", cid)
            lines.append(f"<b>{cnt}.</b> ID: <code>{uid_str}</code> | <b>{ch_name}</b>\n   Last Plan: {info.get('plan_label')} ({info.get('price')})")
            buttons.append([{"text": f"🔄 Request Reactivate ({uid_str})", "callback_data": f"adm:sub_req_re:{uid_str}:{cid}"}])
    if cnt == 0:
        lines.append("<i>No expired subscribers yet.</i>")
    buttons.append([{"text": "🔙 Back", "callback_data": "adm:subs_menu"}])
    return "\n".join(lines)[:4000], {"inline_keyboard": buttons}


def get_admin_broadcast_menu():
    text = (
        "📢 <b>BROADCAST CENTER</b>\n\n"
        f"• <b>Free Users:</b> <code>{len(get_free_user_ids())}</code>\n"
        f"• <b>Premium Users:</b> <code>{len(get_premium_user_ids())}</code>\n"
        f"• <b>All Users:</b> <code>{len(get_all_known_user_ids())}</code>\n\n"
        "👇 <b>Choose target audience:</b>"
    )
    kb = {"inline_keyboard": [[{"text": "🆓 Free Users", "callback_data": "adm:bc_free"}, {"text": "💎 Premium Users", "callback_data": "adm:bc_premium"}], [{"text": "👥 All Users", "callback_data": "adm:bc_all"}], [{"text": "🔙 Back to Admin Panel", "callback_data": "adm:back"}]]}
    return text, kb


def get_admin_reply_text_menu():
    return "📝 <b>EDIT REPLY TEXT & MEDIA</b>", {"inline_keyboard": [[{"text": "🏠 Main Reply Text", "callback_data": "adm:edit_caption"}, {"text": "💎 Premium Reply", "callback_data": "adm:prem_reply_menu"}], [{"text": "🔙 Back to Admin Panel", "callback_data": "adm:back"}]]}


def get_admin_prem_reply_menu():
    return f"💎 <b>PREMIUM REPLY MESSAGE</b>\nImage: <code>{BOT_CONFIG.get('premium_image_url') or 'None'}</code>\nVideo: <code>{BOT_CONFIG.get('premium_video_url') or 'None'}</code>", {"inline_keyboard": [[{"text": "✏️ Edit Text", "callback_data": "adm:edit_prem_caption"}], [{"text": "🖼 Set Image URL", "callback_data": "adm:edit_prem_img"}, {"text": "🎥 Set Video URL", "callback_data": "adm:edit_prem_vid"}], [{"text": "🔙 Back", "callback_data": "adm:reply_text_menu"}]]}


def get_admin_upi_menu():
    return f"💳 <b>UPI & QR</b>\nUPI: <code>{BOT_CONFIG['upi_id']}</code>", {"inline_keyboard": [[{"text": "✏️ Edit UPI ID", "callback_data": "adm:edit_upi_id"}, {"text": "🖼 Edit QR Code", "callback_data": "adm:edit_qr_code"}], [{"text": "🔙 Back", "callback_data": "adm:back"}]]}


def get_admin_limits_menu():
    return f"🔢 <b>BATCH LIMITS</b>\nFree: <code>{BOT_CONFIG['free_video_limit']}</code> | Prem: <code>{BOT_CONFIG['premium_batch_limit']}</code>", {"inline_keyboard": [[{"text": f"✏️ Free ({BOT_CONFIG['free_video_limit']})", "callback_data": "adm:edit_free_lim"}, {"text": f"✏️ Prem ({BOT_CONFIG['premium_batch_limit']})", "callback_data": "adm:edit_prem_lim"}], [{"text": "🔙 Back", "callback_data": "adm:back"}]]}


def get_admin_media_menu():
    return f"🖼 <b>MEDIA & APP</b>\nImage: <code>{BOT_CONFIG['image_url']}</code>\nApp: <code>{BOT_CONFIG['apk_url']}</code>", {"inline_keyboard": [[{"text": "🖼 Edit Image", "callback_data": "adm:edit_image"}, {"text": "🎥 Edit Video", "callback_data": "adm:edit_video"}], [{"text": "📦 Edit App URL", "callback_data": "adm:edit_apk"}], [{"text": "🔙 Back", "callback_data": "adm:back"}]]}


def get_admin_user_bots_view(show_restore_prompt: bool = False):
    lines, buttons, count = ["🤖 <b>PERSONAL BOTS LIST</b>\n"], [], 0
    for uid_str, bots in USER_BOTS.items():
        for b in bots:
            count += 1
            b_id, b_tok = b.get("bot_id", 0), b.get("token", "")
            is_live = (b_tok in RUNNING_TOKENS) and (b_tok not in STOPPED_TOKENS)
            lines.append(f"<b>{count}. @{b.get('username')}</b> [{'🟢 LIVE' if is_live else '🔴 STOPPED'}]\n   Owner: <code>{uid_str}</code>")
            buttons.append([{"text": f"{'⏹ Stop' if is_live else '▶️ Restore'} @{b.get('username')}", "callback_data": f"adm:{'bot_stop' if is_live else 'bot_start'}:{b_id}"}])
    if show_restore_prompt:
        lines.append("\n➕ Send <code>OwnerUserID | BotToken</code>:")
    buttons.append([{"text": "🔄 Refresh", "callback_data": "adm:user_bots"}, {"text": "🔙 Back", "callback_data": "adm:back"}])
    return "\n".join(lines)[:4000], {"inline_keyboard": buttons}


def get_admin_ads_menu():
    return f"📺 <b>ADSTERRA & SPONSORS</b>\nSponsors: <code>{len(SPONSOR_ADS)}</code>", {"inline_keyboard": [[{"text": "🔴 Disable Ads" if BOT_CONFIG.get("ads_enabled", True) else "🟢 Enable Ads", "callback_data": "adm:toggle_ads"}], [{"text": "➕ Add Sponsor URL", "callback_data": "adm:add_sponsor"}, {"text": "🗑 Clear Sponsors", "callback_data": "adm:clear_sponsors"}], [{"text": "🧩 Adsterra Banner/JS", "callback_data": "adm:edit_ad_banner"}, {"text": "🔗 Default URL", "callback_data": "adm:edit_ad_link"}], [{"text": "🔙 Back", "callback_data": "adm:back"}]]}


def get_admin_premium_menu():
    prem_enabled = BOT_CONFIG.get("premium_enabled", True)
    buttons = [[{"text": "🔴 Disable Premium" if prem_enabled else "🟢 Enable Premium", "callback_data": "adm:toggle_premium"}]]
    for cid, ch in PREMIUM_CHANNELS.items():
        buttons.append([{"text": f"⚙️ {ch['name']} ({len(ch.get('videos', []))} items)", "callback_data": f"adm:pch_view:{cid}"}])
    buttons.append([{"text": "➕ Add New Premium Channel", "callback_data": "adm:new_pch"}])
    buttons.append([{"text": "🔙 Back", "callback_data": "adm:back"}])
    return f"💎 <b>PREMIUM CHANNELS</b>\nStatus: {'🟢 ON' if prem_enabled else '🔴 OFF'}", {"inline_keyboard": buttons}


def get_single_channel_admin_view(cid: str):
    ch = PREMIUM_CHANNELS.get(cid)
    if not ch:
        return get_admin_premium_menu()
    plans_txt = "\n".join([f"   • <b>{p['label']}</b> — {p['days']}d — <b>{p['price']}</b>" for p in ch.get("plans", [])]) or "   <i>No plans</i>"
    return f"💎 <b>{ch['name']}</b>\n📝 {ch.get('desc', '')}\n🎬 Items: <code>{len(ch.get('videos', []))}</code>\n\n💰 <b>Plans:</b>\n{plans_txt}", {"inline_keyboard": [[{"text": "✏️ Edit Name", "callback_data": f"adm:ed_pch_name:{cid}"}, {"text": "📝 Edit Desc", "callback_data": f"adm:ed_pch_desc:{cid}"}], [{"text": "💰 Edit Plans", "callback_data": f"adm:pl_pch:{cid}"}, {"text": "📤 Upload", "callback_data": f"adm:up_pch:{cid}"}], [{"text": "🗑 Delete Channel", "callback_data": f"adm:del_pch:{cid}"}], [{"text": "🔙 Back", "callback_data": "adm:prem_menu"}]]}


async def handle_admin_callback(token: str, chat_id: int, message_id: int, cb_id: str, data: str):
    parts = data.split(":")
    action = parts[1]
    back_kb = {"inline_keyboard": [[{"text": "🔙 Back", "callback_data": "adm:back"}]]}
    await clear_previous_admin_msgs(token, keep_msg_id=message_id)

    if action == "toggle_bot":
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
    elif action == "users_contents":
        await tg_async(token, "answerCallbackQuery", {"callback_query_id": cb_id})
        t, kb = get_admin_users_contents_view()
        await tg_async(token, "editMessageText", {"chat_id": chat_id, "message_id": message_id, "text": t, "parse_mode": "HTML", "reply_markup": kb})
    elif action == "clear_u_contents":
        FREE_VIDEOS[:] = [v for v in FREE_VIDEOS if int(v.get("uploader_id", ADMIN_ID)) == ADMIN_ID]
        save_db(sync_cloud=True, immediate=True)
        await tg_async(token, "answerCallbackQuery", {"callback_query_id": cb_id, "text": "Cleared user uploads!"})
        t, kb = get_admin_users_contents_view()
        await tg_async(token, "editMessageText", {"chat_id": chat_id, "message_id": message_id, "text": t, "parse_mode": "HTML", "reply_markup": kb})
    elif action == "subs_menu":
        await tg_async(token, "answerCallbackQuery", {"callback_query_id": cb_id})
        t, kb = get_admin_subs_menu()
        await tg_async(token, "editMessageText", {"chat_id": chat_id, "message_id": message_id, "text": t, "parse_mode": "HTML", "reply_markup": kb})
    elif action == "subs_active":
        await tg_async(token, "answerCallbackQuery", {"callback_query_id": cb_id})
        t, kb = get_admin_subs_active_view()
        await tg_async(token, "editMessageText", {"chat_id": chat_id, "message_id": message_id, "text": t, "parse_mode": "HTML", "reply_markup": kb})
    elif action == "subs_expired":
        await tg_async(token, "answerCallbackQuery", {"callback_query_id": cb_id})
        t, kb = get_admin_subs_expired_view()
        await tg_async(token, "editMessageText", {"chat_id": chat_id, "message_id": message_id, "text": t, "parse_mode": "HTML", "reply_markup": kb})
    elif action == "sub_push" and len(parts) > 3:
        uid_s, cid = parts[2], parts[3]
        sub = USER_SUBSCRIPTIONS.get(uid_s, {}).get(cid)
        if sub:
            sub["paused"] = not sub.get("paused", False)
            save_db(sync_cloud=True, immediate=True)
            await tg_async(token, "answerCallbackQuery", {"callback_query_id": cb_id, "text": "Paused ⏸" if sub["paused"] else "Reactivated ▶️"})
        t, kb = get_admin_subs_active_view()
        await tg_async(token, "editMessageText", {"chat_id": chat_id, "message_id": message_id, "text": t, "parse_mode": "HTML", "reply_markup": kb})
    elif action == "sub_cancel" and len(parts) > 3:
        uid_s, cid = parts[2], parts[3]
        old = USER_SUBSCRIPTIONS.get(uid_s, {}).pop(cid, None)
        if old:
            EXPIRED_SUBSCRIPTIONS.setdefault(uid_s, {})[cid] = {"plan_label": old.get("plan_label", "VIP"), "price": old.get("price", "Paid"), "activated_at": old.get("activated_at", 0), "expired_at": time.time()}
            if not USER_SUBSCRIPTIONS.get(uid_s):
                USER_SUBSCRIPTIONS.pop(uid_s, None)
            save_db(sync_cloud=True, immediate=True)
            await clear_user_premium_videos(int(uid_s))
            await tg_async(token, "sendMessage", {"chat_id": int(uid_s), "text": f"❌ Your <b>{PREMIUM_CHANNELS.get(cid, {}).get('name', cid)}</b> subscription has been cancelled/expired.", "parse_mode": "HTML"})
            await ensure_persistent_master_bottom_menu(int(uid_s), force_refresh=True)
        await tg_async(token, "answerCallbackQuery", {"callback_query_id": cb_id, "text": "Subscription Cancelled!"})
        t, kb = get_admin_subs_active_view()
        await tg_async(token, "editMessageText", {"chat_id": chat_id, "message_id": message_id, "text": t, "parse_mode": "HTML", "reply_markup": kb})
    elif action == "sub_req_re" and len(parts) > 3:
        uid_s, cid = parts[2], parts[3]
        ch_name = PREMIUM_CHANNELS.get(cid, {}).get("name", cid)
        kb_u = {"inline_keyboard": [[{"text": "🔄 Reactivate", "callback_data": f"prem_upgrade:{cid}"}, {"text": "❌ Cancel", "callback_data": "back_to_main_reward"}]]}
        await tg_async(token, "sendMessage", {"chat_id": int(uid_s), "text": f"⏳ <b>Plan Expired — {ch_name}</b>\n\n<i>Your subscription has expired. Tap Reactivate to renew your plan now!</i>", "parse_mode": "HTML", "reply_markup": kb_u})
        await tg_async(token, "answerCallbackQuery", {"callback_query_id": cb_id, "text": "Reactivate request sent to user!"})
    elif action == "broadcast_menu":
        admin_pending_action.pop(ADMIN_ID, None)
        await tg_async(token, "answerCallbackQuery", {"callback_query_id": cb_id})
        t, kb = get_admin_broadcast_menu()
        await tg_async(token, "editMessageText", {"chat_id": chat_id, "message_id": message_id, "text": t, "parse_mode": "HTML", "reply_markup": kb})
    elif action in ("bc_free", "bc_all", "bc_premium"):
        grp = action.split("_", 1)[1]
        admin_pending_action[ADMIN_ID] = f"broadcast:{grp}"
        await tg_async(token, "answerCallbackQuery", {"callback_query_id": cb_id})
        await tg_async(token, "editMessageText", {"chat_id": chat_id, "message_id": message_id, "text": f"📢 <b>BROADCAST TO {grp.upper()} USERS</b>\n\nSend Text, Photo, Video, Audio, or File now:", "parse_mode": "HTML", "reply_markup": {"inline_keyboard": [[{"text": "🔙 Back", "callback_data": "adm:broadcast_menu"}]]}})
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
    elif action in ("reply_text_menu", "prem_reply_menu", "upi_menu", "limits_menu", "ads_menu", "media_menu", "prem_menu", "user_bots"):
        admin_pending_action.pop(ADMIN_ID, None)
        await tg_async(token, "answerCallbackQuery", {"callback_query_id": cb_id})
        t, kb = {"reply_text_menu": get_admin_reply_text_menu, "prem_reply_menu": get_admin_prem_reply_menu, "upi_menu": get_admin_upi_menu, "limits_menu": get_admin_limits_menu, "ads_menu": get_admin_ads_menu, "media_menu": get_admin_media_menu, "prem_menu": get_admin_premium_menu, "user_bots": lambda: get_admin_user_bots_view(False)}[action]()
        await tg_async(token, "editMessageText", {"chat_id": chat_id, "message_id": message_id, "text": t, "parse_mode": "HTML", "reply_markup": kb})
    elif action == "pch_view" and len(parts) > 2:
        admin_pending_action.pop(ADMIN_ID, None)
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
        msg_txt = f"📤 Send <b>Videos, Files, Music, Images, Scripts, or Written Stories</b> for <b>{PREMIUM_CHANNELS.get(cid, {}).get('name', cid)}</b>:" if action == "up_pch" else f"✍️ Send new value for <b>{action}</b>:"
        await tg_async(token, "editMessageText", {"chat_id": chat_id, "message_id": message_id, "text": msg_txt, "parse_mode": "HTML", "reply_markup": {"inline_keyboard": [[{"text": "🔙 Back", "callback_data": f"adm:pch_view:{cid}"}]]}})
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
            asyncio.create_task(bot_polling_worker(rec["token"], owner_uid, rec.get("username", ""), True, False))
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
    elif action in ("edit_prem_caption", "edit_prem_img", "edit_prem_vid", "edit_upi_id", "edit_qr_code", "edit_free_lim", "edit_prem_lim", "add_sponsor", "edit_ad_banner", "edit_ad_token", "edit_ad_link", "upload_free", "edit_caption", "edit_image", "edit_video", "edit_apk", "edit_channel", "edit_token", "new_pch"):
        admin_pending_action[ADMIN_ID] = action
        await tg_async(token, "answerCallbackQuery", {"callback_query_id": cb_id})
        await tg_async(token, "editMessageText", {"chat_id": chat_id, "message_id": message_id, "text": f"✍️ Send new value for <b>{action}</b>:", "parse_mode": "HTML", "reply_markup": back_kb})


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
        TOTAL_APPROVED_AMOUNT += parse_price_amount(pay.get("price", "0"))
        USER_SUBSCRIPTIONS.setdefault(str(uid), {})[ch_id] = {"activated_at": now_ts, "expires_at": now_ts + pay["days"] * 86400, "plan_label": pay["plan_label"], "price": pay["price"], "idx": 0, "paused": False}
        EXPIRED_SUBSCRIPTIONS.get(str(uid), {}).pop(ch_id, None)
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
        target_grp = pending.split(":", 1)[1]
        admin_pending_action.pop(ADMIN_ID, None)
        await execute_broadcast(token, chat_id, msg, target_group=target_grp)
        return True

    if msg.get("reply_to_message") and ADMIN_CHAT_BRIDGE.get(msg["reply_to_message"].get("message_id")):
        await deliver_admin_reply_to_user(ADMIN_CHAT_BRIDGE[msg["reply_to_message"]["message_id"]], msg)
        return True

    if ADMIN_ACTIVE_REPLY_TARGET.get(ADMIN_ID) and not pending:
        await deliver_admin_reply_to_user(ADMIN_ACTIVE_REPLY_TARGET.pop(ADMIN_ID), msg)
        return True

    if msg.get("photo") and pending == "edit_qr_code":
        BOT_CONFIG["qr_file_id"] = msg["photo"][-1]["file_id"]
        save_db(sync_cloud=True, immediate=True)
        admin_pending_action.pop(ADMIN_ID, None)
        t, kb = get_admin_upi_menu()
        await send_clean_admin_card(token, chat_id, "✅ <b>QR Code Updated!</b>\n\n" + t, kb)
        return True

    # Universal Premium Content Upload (Video, File, Audio/Music, Photo, Story/Script!)
    if pending and pending.startswith("up_pch:"):
        cid = pending.split(":", 1)[1]
        if cid in PREMIUM_CHANNELS:
            ch = PREMIUM_CHANNELS[cid]
            cap = msg.get("caption") or ""
            entry = None
            if msg.get("video"):
                entry = {"type": "video", "file_id": msg["video"]["file_id"], "caption": cap}
            elif msg.get("document"):
                entry = {"type": "document", "file_id": msg["document"]["file_id"], "caption": cap}
            elif msg.get("audio"):
                entry = {"type": "audio", "file_id": msg["audio"]["file_id"], "caption": cap}
            elif msg.get("photo"):
                entry = {"type": "photo", "file_id": msg["photo"][-1]["file_id"], "caption": cap}
            elif text_in and text_in.lower() == "clear":
                ch["videos"] = []
                save_db(sync_cloud=True, immediate=True)
                await send_clean_admin_card(token, chat_id, f"🗑 Cleared all items in <b>{ch['name']}</b>.", {"inline_keyboard": [[{"text": "🔙 Back", "callback_data": f"adm:pch_view:{cid}"}]]})
                return True
            elif text_in:
                entry = {"type": "story", "text": text_in}
            if entry:
                ch.setdefault("videos", []).append(entry)
                save_db(sync_cloud=True, immediate=True)
                await send_clean_admin_card(token, chat_id, f"✅ Added <b>{entry['type'].upper()}</b> to <b>{ch['name']}</b>! (Total: <code>{len(ch['videos'])}</code>)", {"inline_keyboard": [[{"text": "🔙 Back", "callback_data": f"adm:pch_view:{cid}"}]]})
                return True

    if msg.get("video") and pending == "upload_free":
        FREE_VIDEOS.append({"type": "video", "file_id": msg["video"]["file_id"], "unique_id": msg["video"].get("file_unique_id", ""), "uploader_id": ADMIN_ID, "caption": ""})
        save_db(sync_cloud=True, immediate=True)
        await send_clean_admin_card(token, chat_id, f"✅ Added Free Video! Total: <code>{len(FREE_VIDEOS)}</code>", back_kb)
        return True

    if not pending or not text_in:
        return False

    if pending == "edit_prem_caption":
        BOT_CONFIG["premium_caption_text"] = text_in
    elif pending == "edit_prem_img":
        BOT_CONFIG["premium_image_url"] = "" if text_in.lower() == "clear" else text_in
    elif pending == "edit_prem_vid":
        BOT_CONFIG["premium_video_url"] = "" if text_in.lower() == "clear" else text_in
    elif pending.startswith("ed_pch_name:"):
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
    elif pending == "edit_upi_id":
        BOT_CONFIG["upi_id"] = text_in
    elif pending == "edit_qr_code":
        BOT_CONFIG["qr_image_url"], BOT_CONFIG["qr_file_id"] = text_in, None
    elif pending == "edit_free_lim" and text_in.isdigit():
        BOT_CONFIG["free_video_limit"] = max(1, int(text_in))
    elif pending == "edit_prem_lim" and text_in.isdigit():
        BOT_CONFIG["premium_batch_limit"] = max(1, int(text_in))
    elif pending == "add_sponsor":
        parts = [x.strip() for x in text_in.split("|")]
        SPONSOR_ADS.append({"title": parts[0] if len(parts) > 1 else f"Sponsor #{len(SPONSOR_ADS)+1}", "url": parts[1] if len(parts) > 1 else parts[0], "reward": int(parts[2]) if len(parts) > 2 and parts[2].isdigit() else [5, 10, 15][len(SPONSOR_ADS) % 3]})
    elif pending == "add_pbot":
        owner_part, p_tok = [x.strip() for x in text_in.split("|", 1)] if "|" in text_in else ("", text_in.strip())
        me_res = await tg_async(p_tok, "getMe")
        if me_res.get("ok"):
            b_user, b_name, b_id = me_res["result"]["username"], me_res["result"]["first_name"], me_res["result"]["id"]
            t_uid = int(owner_part) if owner_part.isdigit() else (find_owner_id_by_bot_token_or_id(token=p_tok, bot_id=b_id) or ADMIN_ID)
            STOPPED_TOKENS.discard(p_tok)
            USER_BOTS[str(t_uid)] = [{"bot_id": b_id, "token": p_tok, "username": b_user, "name": b_name}]
            asyncio.create_task(bot_polling_worker(p_tok, t_uid, b_user, True, False))
    elif pending == "edit_token":
        BOT_CONFIG["master_token"] = text_in
        save_db(sync_cloud=True, immediate=True)
        os.environ["BOT_TOKEN"] = text_in
        os._exit(0)
    elif pending == "edit_ad_banner":
        BOT_CONFIG["adsterra_banner_code"] = text_in
    elif pending == "edit_ad_token":
        BOT_CONFIG["adsterra_api_token"] = text_in
    elif pending == "edit_ad_link":
        BOT_CONFIG["adsterra_direct_link"] = text_in
    elif pending == "edit_caption":
        BOT_CONFIG["caption_text"] = text_in
    elif pending == "edit_image":
        BOT_CONFIG["image_url"] = text_in
    elif pending == "edit_video":
        BOT_CONFIG["video_url"] = text_in
    elif pending == "edit_apk":
        BOT_CONFIG["apk_url"] = text_in
    elif pending == "edit_channel":
        BOT_CONFIG["storage_channel_id"] = text_in

    save_db(sync_cloud=True, immediate=True)
    admin_pending_action.pop(ADMIN_ID, None)
    t, kb = get_admin_panel()
    await send_clean_admin_card(token, chat_id, "✅ <b>Updated Live & Saved!</b>\n\n" + t, kb)
    return True


# =========================================================
# CORE REPLY ENGINE & MANAGED BOT CREATION
# =========================================================
async def send_main_media_reply(token: str, bot_id: int, bot_username: str, msg: dict, is_personal: bool = False, owner_id: int = 0):
    chat = msg.get("chat", {})
    chat_id = chat.get("id")
    if not chat_id or not BOT_CONFIG["bot_active"]:
        return
    sender = msg.get("from", {})
    user_id = sender.get("id", 0)
    register_user(user_id)
    if user_id == bot_id:
        return
    is_private = chat.get("type") == "private"
    if not is_private and not is_bot_designated_group_responder(chat_id, bot_id, is_personal):
        return
    cd_key = f"group:{chat_id}" if not is_private else f"{bot_id}:{chat_id}"
    if time.time() - user_cooldown.get(cd_key, 0) < COOLDOWN_SECONDS:
        return
    user_cooldown[cd_key] = time.time()
    caption = BOT_CONFIG["caption_text"].format(mention=f'<a href="tg://user?id={user_id}">{sender.get("first_name", "Friend")}</a>' if sender else "<b>Friend</b>")
    if not is_private:
        prev_grp = GROUP_LAST_MSG.pop(chat_id, None)
        if prev_grp:
            asyncio.create_task(tg_async(prev_grp["bot_token"], "deleteMessage", {"chat_id": chat_id, "message_id": prev_grp["message_id"]}))
    else:
        await clear_previous_private_msgs(token, bot_id, chat_id)
    kb = build_main_keyboard(bot_username, is_private, user_id, is_personal, owner_id)
    sent_res = await tg_async(token, "sendPhoto", {"chat_id": chat_id, "photo": BOT_CONFIG["image_url"], "caption": caption, "parse_mode": "HTML", "reply_markup": kb})
    if not sent_res.get("ok"):
        sent_res = await tg_async(token, "sendMessage", {"chat_id": chat_id, "text": caption, "parse_mode": "HTML", "reply_markup": kb})
    if sent_res and sent_res.get("ok"):
        if not is_private:
            GROUP_LAST_MSG[chat_id] = {"bot_token": token, "message_id": sent_res["result"]["message_id"]}
        else:
            await track_private_msg(bot_id, chat_id, sent_res["result"]["message_id"])


async def process_managed_bot_creation(update_obj: dict):
    managed_info = update_obj.get("managed_bot")
    msg_obj = update_obj.get("message") or {}
    if not managed_info and not msg_obj.get("managed_bot_created"):
        return
    bot_data = (managed_info or msg_obj.get("managed_bot_created")).get("bot", {})
    creator_data = (managed_info or {}).get("user") or msg_obj.get("from", {})
    user_id, first_name, new_bot_id = creator_data.get("id"), creator_data.get("first_name", "Friend"), bot_data.get("id")
    if not user_id or not new_bot_id or new_bot_id in PROCESSED_BOT_IDS:
        return
    register_user(user_id)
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
    asyncio.create_task(bot_polling_worker(new_token, user_id, actual_username, True, False))
    await send_master_reward_card(user_id, first_name, actual_username)


# =========================================================
# UNIVERSAL POLLING WORKER
# =========================================================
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
    logger.info("LIVE POLLING ACTIVE -> @%s (ID=%s, Personal=%s)", bot_username, bot_id, is_personal)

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
                    register_user(uid)
                    c_chat_id, c_msg_id = cq.get("message", {}).get("chat", {}).get("id"), cq.get("message", {}).get("message_id")
                    ck = f"{bot_id}:{uid}:{cb_data}"
                    if time.time() - cb_cooldown.get(ck, 0) < 0.8:
                        await tg_async(token, "answerCallbackQuery", {"callback_query_id": cb_id})
                        continue
                    cb_cooldown[ck] = time.time()

                    if not is_personal and cb_data.startswith("adm:") and uid == ADMIN_ID:
                        await handle_admin_callback(token, c_chat_id, c_msg_id, cb_id, cb_data)
                        continue
                    if not is_personal and (cb_data.startswith("pay_ok:") or cb_data.startswith("pay_no:")) and uid == ADMIN_ID:
                        await handle_admin_payment_decision(token, c_chat_id, c_msg_id, cb_id, cb_data)
                        continue
                    if is_personal and uid != owner_id:
                        await tg_async(token, "answerCallbackQuery", {"callback_query_id": cb_id, "text": "🔒 Private personal bot!", "show_alert": True})
                        continue

                    await tg_async(token, "answerCallbackQuery", {"callback_query_id": cb_id})
                    if cb_data == "trigger_create_bot":
                        await send_managed_bot_prompt(token, uid, first_name)
                    elif cb_data == "my_plan_invoice":
                        await send_my_plan_invoice(token, bot_id, c_chat_id, uid, first_name, bot_username)
                    elif cb_data in ("play_free_videos", "next_free_videos"):
                        await clear_previous_private_msgs(token, bot_id, c_chat_id)
                        await deliver_free_reward_videos(token, uid, bot_username)
                    elif cb_data == "back_to_main_reward":
                        await clear_user_premium_videos(uid)
                        await clear_previous_private_msgs(token, bot_id, c_chat_id)
                        await send_main_media_reply(token, bot_id, bot_username, {"chat": {"id": c_chat_id, "type": "private"}, "from": from_user}, is_personal, owner_id)
                    elif cb_data == "open_premium_store":
                        await send_premium_channel_store(token, bot_id, c_chat_id, uid)
                    elif cb_data.startswith("prem_ch:"):
                        cid = cb_data.split(":", 1)[1]
                        if cid in get_active_user_subscriptions(uid):
                            await send_subscribed_channel_status_card(token, bot_id, c_chat_id, uid, cid)
                        else:
                            await send_channel_plans_card(token, bot_id, c_chat_id, cid)
                    elif cb_data.startswith("prem_watch:"):
                        await deliver_premium_channel_videos(token, uid, bot_username, cb_data.split(":", 1)[1], False)
                    elif cb_data.startswith("prem_upgrade:"):
                        await send_channel_plans_card(token, bot_id, c_chat_id, cb_data.split(":", 1)[1])
                    elif cb_data.startswith("prem_plan:"):
                        _, cid, pidx = cb_data.split(":", 2)
                        await send_payment_qr_card(token, bot_id, c_chat_id, cid, int(pidx))
                    elif cb_data.startswith("prem_next:"):
                        await deliver_premium_channel_videos(token, uid, bot_username, cb_data.split(":", 1)[1], False)
                    elif cb_data.startswith("prem_restart:"):
                        await deliver_premium_channel_videos(token, uid, bot_username, cb_data.split(":", 1)[1], True)
                    elif cb_data.startswith("prem_req_react:"):
                        cid = cb_data.split(":", 1)[1]
                        ch_name = PREMIUM_CHANNELS.get(cid, {}).get("name", cid)
                        await tg_async(token, "sendMessage", {"chat_id": c_chat_id, "text": "✅ <b>Reactivation request sent to Admin!</b>", "parse_mode": "HTML"})
                        a_kb = {"inline_keyboard": [[{"text": "✅ Reactivate", "callback_data": f"adm:sub_push:{uid}:{cid}"}, {"text": "❌ Cancel", "callback_data": f"adm:sub_cancel:{uid}:{cid}"}]]}
                        await tg_async(BOT_CONFIG["master_token"], "sendMessage", {"chat_id": ADMIN_ID, "text": f"📩 <b>REACTIVATION REQUEST</b>\n👤 User: {first_name} (<code>{uid}</code>)\n📺 Channel: <b>{ch_name}</b>", "parse_mode": "HTML", "reply_markup": a_kb})
                    continue

                if "my_chat_member" in upd:
                    mcm = upd["my_chat_member"]
                    if mcm.get("chat", {}).get("type") in ("group", "supergroup"):
                        register_bot_in_group(mcm["chat"]["id"], bot_id, is_personal) if mcm.get("new_chat_member", {}).get("status") in ("member", "administrator") else unregister_bot_from_group(mcm["chat"]["id"], bot_id)
                    continue

                msg = upd.get("message") or upd.get("edited_message") or upd.get("channel_post")
                if not msg or (not is_personal and await process_admin_message(token, msg)):
                    continue

                chat_id, msg_id, is_private = msg["chat"]["id"], msg.get("message_id", 0), msg["chat"].get("type") == "private"
                uid, first_name, text_in = msg.get("from", {}).get("id", 0), msg.get("from", {}).get("first_name", "Friend"), (msg.get("text") or "").strip()
                register_user(uid)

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
                        await tg_async(token, "deleteMessage", {"chat_id": chat_id, "message_id": msg_id})
                        await send_my_plan_invoice(token, bot_id, chat_id, uid, first_name, bot_username)
                        continue
                    if text_in == "💎 Premium":
                        await clear_user_premium_videos(uid)
                        await tg_async(token, "deleteMessage", {"chat_id": chat_id, "message_id": msg_id})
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
                    sk = f"{bot_id}:{uid}"
                    if time.time() - start_cooldown.get(sk, 0) < 1.2:
                        continue
                    start_cooldown[sk] = time.time()
                    arg = text_in.split(maxsplit=1)[1].strip() if len(text_in.split(maxsplit=1)) > 1 else ""
                    if not is_personal and is_private:
                        await clear_user_premium_videos(uid)
                        await ensure_persistent_master_bottom_menu(uid, force_refresh=True)
                        if arg == "premium":
                            await send_premium_channel_store(token, bot_id, chat_id, uid)
                            continue
                        if arg == "ads":
                            await tg_async(token, "sendMessage", {"chat_id": chat_id, "text": "🎬 <b>Tap below to open Watch & Unlock Ads Mini App:</b>", "parse_mode": "HTML", "reply_markup": {"inline_keyboard": [[{"text": "🎬 Open Watch & Unlock", "web_app": {"url": get_ads_mini_app_url(uid, bot_username, False)}}]]}})
                            continue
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
    print("RAW MULTI-BOT + SUBSCRIPTIONS, USERS CONTENTS & BROADCAST")
    print("==========================================================")
    asyncio.run(async_main())
