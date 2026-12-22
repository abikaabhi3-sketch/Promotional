import asyncio
import datetime
import json
import logging
import os
import random
import re
import threading
import time
import urllib.error
import urllib.request
from flask import Flask, jsonify, render_template_string, request

# =========================================================
# CORE CONFIGURATION
# =========================================================
MASTER_TOKEN = os.environ.get("BOT_TOKEN", "9139653672:AAE8LJZhzQ-G-LfD6BGe3HM9Ae1ubJRImEA")
ADMIN_ID = 8844973990
RENDER_APP_URL = os.environ.get("RENDER_EXTERNAL_URL", "").rstrip("/")
DB_FILE = "/tmp/multibot_state.json"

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
    "ad_watch_seconds": 15,
    "storage_channel_id": "-1006008169219",
    "caption_text": (
        "Hello {mention} 👋\n\n"
        "Manipur New Local Special Free — Loi yengba yarabne, apamba khudingmak ywrabne ✅ 🎉\n\n"
        "👇 <b>Tap the buttons below to watch, unlock, or check your plan:</b>"
    ),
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
    "premium_batch_limit": 20,
    "upi_id": "ningthibileikol@upi",
    "qr_image_url": "https://api.qrserver.com/v1/create-qr-code/?size=400x400&data=upi://pay?pa=ningthibileikol@upi",
    "qr_file_id": None,
}

# =========================================================
# PREMIUM CHANNELS CATALOG (VIDEOS + WRITTEN STORIES)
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
# IN-MEMORY + CLOUD STORAGE CHANNEL PERSISTENT DATABASE
# =========================================================
MAX_CACHE_SIZE = 5000

FREE_VIDEOS = []
USER_BOTS = {}
USER_STATES = {}
USER_SUBSCRIPTIONS = {}
USER_PAYMENT_FLOW = {}
PENDING_PAYMENTS = {}
ACTIVE_PREMIUM_MSGS = {}

PERSISTENT_MENU_ANCHORS = {}
BOT_ID_CACHE = {}
ADMIN_CHAT_BRIDGE = {}
ADMIN_ACTIVE_REPLY_TARGET = {}
ADMIN_PANEL_MSGS = []

RUNNING_TOKENS = set()
PROCESSED_BOT_IDS = set()
GROUP_BOT_MEMBERS = {}
GROUP_LAST_MSG = {}
PRIVATE_BOT_MSGS = {}

media_toggle = {}
user_cooldown = {}
admin_pending_action = {}
MASTER_BOT_ID = 0
MASTER_BOT_USERNAME = ""
CLOUD_STATE_MSG_ID = 0
COOLDOWN_SECONDS = 0.5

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


def build_serialized_state() -> dict:
    clean_free = [{"file_id": v["file_id"], "caption": v.get("caption", "")} for v in FREE_VIDEOS]
    clean_prem = {}
    for cid, ch in PREMIUM_CHANNELS.items():
        clean_items = []
        for item in ch.get("videos", []):
            if item.get("type") == "story":
                clean_items.append({"type": "story", "text": item.get("text", "")})
            else:
                clean_items.append({"type": "video", "file_id": item.get("file_id", ""), "caption": item.get("caption", "")})
        clean_prem[cid] = {
            "name": ch["name"],
            "desc": ch.get("desc", ""),
            "plans": ch.get("plans", []),
            "videos": clean_items,
        }
    return {
        "config": {k: v for k, v in BOT_CONFIG.items() if k != "master_token"},
        "free_videos": clean_free,
        "premium_channels": clean_prem,
        "user_bots": USER_BOTS,
        "user_states": USER_STATES,
        "user_subscriptions": USER_SUBSCRIPTIONS,
    }


def apply_loaded_state(data: dict):
    global FREE_VIDEOS, PREMIUM_CHANNELS, USER_BOTS, USER_STATES, USER_SUBSCRIPTIONS
    if "config" in data:
        saved_cfg = data["config"]
        saved_cfg["master_token"] = MASTER_TOKEN
        # Ensure premium_enabled defaults to True unless explicitly disabled
        if "premium_enabled" not in saved_cfg:
            saved_cfg["premium_enabled"] = True
        BOT_CONFIG.update(saved_cfg)
    FREE_VIDEOS = data.get("free_videos", [])
    if data.get("premium_channels"):
        PREMIUM_CHANNELS = data["premium_channels"]
    USER_BOTS = data.get("user_bots", {})
    USER_STATES = data.get("user_states", {})
    USER_SUBSCRIPTIONS = data.get("user_subscriptions", {})


def save_db(sync_cloud: bool = False):
    try:
        data = build_serialized_state()
        data["active_premium_msgs"] = ACTIVE_PREMIUM_MSGS
        with open(DB_FILE, "w", encoding="utf-8") as f:
            json.dump(data, f)
    except Exception as e:
        logger.debug("Local DB save skipped: %s", e)

    if sync_cloud:
        try:
            loop = asyncio.get_running_loop()
            loop.create_task(sync_state_to_storage_channel())
        except RuntimeError:
            pass


def load_db():
    global ACTIVE_PREMIUM_MSGS
    if not os.path.exists(DB_FILE):
        return
    try:
        with open(DB_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        apply_loaded_state(data)
        ACTIVE_PREMIUM_MSGS = data.get("active_premium_msgs", {})
    except Exception as e:
        logger.debug("Local DB load skipped: %s", e)


async def sync_state_to_storage_channel():
    global CLOUD_STATE_MSG_ID
    ch_id = BOT_CONFIG.get("storage_channel_id")
    if not ch_id:
        return

    try:
        snapshot = json.dumps(build_serialized_state(), separators=(",", ":"))
        text_payload = f"#MASTER_CLOUD_STATE\n<code>{snapshot}</code>"
        if len(text_payload) > 4000:
            compact = build_serialized_state()
            for v in compact["free_videos"]:
                v["caption"] = ""
            for ch in compact["premium_channels"].values():
                for v in ch["videos"]:
                    if v.get("type") != "story":
                        v["caption"] = ""
            text_payload = f"#MASTER_CLOUD_STATE\n<code>{json.dumps(compact, separators=(',', ':'))}</code>"

        if CLOUD_STATE_MSG_ID:
            edit_res = await tg_async(
                BOT_CONFIG["master_token"],
                "editMessageText",
                {
                    "chat_id": int(ch_id),
                    "message_id": CLOUD_STATE_MSG_ID,
                    "text": text_payload,
                    "parse_mode": "HTML",
                },
            )
            if edit_res.get("ok"):
                return

        send_res = await tg_async(
            BOT_CONFIG["master_token"],
            "sendMessage",
            {
                "chat_id": int(ch_id),
                "text": text_payload,
                "parse_mode": "HTML",
                "disable_notification": True,
            },
        )
        if send_res.get("ok"):
            CLOUD_STATE_MSG_ID = send_res["result"]["message_id"]
            await tg_async(
                BOT_CONFIG["master_token"],
                "pinChatMessage",
                {
                    "chat_id": int(ch_id),
                    "message_id": CLOUD_STATE_MSG_ID,
                    "disable_notification": True,
                },
            )
    except Exception as e:
        logger.debug("Cloud sync error: %s", e)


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

    txt = pinned.get("text", "")
    if txt.startswith("#MASTER_CLOUD_STATE"):
        CLOUD_STATE_MSG_ID = pinned.get("message_id", 0)
        raw_json = txt.split("\n", 1)[1].strip() if "\n" in txt else ""
        if raw_json:
            try:
                parsed = json.loads(raw_json)
                apply_loaded_state(parsed)
                save_db(sync_cloud=False)
                logger.info("CLOUD RESTORE SUCCESS: %d user bots restored.", sum(len(v) for v in USER_BOTS.values()))
            except Exception as err:
                logger.warning("Failed parsing pinned cloud state: %s", err)


def find_owner_id_by_bot_token_or_id(token: str = "", bot_id: int = 0) -> int | None:
    for uid_str, bots in USER_BOTS.items():
        for b in bots:
            if (token and b.get("token") == token) or (bot_id and b.get("bot_id") == bot_id):
                return int(uid_str)
    for uid_str, st in USER_STATES.items():
        if (token and st.get("active_personal_token") == token) or (bot_id and st.get("active_personal_bot_id") == bot_id):
            return int(uid_str)
    return None


def cleanup_memory():
    for store in (media_toggle, user_cooldown, GROUP_LAST_MSG, PRIVATE_BOT_MSGS):
        if len(store) > MAX_CACHE_SIZE:
            store.clear()
    if len(ADMIN_CHAT_BRIDGE) > 2000:
        ADMIN_CHAT_BRIDGE.clear()


def get_user_state(user_id: int) -> dict:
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
    rand_digits = random.randint(10000000, 99999999)
    username = f"{clean_base}{rand_digits}bot"
    safe_name = first_name if (first_name and first_name.strip() not in (".", "")) else "VIP"
    return f"{safe_name} Special", username


# =========================================================
# DIRECT TELEGRAM BOT API ENGINE
# =========================================================
def tg_call(token: str, method: str, payload: dict = None, timeout: int = 25) -> dict:
    url = f"https://api.telegram.org/bot{token}/{method}"
    try:
        data = json.dumps(payload or {}).encode("utf-8")
        req = urllib.request.Request(
            url,
            data=data,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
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
    try:
        file_info = tg_call(master_token, "getFile", {"file_id": master_file_id}, timeout=20)
        if not file_info.get("ok"):
            return file_info

        file_path = file_info["result"]["file_path"]
        download_url = f"https://api.telegram.org/file/bot{master_token}/{file_path}"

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
            body_parts.append(f"--{boundary}\r\n".encode("utf-8"))
            body_parts.append(f'Content-Disposition: form-data; name="{k}"\r\n\r\n'.encode("utf-8"))
            body_parts.append(f"{v}\r\n".encode("utf-8"))

        body_parts.append(f"--{boundary}\r\n".encode("utf-8"))
        body_parts.append(
            b'Content-Disposition: form-data; name="video"; filename="video.mp4"\r\n'
            b"Content-Type: video/mp4\r\n\r\n"
        )
        body_parts.append(video_bytes)
        body_parts.append(f"\r\n--{boundary}--\r\n".encode("utf-8"))

        req = urllib.request.Request(
            f"https://api.telegram.org/bot{personal_token}/sendVideo",
            data=b"".join(body_parts),
            headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=60) as up_resp:
            return json.loads(up_resp.read().decode("utf-8"))
    except Exception as err:
        logger.error("RAM stream relay failed: %s", err)
        return {"ok": False, "description": str(err)}


def relay_photo_via_personal_bot_sync(
    master_token: str,
    personal_token: str,
    master_file_id: str,
    chat_id: int,
    caption: str,
    reply_markup: dict = None,
) -> dict:
    try:
        file_info = tg_call(master_token, "getFile", {"file_id": master_file_id}, timeout=20)
        if not file_info.get("ok"):
            return file_info

        file_path = file_info["result"]["file_path"]
        download_url = f"https://api.telegram.org/file/bot{master_token}/{file_path}"

        with urllib.request.urlopen(download_url, timeout=30) as dl_resp:
            photo_bytes = dl_resp.read()

        boundary = f"----WebKitFormBoundary{random.randint(1000000000, 9999999999)}"
        body_parts = []
        fields = {"chat_id": str(chat_id), "caption": caption, "parse_mode": "HTML"}
        if reply_markup:
            fields["reply_markup"] = json.dumps(reply_markup)

        for k, v in fields.items():
            body_parts.append(f"--{boundary}\r\n".encode("utf-8"))
            body_parts.append(f'Content-Disposition: form-data; name="{k}"\r\n\r\n'.encode("utf-8"))
            body_parts.append(f"{v}\r\n".encode("utf-8"))

        body_parts.append(f"--{boundary}\r\n".encode("utf-8"))
        body_parts.append(
            b'Content-Disposition: form-data; name="photo"; filename="photo.jpg"\r\n'
            b"Content-Type: image/jpeg\r\n\r\n"
        )
        body_parts.append(photo_bytes)
        body_parts.append(f"\r\n--{boundary}--\r\n".encode("utf-8"))

        req = urllib.request.Request(
            f"https://api.telegram.org/bot{personal_token}/sendPhoto",
            data=b"".join(body_parts),
            headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=45) as up_resp:
            return json.loads(up_resp.read().decode("utf-8"))
    except Exception as err:
        logger.error("Photo relay failed: %s", err)
        return {"ok": False, "description": str(err)}


def is_token_revoked_or_deleted(api_res: dict) -> bool:
    if api_res.get("ok"):
        return False
    code = api_res.get("error_code") or api_res.get("http_status")
    desc = (api_res.get("description") or "").lower()
    return code in (401, 404) or "unauthorized" in desc or "not found" in desc


# =========================================================
# PERSISTENT BOTTOM MENU ANCHOR & CLEANUP HELPERS
# =========================================================
def register_bot_in_group(chat_id: int, bot_id: int, is_personal: bool):
    members = GROUP_BOT_MEMBERS.setdefault(chat_id, [])
    if bot_id in members:
        members.remove(bot_id)
    if is_personal:
        members.insert(0, bot_id)
    else:
        members.append(bot_id)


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
    key = f"{bot_id}:{chat_id}"
    PRIVATE_BOT_MSGS.setdefault(key, []).append(message_id)


async def clear_previous_private_msgs(token: str, bot_id: int, chat_id: int, user_msg_id: int = 0):
    if user_msg_id:
        asyncio.create_task(tg_async(token, "deleteMessage", {"chat_id": chat_id, "message_id": user_msg_id}))

    key = f"{bot_id}:{chat_id}"
    anchor_id = PERSISTENT_MENU_ANCHORS.get(key)
    old_ids = PRIVATE_BOT_MSGS.pop(key, [])
    for mid in old_ids:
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


async def ensure_persistent_personal_bottom_menu(token: str, bot_id: int, owner_id: int, force_refresh: bool = False):
    key = f"{bot_id}:{owner_id}"
    existing_anchor = PERSISTENT_MENU_ANCHORS.get(key)

    if existing_anchor and not force_refresh:
        return

    if existing_anchor:
        await tg_async(token, "deleteMessage", {"chat_id": owner_id, "message_id": existing_anchor})

    res = await tg_async(
        token,
        "sendMessage",
        {
            "chat_id": owner_id,
            "text": "👑 <b>Personal VIP Control Menu Active</b>\n<i>Use the bottom buttons anytime to open your rewards, VIP channels, or plans:</i>",
            "parse_mode": "HTML",
            "reply_markup": build_personal_bot_bottom_keyboard(owner_id),
        },
    )
    if res.get("ok"):
        PERSISTENT_MENU_ANCHORS[key] = res["result"]["message_id"]


async def clear_user_premium_videos(user_id: int):
    uid_str = str(user_id)
    items = ACTIVE_PREMIUM_MSGS.pop(uid_str, [])
    for item in items:
        asyncio.create_task(
            tg_async(item["bot_token"], "deleteMessage", {"chat_id": item["chat_id"], "message_id": item["message_id"]})
        )
    if items:
        save_db(sync_cloud=False)


# =========================================================
# TWO-WAY LIVE SUPPORT CHAT BRIDGE (USER <-> BOT <-> ADMIN)
# =========================================================
async def forward_user_chat_to_admin(via_token: str, via_bot_username: str, is_personal: bool, msg: dict):
    sender = msg.get("from", {})
    uid = sender.get("id", 0)
    if not uid or uid == ADMIN_ID:
        return

    user_name = sender.get("first_name", "User")
    u_tag = f"@{sender['username']}" if sender.get("username") else "No Username"
    source_label = f"Personal Bot @{via_bot_username}" if is_personal else f"Master Bot @{via_bot_username}"

    text_body = msg.get("text") or msg.get("caption") or ""
    media_note = ""
    if msg.get("photo"):
        media_note = "[Photo Attached]"
    elif msg.get("video"):
        media_note = "[Video Attached]"
    elif msg.get("voice"):
        media_note = "[Voice Message]"
    elif msg.get("document"):
        media_note = f"[File: {msg['document'].get('file_name', 'document')}]"
    elif msg.get("sticker"):
        media_note = "[Sticker]"

    header = (
        "📩 <b>NEW USER MESSAGE</b>\n"
        f"👤 <b>From:</b> {user_name} ({u_tag})\n"
        f"🆔 <b>User ID:</b> <code>{uid}</code>\n"
        f"🤖 <b>Via:</b> {source_label}\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        f"{text_body if text_body else media_note}\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        "<i>(Swipe-reply to this message OR tap button below to reply)</i>"
    )

    reply_kb = {
        "inline_keyboard": [[{"text": f"💬 Reply to {user_name}", "callback_data": f"adm_chat_reply:{uid}:{via_bot_username}"}]]
    }

    sent_admin_msg = None
    if msg.get("photo"):
        photo_id = msg["photo"][-1]["file_id"]
        if via_token == BOT_CONFIG["master_token"]:
            sent_admin_msg = await tg_async(
                BOT_CONFIG["master_token"],
                "sendPhoto",
                {"chat_id": ADMIN_ID, "photo": photo_id, "caption": header, "parse_mode": "HTML", "reply_markup": reply_kb},
            )
        else:
            sent_admin_msg = await asyncio.to_thread(
                relay_photo_via_personal_bot_sync,
                via_token,
                BOT_CONFIG["master_token"],
                photo_id,
                ADMIN_ID,
                header,
                reply_kb,
            )
    else:
        sent_admin_msg = await tg_async(
            BOT_CONFIG["master_token"],
            "sendMessage",
            {"chat_id": ADMIN_ID, "text": header, "parse_mode": "HTML", "reply_markup": reply_kb},
        )

    if sent_admin_msg and sent_admin_msg.get("ok"):
        admin_msg_id = sent_admin_msg["result"]["message_id"]
        ADMIN_CHAT_BRIDGE[admin_msg_id] = {
            "target_user_id": uid,
            "via_token": via_token,
            "via_bot_username": via_bot_username,
            "user_name": user_name,
        }


async def deliver_admin_reply_to_user(target_info: dict, admin_msg: dict) -> bool:
    target_uid = target_info["target_user_id"]
    via_token = target_info["via_token"]
    via_bot_username = target_info["via_bot_username"]

    text_reply = (admin_msg.get("text") or admin_msg.get("caption") or "").strip()
    formatted_text = f"💬 <b>Message from Admin Support:</b>\n\n{text_reply}"

    res = None
    if admin_msg.get("photo"):
        photo_id = admin_msg["photo"][-1]["file_id"]
        if via_token == BOT_CONFIG["master_token"]:
            res = await tg_async(
                via_token,
                "sendPhoto",
                {"chat_id": target_uid, "photo": photo_id, "caption": formatted_text, "parse_mode": "HTML"},
            )
        else:
            res = await asyncio.to_thread(
                relay_photo_via_personal_bot_sync,
                BOT_CONFIG["master_token"],
                via_token,
                photo_id,
                target_uid,
                formatted_text,
                None,
            )
    elif text_reply:
        res = await tg_async(
            via_token,
            "sendMessage",
            {"chat_id": target_uid, "text": formatted_text, "parse_mode": "HTML"},
        )

    if res and res.get("ok"):
        await tg_async(
            BOT_CONFIG["master_token"],
            "sendMessage",
            {
                "chat_id": ADMIN_ID,
                "text": f"✅ <b>Reply delivered to {target_info['user_name']}</b> via @{via_bot_username}!",
                "parse_mode": "HTML",
            },
        )
        return True
    return False


# =========================================================
# REAL-TIME PERSONAL BOT LIFECYCLE & EXPIRY WATCHDOG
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
        st["active_personal_bot_id"] = 0
        st["active_personal_username"] = ""
        st["active_personal_token"] = ""

    save_db(sync_cloud=True)

    if notify_user and owner_id:
        await clear_previous_private_msgs(BOT_CONFIG["master_token"], MASTER_BOT_ID, owner_id)
        bot_label = f"<b>@{deleted_username}</b>" if deleted_username else "your Personal Bot"
        res = await tg_async(
            BOT_CONFIG["master_token"],
            "sendMessage",
            {
                "chat_id": owner_id,
                "text": (
                    f"🔒 <b>Personal Bot Removed</b>\n\n"
                    f"⚠️ You deleted {bot_label}. Create a new Personal Bot or use <b>Watch & Unlock</b> below!"
                ),
                "parse_mode": "HTML",
            },
        )
        if res.get("ok"):
            await track_private_msg(MASTER_BOT_ID, owner_id, res["result"]["message_id"])
        await send_managed_bot_prompt(BOT_CONFIG["master_token"], owner_id, "Friend", skip_existing_check=True)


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
    st = get_user_state(user_id)

    valid_bots = [
        b for b in USER_BOTS.get(uid_str, [])
        if b.get("token") and b["token"] != BOT_CONFIG["master_token"]
        and b.get("username", "").lower() != MASTER_BOT_USERNAME.lower()
    ]
    USER_BOTS[uid_str] = valid_bots

    if valid_bots:
        latest = valid_bots[-1]
        if latest["token"] in RUNNING_TOKENS:
            return latest

        me_check = await tg_async(latest["token"], "getMe")
        if is_token_revoked_or_deleted(me_check):
            await handle_personal_bot_deleted(
                user_id,
                latest["token"],
                latest.get("username", ""),
                notify_user=notify_if_deleted,
            )
            return None

        st["has_reward"] = True
        st["active_personal_bot_id"] = latest.get("bot_id", 0)
        st["active_personal_username"] = latest["username"]
        st["active_personal_token"] = latest["token"]
        asyncio.create_task(
            bot_polling_worker(
                latest["token"],
                owner_id=user_id,
                bot_username=latest["username"],
                is_personal=True,
                drop_old=False,
            )
        )
        return latest

    saved_bot_id = st.get("active_personal_bot_id", 0)
    if saved_bot_id:
        token, bot_info = await fetch_managed_bot_token_by_bot_id(BOT_CONFIG["master_token"], saved_bot_id)
        if token and bot_info:
            b_user = bot_info["username"]
            b_name = bot_info["first_name"]
            b_id = bot_info["id"]
            rec = {"bot_id": b_id, "token": token, "username": b_user, "name": b_name}
            USER_BOTS[uid_str] = [rec]
            st["has_reward"] = True
            st["active_personal_bot_id"] = b_id
            st["active_personal_username"] = b_user
            st["active_personal_token"] = token
            save_db(sync_cloud=True)

            asyncio.create_task(
                bot_polling_worker(
                    token,
                    owner_id=user_id,
                    bot_username=b_user,
                    is_personal=True,
                    drop_old=False,
                )
            )
            return rec
        else:
            st["has_reward"] = False
            st["active_personal_bot_id"] = 0
            st["active_personal_username"] = ""
            st["active_personal_token"] = ""
            save_db(sync_cloud=True)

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
                        ch_name = PREMIUM_CHANNELS.get(cid, {}).get("name", cid)
                        subs.pop(cid, None)
                        await clear_user_premium_videos(int(uid_str))

                        st = get_user_state(int(uid_str))
                        p_token = st.get("active_personal_token") or BOT_CONFIG["master_token"]
                        p_bot_id = st.get("active_personal_bot_id", 0)

                        if p_bot_id and p_token != BOT_CONFIG["master_token"]:
                            await ensure_persistent_personal_bottom_menu(p_token, p_bot_id, int(uid_str), force_refresh=True)

                        await tg_async(
                            p_token,
                            "sendMessage",
                            {
                                "chat_id": int(uid_str),
                                "text": (
                                    f"⏳ <b>Subscription Expired!</b>\n\n"
                                    f"🔒 Your <b>{ch_name}</b> plan has ended, so premium content has been locked & cleared."
                                ),
                                "parse_mode": "HTML",
                                "reply_markup": {
                                    "inline_keyboard": [[{"text": "🔙 Back", "callback_data": "back_to_main_reward"}]]
                                },
                            },
                        )
                if not subs:
                    USER_SUBSCRIPTIONS.pop(uid_str, None)
            if changed:
                save_db(sync_cloud=True)
        except Exception as e:
            logger.debug("Expiry watchdog check: %s", e)
        await asyncio.sleep(30)


async def send_managed_bot_prompt(token: str, chat_id: int, user_first_name: str, skip_existing_check: bool = False):
    if not skip_existing_check:
        existing = await ensure_user_existing_personal_bot(chat_id, notify_if_deleted=False)
        if existing:
            await send_master_reward_card(chat_id, user_first_name, existing["username"])
            return

    display_name, suggested_username = generate_suggested_bot_identity(user_first_name)
    req_id = random.randint(100000, 999999999)

    btn_label = "🤖 Create Personal Bot & Unlock"
    prompt_text = (
        "🤖 <b>Create Your Personal Bot & Unlock Rewards!</b>\n\n"
        f"👇 Tap <b>'{btn_label}'</b> below and press <b>Create</b> in the pop-up!\n"
        f"✨ Auto-generated Username: <code>@{suggested_username}</code>\n"
        "<i>(Once created, your personal bot activates immediately without restarting!)</i>"
    )

    res = await tg_async(
        token,
        "sendMessage",
        {
            "chat_id": chat_id,
            "text": prompt_text,
            "parse_mode": "HTML",
            "reply_markup": {
                "keyboard": [
                    [
                        {
                            "text": btn_label,
                            "request_managed_bot": {
                                "request_id": req_id,
                                "suggested_name": display_name,
                                "suggested_username": suggested_username,
                            },
                        }
                    ]
                ],
                "resize_keyboard": True,
                "one_time_keyboard": True,
            },
        },
    )
    if res.get("ok"):
        await track_private_msg(MASTER_BOT_ID, chat_id, res["result"]["message_id"])
    return res


# =========================================================
# FUTURISTIC 15-SECOND VERTICAL SCROLLABLE ADSTERRA MINI APP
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
        :root {
            --bg: #070b14;
            --card: rgba(19, 27, 46, 0.88);
            --accent1: #6366f1;
            --accent2: #ec4899;
            --success: #10b981;
            --cyan: #38bdf8;
            --text: #f8fafc;
            --muted: #94a3b8;
        }
        * { box-sizing: border-box; margin: 0; padding: 0; font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif; }
        body {
            background: radial-gradient(circle at top, #18223d 0%, var(--bg) 60%);
            color: var(--text);
            min-height: 100vh;
            overflow-y: auto;
            padding-top: 78px;
            padding-bottom: 50px;
        }
        .sticky-bar {
            position: fixed;
            top: 0; left: 0; right: 0;
            z-index: 9999;
            background: rgba(10, 15, 29, 0.94);
            backdrop-filter: blur(18px);
            -webkit-backdrop-filter: blur(18px);
            border-bottom: 1px solid rgba(99, 102, 241, 0.35);
            padding: 12px 14px;
            display: flex;
            align-items: center;
            justify-content: space-between;
            gap: 10px;
            box-shadow: 0 10px 30px rgba(0,0,0,0.65);
        }
        .top-title { font-size: 13px; font-weight: 800; letter-spacing: 0.2px; }
        .top-sub { font-size: 11px; color: var(--muted); margin-top: 2px; }
        .top-action-btn {
            border: none;
            cursor: pointer;
            font-weight: 800;
            font-size: 12.5px;
            padding: 9px 14px;
            border-radius: 999px;
            color: #fff;
            background: linear-gradient(135deg, var(--accent1), var(--accent2));
            box-shadow: 0 6px 20px rgba(99,102,241,0.45);
            white-space: nowrap;
            transition: transform 0.15s ease;
        }
        .top-action-btn:active { transform: scale(0.95); }
        .top-action-ready {
            background: linear-gradient(135deg, #10b981, #059669);
            box-shadow: 0 6px 22px rgba(16,185,129,0.5);
            animation: pulseGlow 1.8s infinite;
        }
        @keyframes pulseGlow {
            0% { box-shadow: 0 0 0 0 rgba(16, 185, 129, 0.55); }
            70% { box-shadow: 0 0 0 10px rgba(16, 185, 129, 0); }
            100% { box-shadow: 0 0 0 0 rgba(16, 185, 129, 0); }
        }
        .progress-wrap {
            position: fixed;
            top: 64px; left: 0; right: 0;
            height: 3.5px;
            background: rgba(255,255,255,0.08);
            z-index: 9999;
        }
        .progress-fill {
            height: 100%;
            width: 0%;
            background: linear-gradient(90deg, var(--accent1), var(--cyan), var(--success));
            transition: width 1s linear;
        }
        .feed {
            max-width: 480px;
            margin: 0 auto;
            padding: 12px;
            display: flex;
            flex-direction: column;
            gap: 16px;
        }
        .hero-note {
            background: rgba(99, 102, 241, 0.12);
            border: 1px solid rgba(99, 102, 241, 0.3);
            border-radius: 16px;
            padding: 12px 14px;
            text-align: center;
            font-size: 12.5px;
            line-height: 1.45;
            color: #e0e7ff;
        }
        .ad-card {
            background: var(--card);
            border: 1px solid rgba(255,255,255,0.09);
            border-radius: 20px;
            overflow: hidden;
            box-shadow: 0 16px 32px rgba(0,0,0,0.45);
        }
        .ad-header {
            padding: 9px 14px;
            font-size: 11px;
            font-weight: 700;
            letter-spacing: 0.5px;
            color: #cbd5e1;
            display: flex;
            align-items: center;
            justify-content: space-between;
            border-bottom: 1px solid rgba(255,255,255,0.06);
        }
        .ad-badge {
            background: rgba(56, 189, 248, 0.14);
            color: #38bdf8;
            border: 1px solid rgba(56, 189, 248, 0.3);
            padding: 2px 8px;
            border-radius: 999px;
            font-size: 10px;
        }
        .ad-frame {
            width: 100%;
            height: 310px;
            border: none;
            background: #0d1323;
        }
        .ad-btn {
            display: flex;
            align-items: center;
            justify-content: center;
            gap: 6px;
            width: 100%;
            border: none;
            cursor: pointer;
            background: linear-gradient(135deg, #4f46e5, #7c3aed);
            color: #fff;
            text-decoration: none;
            padding: 13px 12px;
            font-size: 13.5px;
            font-weight: 800;
            letter-spacing: 0.2px;
            transition: opacity 0.2s ease;
        }
        .ad-btn-running {
            background: linear-gradient(135deg, #f59e0b, #ea580c);
        }
        .ad-btn-done {
            background: linear-gradient(135deg, #10b981, #059669);
        }

        /* Futuristic Glassmorphism Verified Popup Modal */
        .modal-backdrop {
            display: none;
            position: fixed;
            inset: 0;
            z-index: 99999;
            background: rgba(5, 8, 18, 0.78);
            backdrop-filter: blur(10px);
            -webkit-backdrop-filter: blur(10px);
            align-items: center;
            justify-content: center;
            padding: 20px;
        }
        .modal-backdrop.open { display: flex; }
        .modal-card {
            width: 100%;
            max-width: 340px;
            background: linear-gradient(165deg, rgba(26, 36, 61, 0.96), rgba(13, 19, 34, 0.98));
            border: 1px solid rgba(56, 189, 248, 0.35);
            border-radius: 26px;
            padding: 24px 20px;
            text-align: center;
            box-shadow: 0 25px 60px rgba(0, 0, 0, 0.8), 0 0 35px rgba(99, 102, 241, 0.28);
            animation: popIn 0.25s ease;
        }
        @keyframes popIn {
            from { transform: scale(0.88); opacity: 0; }
            to { transform: scale(1); opacity: 1; }
        }
        .modal-icon {
            width: 62px;
            height: 62px;
            margin: 0 auto 12px;
            border-radius: 18px;
            background: linear-gradient(135deg, #10b981, #38bdf8);
            display: flex;
            align-items: center;
            justify-content: center;
            font-size: 30px;
            box-shadow: 0 10px 25px rgba(16, 185, 129, 0.45);
        }
        .modal-title { font-size: 19px; font-weight: 800; margin-bottom: 6px; }
        .modal-count {
            display: inline-block;
            background: rgba(16, 185, 129, 0.14);
            border: 1px solid rgba(16, 185, 129, 0.35);
            color: #6ee7b7;
            font-size: 13px;
            font-weight: 700;
            padding: 5px 14px;
            border-radius: 999px;
            margin-bottom: 14px;
        }
        .modal-desc { font-size: 12.5px; color: #cbd5e1; margin-bottom: 20px; line-height: 1.45; }
        .modal-btns {
            display: grid;
            grid-template-columns: 1fr 1fr;
            gap: 10px;
        }
        .m-btn {
            border: none;
            cursor: pointer;
            padding: 13px 10px;
            border-radius: 14px;
            font-size: 13.5px;
            font-weight: 800;
            color: #fff;
        }
        .m-btn-play {
            background: linear-gradient(135deg, #10b981, #059669);
            box-shadow: 0 8px 20px rgba(16, 185, 129, 0.35);
        }
        .m-btn-more {
            background: linear-gradient(135deg, #6366f1, #7c3aed);
            box-shadow: 0 8px 20px rgba(99, 102, 241, 0.35);
        }
    </style>
</head>
<body>
    <div class="sticky-bar">
        <div>
            <div class="top-title">🎬 Watch & Unlock</div>
            <div id="subText" class="top-sub">Unlocked: <span id="unlockedCounter">{{ current_total }}</span> Videos</div>
        </div>
        <button id="topActionBtn" type="button" class="top-action-btn" onclick="handleTopPlay()">
            ⏳ {{ wait_sec }}s left
        </button>
    </div>
    <div class="progress-wrap"><div id="progressFill" class="progress-fill"></div></div>

    <div class="feed" id="adFeed">
        <div class="hero-note">
            ✨ Scroll through sponsors or tap <b>Play & Unlock 5/10/15 Videos</b> on any card below to visit & unlock bonus videos in <b>{{ wait_sec }} seconds</b>!
        </div>
    </div>

    <!-- Futuristic Glassmorphism Popup Modal -->
    <div class="modal-backdrop" id="rewardModal">
        <div class="modal-card">
            <div class="modal-icon">▶️</div>
            <div class="modal-title">Reward Unlocked!</div>
            <div class="modal-count" id="modalCountBadge">Total Unlocked: {{ current_total }}</div>
            <div class="modal-desc">
                Your 15-second watch is verified! Tap <b>Play Now</b> to watch your videos right away, or <b>More Unlock</b> to earn extra videos.
            </div>
            <div class="modal-btns">
                <button type="button" class="m-btn m-btn-play" onclick="playNowAndClose()">▶️ Play Now</button>
                <button type="button" class="m-btn m-btn-more" onclick="closeModalForMore()">➕ More Unlock</button>
            </div>
        </div>
    </div>

    <script>
        const tg = window.Telegram && window.Telegram.WebApp ? window.Telegram.WebApp : null;
        if (tg) {
            tg.ready();
            tg.expand();
        }

        const directUrl = "{{ ad_url }}";
        const waitSec = {{ wait_sec }};
        const uid = "{{ uid }}";
        const botType = "{{ bot_type }}";
        const botUsername = "{{ bot_username }}";

        let totalUnlocked = {{ current_total }};
        const rewardTiers = [5, 10, 15];

        const feed = document.getElementById("adFeed");
        const topActionBtn = document.getElementById("topActionBtn");
        const unlockedCounter = document.getElementById("unlockedCounter");
        const progressFill = document.getElementById("progressFill");
        const rewardModal = document.getElementById("rewardModal");
        const modalCountBadge = document.getElementById("modalCountBadge");

        let topTimerDone = false;
        let cardCount = 0;

        function updateUnlockedUI(newTotal) {
            totalUnlocked = newTotal;
            unlockedCounter.innerText = totalUnlocked;
            modalCountBadge.innerText = "Total Unlocked: " + totalUnlocked + " Videos";
            if (topTimerDone) {
                topActionBtn.innerText = "▶️ " + totalUnlocked + " • Play Now";
                topActionBtn.classList.add("top-action-ready");
            }
        }

        async function claimAdBonus(bonusAmount) {
            try {
                const resp = await fetch("/api/verify-ad", {
                    method: "POST",
                    headers: { "Content-Type": "application/json" },
                    body: JSON.stringify({
                        uid: uid,
                        bonus: bonusAmount,
                        bot_type: botType,
                        bot_username: botUsername,
                        send_now: false
                    })
                });
                const data = await resp.json();
                if (data && typeof data.total_unlocked === "number") {
                    updateUnlockedUI(data.total_unlocked);
                }
            } catch (e) {}
        }

        function startCardSponsorTimer(btnEl, amount) {
            if (btnEl.dataset.busy === "1") return;
            btnEl.dataset.busy = "1";
            btnEl.classList.add("ad-btn-running");

            // Open sponsor site in external browser / new tab
            if (tg && tg.openLink) {
                tg.openLink(directUrl);
            } else {
                window.open(directUrl, "_blank");
            }

            let left = waitSec;
            btnEl.innerText = "⏳ Verifying Sponsor... " + left + "s";
            const t = setInterval(async () => {
                left--;
                if (left > 0) {
                    btnEl.innerText = "⏳ Verifying Sponsor... " + left + "s";
                } else {
                    clearInterval(t);
                    btnEl.classList.remove("ad-btn-running");
                    btnEl.classList.add("ad-btn-done");
                    btnEl.innerText = "✅ +" + amount + " Videos Unlocked!";
                    await claimAdBonus(amount);
                    rewardModal.classList.add("open");
                }
            }, 1000);
        }

        function appendAdCards(count) {
            for (let i = 0; i < count; i++) {
                cardCount++;
                const tier = rewardTiers[(cardCount - 1) % rewardTiers.length];
                const card = document.createElement("div");
                card.className = "ad-card";

                const btn = document.createElement("button");
                btn.type = "button";
                btn.className = "ad-btn";
                btn.innerText = "▶️ Play & Unlock " + tier + " Videos";
                btn.onclick = () => startCardSponsorTimer(btn, tier);

                card.innerHTML = `
                    <div class="ad-header">
                        <span>SPONSORED OFFER #${cardCount}</span>
                        <span class="ad-badge">+${tier} VIDEOS</span>
                    </div>
                    <iframe class="ad-frame" src="${directUrl}" loading="lazy" sandbox="allow-scripts allow-same-origin allow-popups allow-forms"></iframe>
                `;
                card.appendChild(btn);
                feed.appendChild(card);
            }
        }

        appendAdCards(6);
        window.addEventListener("scroll", () => {
            if (window.innerHeight + window.scrollY >= document.body.offsetHeight - 400) {
                appendAdCards(3);
            }
        });

        // Main 15-second Top Bar timer
        let elapsed = 0;
        const mainInterval = setInterval(async () => {
            elapsed++;
            const left = Math.max(0, waitSec - elapsed);
            const pct = Math.min(100, Math.round((elapsed / waitSec) * 100));
            progressFill.style.width = pct + "%";

            if (left > 0) {
                topActionBtn.innerText = "⏳ " + left + "s left";
            } else {
                clearInterval(mainInterval);
                topTimerDone = true;
                await claimAdBonus(5);
                updateUnlockedUI(totalUnlocked);
                rewardModal.classList.add("open");
            }
        }, 1000);

        async function playNowAndClose() {
            topActionBtn.innerText = "Sending...";
            try {
                await fetch("/api/play-unlocked", {
                    method: "POST",
                    headers: { "Content-Type": "application/json" },
                    body: JSON.stringify({
                        uid: uid,
                        bot_type: botType,
                        bot_username: botUsername
                    })
                });
            } catch (e) {}
            if (tg) tg.close();
        }

        function handleTopPlay() {
            if (topTimerDone) {
                playNowAndClose();
            }
        }

        function closeModalForMore() {
            rewardModal.classList.remove("open");
        }
    </script>
</body>
</html>
"""

MAIN_EVENT_LOOP = None


@web_app.route("/")
def home():
    return f"Ningthibi Leikol Multi-Bot Engine Active! Running Bots: {len(RUNNING_TOKENS)}"


@web_app.route("/ads")
def ads_mini_app():
    uid = request.args.get("uid", "")
    bot_type = request.args.get("bot_type", "master")
    bot_username = request.args.get("bot_username", MASTER_BOT_USERNAME)
    ad_url = BOT_CONFIG.get("adsterra_direct_link") or "https://www.profitablecpmrate.com/"
    wait_sec = max(5, int(BOT_CONFIG.get("ad_watch_seconds", 15)))
    current_total = get_user_state(int(uid)).get("total_free_unlocked", 0) if uid.isdigit() else 0
    return render_template_string(
        ADSTERRA_MINI_APP_HTML,
        ad_url=ad_url,
        wait_sec=wait_sec,
        uid=uid,
        bot_type=bot_type,
        bot_username=bot_username,
        current_total=current_total,
    )


@web_app.route("/api/verify-ad", methods=["POST"])
def api_verify_ad():
    data = request.get_json(silent=True) or {}
    uid_str = str(data.get("uid", ""))
    bonus = int(data.get("bonus", BOT_CONFIG.get("free_video_limit", 5)))
    if not uid_str.isdigit():
        return jsonify({"ok": False, "error": "Invalid uid"}), 400

    uid = int(uid_str)
    st = get_user_state(uid)
    st["has_reward"] = True
    st["total_free_unlocked"] = st.get("total_free_unlocked", 0) + bonus
    if MAIN_EVENT_LOOP:
        asyncio.run_coroutine_threadsafe(sync_state_to_storage_channel(), MAIN_EVENT_LOOP)
    save_db(sync_cloud=False)
    return jsonify({"ok": True, "total_unlocked": st["total_free_unlocked"]})


@web_app.route("/api/play-unlocked", methods=["POST"])
def api_play_unlocked():
    data = request.get_json(silent=True) or {}
    uid_str = str(data.get("uid", ""))
    bot_type = data.get("bot_type", "master")
    bot_username = data.get("bot_username", MASTER_BOT_USERNAME)

    if not uid_str.isdigit():
        return jsonify({"ok": False, "error": "Invalid uid"}), 400

    uid = int(uid_str)
    if MAIN_EVENT_LOOP:
        asyncio.run_coroutine_threadsafe(
            send_unlocked_rewards_from_miniapp(uid, bot_type, bot_username),
            MAIN_EVENT_LOOP,
        )
    return jsonify({"ok": True})


async def send_unlocked_rewards_from_miniapp(user_id: int, bot_type: str, bot_username: str):
    target_token = BOT_CONFIG["master_token"]
    target_username = MASTER_BOT_USERNAME
    if bot_type == "personal":
        for b_list in USER_BOTS.values():
            for b in b_list:
                if b.get("username", "").lower() == str(bot_username).lower():
                    target_token = b["token"]
                    target_username = b["username"]
                    break

    bot_id = await get_cached_bot_id(target_token)
    await clear_previous_private_msgs(target_token, bot_id, user_id)
    await deliver_free_reward_videos(target_token, user_id, target_username, restart_from_zero=False)


def run_web():
    port = int(os.environ.get("PORT", 8080))
    web_app.run(host="0.0.0.0", port=port)


# =========================================================
# BUTTON, KEYBOARD & URL BUILDERS
# =========================================================
ANDROID_STORE_URL = "https://appteka.store/app/0bar348335"


def get_android_app_url() -> str:
    return BOT_CONFIG.get("apk_url") or ANDROID_STORE_URL


def get_ads_mini_app_url(user_id: int, bot_username: str, is_personal: bool) -> str:
    bot_type = "personal" if is_personal else "master"
    if RENDER_APP_URL:
        return f"{RENDER_APP_URL}/ads?uid={user_id}&bot_type={bot_type}&bot_username={bot_username}"
    return BOT_CONFIG.get("adsterra_direct_link") or "https://www.profitablecpmrate.com/"


def build_two_unlock_row(user_id: int, bot_username: str, is_personal: bool, is_private: bool = True) -> list:
    share_url = (
        f"https://t.me/{bot_username}?startgroup=unlock"
        if is_personal
        else f"https://t.me/{MASTER_BOT_USERNAME}?start=unlock"
    )
    ads_url = get_ads_mini_app_url(user_id, bot_username, is_personal)

    row = []
    if is_private and BOT_CONFIG.get("ads_enabled", True):
        if RENDER_APP_URL:
            row.append({"text": "🎬 Watch & Unlock", "web_app": {"url": ads_url}})
        else:
            row.append({"text": "🎬 Watch & Unlock", "url": ads_url})

    if not is_private:
        row.append({"text": "🔓 Share & Unlock", "url": f"https://t.me/{MASTER_BOT_USERNAME}?start=unlock"})
    elif not is_personal:
        row.append({"text": "🔓 Share & Unlock", "callback_data": "trigger_create_bot"})
    else:
        row.append({"text": "🔓 Share & Unlock", "url": share_url})
    return row


def build_main_keyboard(
    bot_username: str,
    is_private: bool = True,
    user_id: int = 0,
    is_personal: bool = False,
    owner_id: int = 0,
) -> dict:
    # 1. Personal Bot Owner Private Dashboard
    if is_personal and is_private and user_id == owner_id:
        rows = [
            [
                {"text": "📋 My Plan", "callback_data": "my_plan_invoice"},
                {"text": "▶️ PLAY VIDEOS", "callback_data": "play_free_videos"},
            ],
            build_two_unlock_row(user_id, bot_username, is_personal=True, is_private=True),
        ]
        if BOT_CONFIG.get("premium_enabled", True):
            rows.append([{"text": "💎 Premium", "callback_data": "open_premium_store"}])
        return {"inline_keyboard": rows}

    # 2. Master Bot Private Dashboard (ALWAYS shows direct [💎 Premium] when enabled!)
    android_url = get_android_app_url()
    if is_private:
        btn1 = {"text": BOT_CONFIG["btn1_name"], "web_app": {"url": BOT_CONFIG["btn1_url"]}}
        btn2 = {"text": BOT_CONFIG["btn2_name"], "url": android_url}
    else:
        btn1 = {"text": BOT_CONFIG["btn1_name"], "url": BOT_CONFIG["btn1_url"]}
        btn2 = {"text": BOT_CONFIG["btn2_name"], "url": android_url}

    rows = [
        [btn1, btn2],
        build_two_unlock_row(user_id, bot_username, is_personal=False, is_private=is_private),
    ]
    if is_private and BOT_CONFIG.get("premium_enabled", True):
        rows.append([{"text": "💎 Premium", "callback_data": "open_premium_store"}])

    return {"inline_keyboard": rows}


def build_free_video_card_keyboard(
    user_id: int,
    bot_username: str,
    has_more_free: bool = True,
    is_personal: bool = True,
) -> dict:
    android_url = get_android_app_url()
    rows = [
        [
            {"text": "🌐 iOS WebApp", "web_app": {"url": "https://manipurikhudolcom.blogspot.com"}},
            {"text": "📲 Android App", "url": android_url},
        ]
    ]

    if has_more_free:
        r2 = [{"text": "⏭ Next Video", "callback_data": "next_free_videos"}]
        if BOT_CONFIG.get("premium_enabled", True):
            r2.append({"text": "💎 Premium", "callback_data": "open_premium_store"})
        rows.append(r2)
    else:
        rows.append(build_two_unlock_row(user_id, bot_username, is_personal=is_personal, is_private=True))
        if BOT_CONFIG.get("premium_enabled", True):
            rows.append([{"text": "💎 Premium", "callback_data": "open_premium_store"}])

    rows.append([{"text": "🔙 Back", "callback_data": "back_to_main_reward"}])
    return {"inline_keyboard": rows}


def build_premium_video_keyboard(channel_id: str, bot_username: str, user_id: int, has_more: bool = True, is_personal: bool = True) -> dict:
    rows = []
    if has_more:
        rows.append([{"text": "⏭ Next Video", "callback_data": f"prem_next:{channel_id}"}])
    else:
        rows.append([{"text": "🔄 Watch Again From Start", "callback_data": f"prem_restart:{channel_id}"}])

    if BOT_CONFIG.get("premium_enabled", True):
        rows.append([{"text": "🛒 Buy Premium", "callback_data": "open_premium_store"}])

    rows.append(build_two_unlock_row(user_id, bot_username, is_personal=is_personal, is_private=True))
    rows.append([{"text": "🔙 Back", "callback_data": "back_to_main_reward"}])
    return {"inline_keyboard": rows}


def build_personal_bot_bottom_keyboard(user_id: int) -> dict:
    """
    Persistent Bottom Reply Keyboard for Personal Bot Owner:
    - Always includes [🎁 My Reward], active subscribed channels, [💎 Premium], and [📋 My Plan] (2 per row).
    """
    active_subs = get_active_user_subscriptions(user_id)
    all_buttons = [{"text": "🎁 My Reward"}]

    for cid in active_subs:
        ch_name = PREMIUM_CHANNELS.get(cid, {}).get("name", cid)
        all_buttons.append({"text": f"💎 {ch_name}"})

    if BOT_CONFIG.get("premium_enabled", True):
        all_buttons.append({"text": "💎 Premium"})

    all_buttons.append({"text": "📋 My Plan"})

    rows = [all_buttons[i:i + 2] for i in range(0, len(all_buttons), 2)]
    return {
        "keyboard": rows,
        "resize_keyboard": True,
        "is_persistent": True,
    }


async def send_master_reward_card(
    chat_id: int,
    first_name: str,
    p_username: str,
    user_msg_id_to_delete: int = 0,
):
    await clear_previous_private_msgs(
        BOT_CONFIG["master_token"],
        MASTER_BOT_ID,
        chat_id,
        user_msg_id=user_msg_id_to_delete,
    )

    st = get_user_state(chat_id)
    total_unlocked = st.get("total_free_unlocked", BOT_CONFIG["free_video_limit"])
    personal_bot_url = f"https://t.me/{p_username}?start=unlocked"
    join_unlock_url = BOT_CONFIG["unlock_url"]

    text = (
        f"🎉 <b>Successfully Unlocked Rewards, {first_name}!</b>\n\n"
        f"✅ <b>Verified Personal Bot:</b> @{p_username}\n"
        f"🎁 <b>Total Free Videos Unlocked:</b> <b>{total_unlocked} Videos</b>\n\n"
        "👇 <b>Choose an option below:</b>"
    )

    rows = [
        [
            {"text": "🔓 Join Unlock", "url": join_unlock_url},
            {"text": "🔓 Unlock Access", "url": personal_bot_url},
        ],
        build_two_unlock_row(chat_id, p_username, is_personal=True, is_private=True),
    ]
    if BOT_CONFIG.get("premium_enabled", True):
        rows.append([{"text": "💎 Premium", "callback_data": "open_premium_store"}])

    r1 = await tg_async(
        BOT_CONFIG["master_token"],
        "sendMessage",
        {"chat_id": chat_id, "text": text, "parse_mode": "HTML", "reply_markup": {"inline_keyboard": rows}},
    )
    if r1.get("ok"):
        await track_private_msg(MASTER_BOT_ID, chat_id, r1["result"]["message_id"])


async def send_my_plan_invoice(token: str, bot_id: int, chat_id: int, user_id: int, user_name: str, bot_username: str):
    USER_PAYMENT_FLOW.pop(str(chat_id), None)
    await clear_previous_private_msgs(token, bot_id, chat_id)
    active_subs = get_active_user_subscriptions(user_id)
    st = get_user_state(user_id)

    total_free = st.get("total_free_unlocked", 0)
    watched_free = st.get("free_watched_idx", 0)
    groups_cnt = len(st.get("unlocked_groups", []))

    lines = [
        "🧾 <b>SUBSCRIPTION & REWARD INVOICE</b>\n",
        f"👤 <b>Member:</b> {user_name} (<code>{user_id}</code>)",
        f"🤖 <b>Bot:</b> @{bot_username}",
        f"🎁 <b>Total Free Videos Unlocked:</b> <code>{total_free}</code> (Watched: <code>{watched_free}/{total_free}</code> | Groups Added: <code>{groups_cnt}</code>)\n",
        "━━━━━━━━━━━━━━━━━━━━",
    ]

    if not active_subs:
        lines.append("📭 <b>Active VIP Subscriptions:</b> <i>None</i>\n")
        lines.append("<i>Tap '💎 Upgrade / Buy' below to subscribe to a VIP channel!</i>")
    else:
        for idx, (cid, info) in enumerate(active_subs.items(), start=1):
            ch_name = PREMIUM_CHANNELS.get(cid, {}).get("name", cid)
            lines.append(
                f"<b>{idx}. 💎 {ch_name}</b> — <code>ACTIVE ✅</code>\n"
                f"   • <b>Plan:</b> {info.get('plan_label', 'VIP Plan')}\n"
                f"   • <b>Amount Paid:</b> {info.get('price', 'Paid')}\n"
                f"   • <b>Activated:</b> {format_ist_datetime(info.get('activated_at', 0))}\n"
                f"   • <b>Expires On:</b> {format_ist_datetime(info.get('expires_at', 0))}\n"
                "━━━━━━━━━━━━━━━━━━━━"
            )

    row1 = []
    if BOT_CONFIG.get("premium_enabled", True):
        row1.append({"text": "💎 Upgrade / Buy", "callback_data": "open_premium_store"})
    row1.append({"text": "▶️ PLAY VIDEOS", "callback_data": "play_free_videos"})

    res = await tg_async(
        token,
        "sendMessage",
        {
            "chat_id": chat_id,
            "text": "\n".join(lines),
            "parse_mode": "HTML",
            "reply_markup": {"inline_keyboard": [row1, [{"text": "🔙 Back", "callback_data": "back_to_main_reward"}]]},
        },
    )
    if res.get("ok"):
        await track_private_msg(bot_id, chat_id, res["result"]["message_id"])


# =========================================================
# PREMIUM STORE, PLANS, 5-MIN AUTO-DELETE QR & ADMIN APPROVAL
# =========================================================
async def send_premium_channel_store(token: str, bot_id: int, chat_id: int):
    if not BOT_CONFIG.get("premium_enabled", True):
        return

    USER_PAYMENT_FLOW.pop(str(chat_id), None)
    await clear_previous_private_msgs(token, bot_id, chat_id)

    lines = [
        "💎 <b>PREMIUM CHANNELS</b>\n",
        "✨ <i>Select a channel below to view plans & unlock exclusive content:</i>\n",
    ]

    buttons = []
    row = []
    for cid, ch in PREMIUM_CHANNELS.items():
        item_cnt = len(ch.get("videos", []))
        lines.append(f"• <b>{ch['name']}</b> ({item_cnt} Items) — <i>{ch.get('desc', '')}</i>")
        row.append({"text": f"💎 {ch['name']}", "callback_data": f"prem_ch:{cid}"})
        if len(row) == 2:
            buttons.append(row)
            row = []
    if row:
        buttons.append(row)

    buttons.append([{"text": "🔙 Back", "callback_data": "back_to_main_reward"}])

    res = await tg_async(
        token,
        "sendMessage",
        {"chat_id": chat_id, "text": "\n".join(lines), "parse_mode": "HTML", "reply_markup": {"inline_keyboard": buttons}},
    )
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

    plans = ch.get("plans", [])
    text = (
        f"💎 <b>{ch['name']} — Subscription Plans</b>\n\n"
        f"📝 {ch.get('desc', '')}\n"
        f"🎬 <b>Total Exclusive Items:</b> <code>{len(ch.get('videos', []))}</code>\n"
        "🔒 <i>Protected Content • Instant Activation</i>\n\n"
        "👇 <b>Choose your plan below:</b>"
    )

    buttons = []
    row = []
    for idx, p in enumerate(plans):
        row.append({"text": f"⏳ {p['label']} — {p['price']}", "callback_data": f"prem_plan:{channel_id}:{idx}"})
        if len(row) == 2:
            buttons.append(row)
            row = []
    if row:
        buttons.append(row)

    buttons.append([{"text": "🔙 Back", "callback_data": "open_premium_store"}])

    res = await tg_async(
        token,
        "sendMessage",
        {"chat_id": chat_id, "text": text, "parse_mode": "HTML", "reply_markup": {"inline_keyboard": buttons}},
    )
    if res.get("ok"):
        await track_private_msg(bot_id, chat_id, res["result"]["message_id"])


async def auto_expire_qr_after_5_mins(token: str, bot_id: int, chat_id: int, qr_msg_id: int, channel_id: str):
    await asyncio.sleep(300)
    flow = USER_PAYMENT_FLOW.get(str(chat_id))
    if flow and flow.get("qr_msg_id") == qr_msg_id:
        USER_PAYMENT_FLOW.pop(str(chat_id), None)
        await tg_async(token, "deleteMessage", {"chat_id": chat_id, "message_id": qr_msg_id})
        await send_channel_plans_card(token, bot_id, chat_id, channel_id)


async def send_payment_qr_card(token: str, bot_id: int, chat_id: int, channel_id: str, plan_idx: int):
    if not BOT_CONFIG.get("premium_enabled", True):
        return
    ch = PREMIUM_CHANNELS.get(channel_id)
    if not ch or plan_idx >= len(ch.get("plans", [])):
        return

    plan = ch["plans"][plan_idx]
    await clear_previous_private_msgs(token, bot_id, chat_id)

    upi_id = BOT_CONFIG["upi_id"]
    caption = (
        "💳 <b>COMPLETE YOUR VIP PAYMENT</b>\n\n"
        f"📺 <b>Channel:</b> {ch['name']}\n"
        f"⏳ <b>Plan Duration:</b> {plan['label']}\n"
        f"💰 <b>Amount to Pay:</b> <b>{plan['price']}</b>\n"
        f"🏦 <b>UPI ID:</b> <code>{upi_id}</code>\n"
        "⏱ <i>Note: This QR code expires automatically in 5 minutes.</i>\n\n"
        "📲 <b>Steps to Activate:</b>\n"
        "1️⃣ Tap <b>'📋 Copy UPI ID'</b> below or scan the QR code.\n"
        f"2️⃣ Pay <b>{plan['price']}</b> via GPay / PhonePe / Paytm / UPI.\n"
        "3️⃣ <b>Directly send your Payment Screenshot or 12-digit UTR number in chat now!</b>"
    )

    kb = {
        "inline_keyboard": [
            [
                {"text": "📋 Copy UPI ID", "copy_text": {"text": upi_id}},
                {"text": "📤 Submit Proof", "callback_data": f"submit_proof:{channel_id}:{plan_idx}"},
            ],
            [{"text": "🔙 Back", "callback_data": f"prem_ch:{channel_id}"}],
        ]
    }

    sent_res = None
    if BOT_CONFIG.get("qr_file_id"):
        if token == BOT_CONFIG["master_token"]:
            sent_res = await tg_async(
                token,
                "sendPhoto",
                {"chat_id": chat_id, "photo": BOT_CONFIG["qr_file_id"], "caption": caption, "parse_mode": "HTML", "reply_markup": kb},
            )
        else:
            sent_res = await asyncio.to_thread(
                relay_photo_via_personal_bot_sync,
                BOT_CONFIG["master_token"],
                token,
                BOT_CONFIG["qr_file_id"],
                chat_id,
                caption,
                kb,
            )

    if not sent_res or not sent_res.get("ok"):
        sent_res = await tg_async(
            token,
            "sendPhoto",
            {"chat_id": chat_id, "photo": BOT_CONFIG["qr_image_url"], "caption": caption, "parse_mode": "HTML", "reply_markup": kb},
        )

    if not sent_res or not sent_res.get("ok"):
        sent_res = await tg_async(
            token,
            "sendMessage",
            {"chat_id": chat_id, "text": caption, "parse_mode": "HTML", "reply_markup": kb},
        )

    qr_msg_id = 0
    if sent_res and sent_res.get("ok"):
        qr_msg_id = sent_res["result"]["message_id"]
        await track_private_msg(bot_id, chat_id, qr_msg_id)
        asyncio.create_task(auto_expire_qr_after_5_mins(token, bot_id, chat_id, qr_msg_id, channel_id))

    USER_PAYMENT_FLOW[str(chat_id)] = {
        "channel_id": channel_id,
        "plan_idx": plan_idx,
        "awaiting_proof": True,
        "bot_token": token,
        "qr_msg_id": qr_msg_id,
    }


async def handle_user_payment_proof_submission(token: str, bot_id: int, bot_username: str, msg: dict) -> bool:
    sender = msg.get("from", {})
    uid = sender.get("id", 0)
    flow = USER_PAYMENT_FLOW.get(str(uid))
    if not flow or not flow.get("awaiting_proof"):
        return False

    has_photo = bool(msg.get("photo"))
    has_doc = bool(msg.get("document"))
    utr_text = (msg.get("text") or msg.get("caption") or "").strip()

    if utr_text.startswith("/") or utr_text in ("🎁 My Reward", "📋 My Plan", "💎 Premium", "🛒 Buy Premium", "🔓 Unlock Access", "➕ Unlock More") or utr_text.startswith("💎 "):
        if not (has_photo or has_doc):
            return False

    if not (has_photo or has_doc or utr_text):
        return False

    ch_id = flow["channel_id"]
    plan_idx = flow["plan_idx"]
    ch = PREMIUM_CHANNELS.get(ch_id)
    if not ch or plan_idx >= len(ch.get("plans", [])):
        USER_PAYMENT_FLOW.pop(str(uid), None)
        return False

    plan = ch["plans"][plan_idx]
    USER_PAYMENT_FLOW.pop(str(uid), None)
    user_name = sender.get("first_name", "User")
    username_tag = f"@{sender['username']}" if sender.get("username") else "No Username"

    pay_id = f"{uid}_{int(time.time())}"
    PENDING_PAYMENTS[pay_id] = {
        "user_id": uid,
        "user_name": user_name,
        "channel_id": ch_id,
        "plan_label": plan["label"],
        "days": plan["days"],
        "price": plan["price"],
        "bot_token": token,
        "bot_username": bot_username,
    }

    await clear_previous_private_msgs(token, bot_id, uid, user_msg_id=msg.get("message_id", 0))
    ack = await tg_async(
        token,
        "sendMessage",
        {
            "chat_id": uid,
            "text": (
                "⏳ <b>Subscription Request Submitted!</b>\n\n"
                f"📺 <b>Channel:</b> {ch['name']}\n"
                f"⏳ <b>Plan:</b> {plan['label']} ({plan['price']})\n"
                "🔍 <i>Admin is verifying your payment. You will receive instant VIP access once approved!</i>"
            ),
            "parse_mode": "HTML",
            "reply_markup": {"inline_keyboard": [[{"text": "🔙 Back", "callback_data": "back_to_main_reward"}]]},
        },
    )
    if ack.get("ok"):
        await track_private_msg(bot_id, uid, ack["result"]["message_id"])

    admin_caption = (
        "🔔 <b>NEW SUBSCRIPTION PAYMENT REQUEST</b>\n\n"
        f"👤 <b>User:</b> {user_name} ({username_tag})\n"
        f"🆔 <b>User ID:</b> <code>{uid}</code>\n"
        f"🤖 <b>Via Bot:</b> @{bot_username}\n"
        f"📺 <b>Channel:</b> <b>{ch['name']}</b>\n"
        f"⏳ <b>Plan:</b> <b>{plan['label']}</b>\n"
        f"💰 <b>Price:</b> <b>{plan['price']}</b>\n"
        f"🧾 <b>UTR / Proof:</b> <code>{utr_text or 'Screenshot Attached'}</code>"
    )

    admin_kb = {
        "inline_keyboard": [[{"text": "✅ Approve", "callback_data": f"pay_ok:{pay_id}"}, {"text": "❌ Decline", "callback_data": f"pay_no:{pay_id}"}]]
    }

    if has_photo:
        biggest_photo_id = msg["photo"][-1]["file_id"]
        if token == BOT_CONFIG["master_token"]:
            await tg_async(
                BOT_CONFIG["master_token"],
                "sendPhoto",
                {"chat_id": ADMIN_ID, "photo": biggest_photo_id, "caption": admin_caption, "parse_mode": "HTML", "reply_markup": admin_kb},
            )
        else:
            await asyncio.to_thread(
                relay_photo_via_personal_bot_sync,
                token,
                BOT_CONFIG["master_token"],
                biggest_photo_id,
                ADMIN_ID,
                admin_caption,
                admin_kb,
            )
    else:
        await tg_async(
            BOT_CONFIG["master_token"],
            "sendMessage",
            {"chat_id": ADMIN_ID, "text": admin_caption, "parse_mode": "HTML", "reply_markup": admin_kb},
        )

    return True


# =========================================================
# CONTENT DELIVERY ENGINES (FAST CACHED + FULL COUNT)
# =========================================================
async def deliver_free_reward_videos(
    token: str,
    user_id: int,
    bot_username: str,
    restart_from_zero: bool = False,
):
    state = get_user_state(user_id)
    pool = FREE_VIDEOS
    is_personal = (token != BOT_CONFIG["master_token"])
    bot_id = await get_cached_bot_id(token)

    total_unlocked = state.get("total_free_unlocked", 0)
    if total_unlocked <= 0:
        total_unlocked = BOT_CONFIG["free_video_limit"]
        state["total_free_unlocked"] = total_unlocked

    if not pool:
        r = await tg_async(
            token,
            "sendMessage",
            {
                "chat_id": user_id,
                "text": (
                    f"🎁 <b>My Free Rewards ({total_unlocked} Videos Unlocked)</b>\n"
                    "<i>(Videos will appear here as soon as Admin uploads them!)</i>"
                ),
                "parse_mode": "HTML",
                "reply_markup": build_free_video_card_keyboard(user_id, bot_username, has_more_free=False, is_personal=is_personal),
            },
        )
        if r.get("ok") and bot_id:
            await track_private_msg(bot_id, user_id, r["result"]["message_id"])
        return

    if restart_from_zero or state.get("free_watched_idx", 0) >= total_unlocked:
        state["free_watched_idx"] = 0

    start_idx = state.get("free_watched_idx", 0)
    remaining_unlocked = total_unlocked - start_idx
    batch_size = BOT_CONFIG["free_video_limit"]
    to_send = min(batch_size, remaining_unlocked)

    delivered_in_batch = 0
    attempts = 0
    max_attempts = max(to_send * 3, len(pool) + to_send)

    while delivered_in_batch < to_send and attempts < max_attempts:
        attempts += 1
        vid_item = pool[state["pool_cursor"] % len(pool)]
        state["pool_cursor"] += 1

        next_watched_pos = state["free_watched_idx"] + 1
        is_still_more = next_watched_pos < total_unlocked
        video_kb = build_free_video_card_keyboard(user_id, bot_username, has_more_free=is_still_more, is_personal=is_personal)

        custom_cap = (vid_item.get("caption") or "").strip()
        video_caption = (
            f"{custom_cap}\n\n" if custom_cap else ""
        ) + (
            f"🎬 <b>Free Reward Video #{next_watched_pos} / {total_unlocked}</b>\n\n"
            "✨ <b>Watch unlimited videos in one place!</b>\n"
            "👇 <i>Tap iOS WebApp or Android App below:</i>"
        )

        sent_res = None
        if not is_personal:
            sent_res = await tg_async(
                token,
                "sendVideo",
                {"chat_id": user_id, "video": vid_item["file_id"], "caption": video_caption, "parse_mode": "HTML", "reply_markup": video_kb},
            )
        else:
            bot_cache = vid_item.setdefault("bot_file_ids", {})
            cached_p_file_id = bot_cache.get(bot_username)

            if cached_p_file_id:
                sent_res = await tg_async(
                    token,
                    "sendVideo",
                    {"chat_id": user_id, "video": cached_p_file_id, "caption": video_caption, "parse_mode": "HTML", "reply_markup": video_kb},
                )

            if not sent_res or not sent_res.get("ok"):
                sent_res = await asyncio.to_thread(
                    relay_video_via_personal_bot_sync,
                    BOT_CONFIG["master_token"],
                    token,
                    vid_item["file_id"],
                    user_id,
                    video_caption,
                    video_kb,
                    False,
                )
                if sent_res.get("ok"):
                    new_p_file_id = sent_res.get("result", {}).get("video", {}).get("file_id")
                    if new_p_file_id:
                        bot_cache[bot_username] = new_p_file_id

        if sent_res and sent_res.get("ok"):
            state["free_watched_idx"] = next_watched_pos
            delivered_in_batch += 1
            if bot_id:
                await track_private_msg(bot_id, user_id, sent_res["result"]["message_id"])

        await asyncio.sleep(0.15)

    save_db(sync_cloud=True)


async def deliver_premium_channel_videos(
    token: str,
    user_id: int,
    bot_username: str,
    channel_id: str,
    restart_from_zero: bool = False,
):
    active_subs = get_active_user_subscriptions(user_id)
    is_personal = (token != BOT_CONFIG["master_token"])

    if channel_id not in active_subs:
        bot_id = await get_cached_bot_id(token)
        await send_premium_channel_store(token, bot_id, user_id)
        return

    ch = PREMIUM_CHANNELS.get(channel_id)
    if not ch:
        return

    await clear_user_premium_videos(user_id)

    st = get_user_state(user_id)
    st["active_premium_channel"] = channel_id

    pool = ch.get("videos", [])
    if not pool:
        r = await tg_async(
            token,
            "sendMessage",
            {
                "chat_id": user_id,
                "text": (
                    f"💎 <b>{ch['name']} — Active VIP Access</b>\n\n"
                    "<i>Admin is uploading new videos & stories to this channel. Check back shortly!</i>"
                ),
                "parse_mode": "HTML",
                "reply_markup": build_premium_video_keyboard(channel_id, bot_username, user_id, has_more=False, is_personal=is_personal),
            },
        )
        if r.get("ok"):
            ACTIVE_PREMIUM_MSGS.setdefault(str(user_id), []).append(
                {"bot_token": token, "chat_id": user_id, "message_id": r["result"]["message_id"]}
            )
            save_db(sync_cloud=True)
        return

    sub_info = active_subs[channel_id]
    if restart_from_zero:
        sub_info["idx"] = 0

    start_idx = sub_info.get("idx", 0)
    total_items = len(pool)

    if start_idx >= total_items:
        r_end = await tg_async(
            token,
            "sendMessage",
            {
                "chat_id": user_id,
                "text": (
                    f"✅ <b>You've watched all {total_items} item{'s' if total_items != 1 else ''} in {ch['name']}!</b>\n\n"
                    "<i>Tap 'Watch Again From Start' to replay from #1, or 'Buy Premium' to explore other channels.</i>"
                ),
                "parse_mode": "HTML",
                "reply_markup": build_premium_video_keyboard(channel_id, bot_username, user_id, has_more=False, is_personal=is_personal),
            },
        )
        if r_end.get("ok"):
            ACTIVE_PREMIUM_MSGS.setdefault(str(user_id), []).append(
                {"bot_token": token, "chat_id": user_id, "message_id": r_end["result"]["message_id"]}
            )
            save_db(sync_cloud=True)
        return

    batch_limit = BOT_CONFIG.get("premium_batch_limit", 20)
    remaining_items = total_items - start_idx
    to_send = min(batch_limit, remaining_items)
    has_more_after_this = (start_idx + to_send) < total_items
    video_kb = build_premium_video_keyboard(channel_id, bot_username, user_id, has_more=has_more_after_this, is_personal=is_personal)

    for _ in range(to_send):
        item_num = sub_info["idx"] + 1
        item = pool[sub_info["idx"]]
        sub_info["idx"] += 1

        if item.get("type") == "story":
            story_msg = (
                f"📖 <b>{ch['name']} — Story #{item_num}/{total_items}</b>\n\n"
                f"{item.get('text', '')}\n\n"
                "🔒 <i>VIP Protected Story (Copying & Forwarding Disabled)</i>"
            )
            sent_res = await tg_async(
                token,
                "sendMessage",
                {"chat_id": user_id, "text": story_msg[:4090], "parse_mode": "HTML", "protect_content": True, "reply_markup": video_kb},
            )
            if sent_res and sent_res.get("ok"):
                ACTIVE_PREMIUM_MSGS.setdefault(str(user_id), []).append(
                    {"bot_token": token, "chat_id": user_id, "message_id": sent_res["result"]["message_id"]}
                )
            await asyncio.sleep(0.15)
            continue

        custom_cap = (item.get("caption") or "").strip()
        cap = (
            f"{custom_cap}\n\n" if custom_cap else ""
        ) + (
            f"💎 <b>{ch['name']}</b> • Video #{item_num}/{total_items}\n"
            "🔒 <i>VIP Protected Content (Forwarding & Saving Disabled)</i>"
        )

        sent_res = None
        if not is_personal:
            sent_res = await tg_async(
                token,
                "sendVideo",
                {"chat_id": user_id, "video": item["file_id"], "caption": cap, "parse_mode": "HTML", "protect_content": True, "reply_markup": video_kb},
            )
        else:
            bot_cache = item.setdefault("bot_file_ids", {})
            cached_p_file_id = bot_cache.get(bot_username)

            if cached_p_file_id:
                sent_res = await tg_async(
                    token,
                    "sendVideo",
                    {"chat_id": user_id, "video": cached_p_file_id, "caption": cap, "parse_mode": "HTML", "protect_content": True, "reply_markup": video_kb},
                )

            if not sent_res or not sent_res.get("ok"):
                sent_res = await asyncio.to_thread(
                    relay_video_via_personal_bot_sync,
                    BOT_CONFIG["master_token"],
                    token,
                    item["file_id"],
                    user_id,
                    cap,
                    video_kb,
                    True,
                )
                if sent_res.get("ok"):
                    new_p_id = sent_res.get("result", {}).get("video", {}).get("file_id")
                    if new_p_id:
                        bot_cache[bot_username] = new_p_id

        if sent_res and sent_res.get("ok"):
            ACTIVE_PREMIUM_MSGS.setdefault(str(user_id), []).append(
                {"bot_token": token, "chat_id": user_id, "message_id": sent_res["result"]["message_id"]}
            )
        await asyncio.sleep(0.15)

    save_db(sync_cloud=True)


# =========================================================
# ADMIN CONTROL PANEL (ONLY FOR USER ID: 8844973990)
# =========================================================
async def prune_deleted_user_bots():
    changed = False
    for uid_str in list(USER_BOTS.keys()):
        alive = []
        for b in USER_BOTS[uid_str]:
            me = await tg_async(b["token"], "getMe")
            if is_token_revoked_or_deleted(me):
                changed = True
                RUNNING_TOKENS.discard(b["token"])
                BOT_ID_CACHE.pop(b["token"], None)
                st = get_user_state(int(uid_str))
                st["has_reward"] = False
                st["active_personal_bot_id"] = 0
                st["active_personal_username"] = ""
                st["active_personal_token"] = ""
            else:
                alive.append(b)
        if alive:
            USER_BOTS[uid_str] = alive
        else:
            USER_BOTS.pop(uid_str, None)
    if changed:
        save_db(sync_cloud=True)


def get_admin_panel():
    status_icon = "🟢 ON (Active)" if BOT_CONFIG["bot_active"] else "🔴 OFF (Paused)"
    toggle_label = "🔴 Turn Bot OFF" if BOT_CONFIG["bot_active"] else "🟢 Turn Bot ON"
    prem_icon = "🟢 ENABLED" if BOT_CONFIG.get("premium_enabled", True) else "🔴 DISABLED"
    ads_icon = "🟢 ON" if BOT_CONFIG.get("ads_enabled", True) else "🔴 OFF"
    total_user_bots = sum(len(v) for v in USER_BOTS.values())
    total_prem_vids = sum(len(ch.get("videos", [])) for ch in PREMIUM_CHANNELS.values())

    text = (
        "🛠 <b>MASTER ADMIN CONTROL PANEL</b>\n"
        f"👤 <b>Admin ID:</b> <code>{ADMIN_ID}</code>\n"
        f"📡 <b>Bot Status:</b> {status_icon} | <b>Premium:</b> {prem_icon}\n"
        f"📺 <b>Adsterra Ads:</b> {ads_icon} ({BOT_CONFIG.get('ad_watch_seconds', 15)}s Timer)\n"
        f"🤖 <b>Active User Personal Bots:</b> <code>{total_user_bots}</code>\n"
        f"🎬 <b>Free Videos Pool:</b> <code>{len(FREE_VIDEOS)}</code> (Unlock Batch: <code>{BOT_CONFIG['free_video_limit']}</code>)\n"
        f"💎 <b>Premium Channels:</b> <code>{len(PREMIUM_CHANNELS)}</code> (Total Items: <code>{total_prem_vids}</code>)\n"
        f"🏦 <b>UPI ID:</b> <code>{BOT_CONFIG['upi_id']}</code>\n\n"
        "👇 <b>Tap any button below to view current value & manage:</b>"
    )

    keyboard = {
        "inline_keyboard": [
            [{"text": toggle_label, "callback_data": "adm:toggle_bot"}],
            [
                {"text": "📝 Edit Reply Text", "callback_data": "adm:edit_caption"},
                {"text": "🖼 Edit Image URL", "callback_data": "adm:edit_image"},
            ],
            [
                {"text": "🎥 Edit Video URL", "callback_data": "adm:edit_video"},
                {"text": "📦 Edit App URL / APK", "callback_data": "adm:edit_apk"},
            ],
            [
                {"text": "🔘 Edit Btn 1 (iOS WebApp)", "callback_data": "adm:edit_btn1"},
                {"text": "🔘 Edit Btn 2 (Android)", "callback_data": "adm:edit_btn2"},
            ],
            [
                {"text": "🔘 Edit Btn 3 (Unlock)", "callback_data": "adm:edit_btn3"},
                {"text": "🔑 Change Bot Token", "callback_data": "adm:edit_token"},
            ],
            [
                {"text": "💳 Edit UPI ID & QR Code", "callback_data": "adm:edit_upi_qr"},
                {"text": "📢 Storage Channel ID", "callback_data": "adm:edit_channel"},
            ],
            [
                {"text": "🎬 Upload Free Videos", "callback_data": "adm:upload_free"},
                {"text": "💎 Premium Mgmt & Upload", "callback_data": "adm:prem_menu"},
            ],
            [
                {"text": "📺 Adsterra Ads Settings", "callback_data": "adm:ads_menu"},
                {"text": "🔢 Free/Premium Batch Limit", "callback_data": "adm:edit_limits"},
            ],
            [
                {"text": f"🤖 Users Bot List & Tokens ({total_user_bots})", "callback_data": "adm:user_bots"},
                {"text": "➕ Restore Personal Bot", "callback_data": "adm:add_pbot"},
            ],
            [{"text": "❌ Close Panel", "callback_data": "adm:close"}],
        ]
    }
    return text, keyboard


def get_admin_ads_menu():
    enabled = BOT_CONFIG.get("ads_enabled", True)
    toggle_btn = "🔴 Disable Adsterra Ads" if enabled else "🟢 Enable Adsterra Ads"
    text = (
        "📺 <b>ADSTERRA WATCH & UNLOCK SETTINGS</b>\n\n"
        f"• <b>Status:</b> {'🟢 ENABLED' if enabled else '🔴 DISABLED'}\n"
        f"• <b>Direct Link:</b> <code>{BOT_CONFIG.get('adsterra_direct_link')}</code>\n"
        f"• <b>Verify Timer:</b> <code>{BOT_CONFIG.get('ad_watch_seconds', 15)} Seconds</code>\n\n"
        "<i>Users watch vertical scrollable ads for 15s inside the Mini App to unlock 5/10/15 videos!</i>"
    )
    kb = {
        "inline_keyboard": [
            [{"text": toggle_btn, "callback_data": "adm:toggle_ads"}],
            [{"text": "🔗 Change Adsterra Direct Link", "callback_data": "adm:edit_ad_link"}],
            [{"text": "🔙 Back to Admin Panel", "callback_data": "adm:back"}],
        ]
    }
    return text, kb


def get_admin_premium_menu():
    prem_enabled = BOT_CONFIG.get("premium_enabled", True)
    toggle_prem_btn = "🔴 Disable Premium Section" if prem_enabled else "🟢 Enable Premium Section"
    status_str = "🟢 ENABLED (Visible to Users)" if prem_enabled else "🔴 DISABLED (Hidden from Users)"

    lines = [
        "💎 <b>PREMIUM MANAGEMENT & CONTENT UPLOAD</b>\n",
        f"📡 <b>Premium Section Status:</b> {status_str}\n",
    ]
    buttons = [[{"text": toggle_prem_btn, "callback_data": "adm:toggle_premium"}]]

    for cid, ch in PREMIUM_CHANNELS.items():
        v_cnt = len(ch.get("videos", []))
        p_cnt = len(ch.get("plans", []))
        lines.append(f"• <b>{ch['name']}</b> — {p_cnt} Plans | {v_cnt} Videos/Stories")
        buttons.append(
            [
                {"text": f"📤 Upload ({ch['name']})", "callback_data": f"adm:up_pch:{cid}"},
                {"text": f"⚙️ Plans ({ch['name']})", "callback_data": f"adm:pl_pch:{cid}"},
            ]
        )

    buttons.append([{"text": "➕ Add New Premium Channel", "callback_data": "adm:new_pch"}])
    buttons.append([{"text": "🔙 Back to Admin Panel", "callback_data": "adm:back"}])
    return "\n".join(lines), {"inline_keyboard": buttons}


async def handle_admin_callback(token: str, chat_id: int, message_id: int, cb_id: str, data: str):
    parts = data.split(":")
    action = parts[1]
    back_kb = {"inline_keyboard": [[{"text": "🔙 Back to Admin Panel", "callback_data": "adm:back"}]]}

    await clear_previous_admin_msgs(token, keep_msg_id=message_id)

    if action == "toggle_bot":
        BOT_CONFIG["bot_active"] = not BOT_CONFIG["bot_active"]
        save_db(sync_cloud=True)
        await tg_async(token, "answerCallbackQuery", {"callback_query_id": cb_id, "text": f"Bot is now {'ON 🟢' if BOT_CONFIG['bot_active'] else 'OFF 🔴'}"})
        text, kb = get_admin_panel()
        await tg_async(token, "editMessageText", {"chat_id": chat_id, "message_id": message_id, "text": text, "parse_mode": "HTML", "reply_markup": kb})
        return

    if action == "toggle_ads":
        BOT_CONFIG["ads_enabled"] = not BOT_CONFIG.get("ads_enabled", True)
        save_db(sync_cloud=True)
        await tg_async(token, "answerCallbackQuery", {"callback_query_id": cb_id, "text": f"Ads {'ON 🟢' if BOT_CONFIG['ads_enabled'] else 'OFF 🔴'}"})
        t, kb = get_admin_ads_menu()
        await tg_async(token, "editMessageText", {"chat_id": chat_id, "message_id": message_id, "text": t, "parse_mode": "HTML", "reply_markup": kb})
        return

    if action == "ads_menu":
        admin_pending_action.pop(ADMIN_ID, None)
        await tg_async(token, "answerCallbackQuery", {"callback_query_id": cb_id})
        t, kb = get_admin_ads_menu()
        await tg_async(token, "editMessageText", {"chat_id": chat_id, "message_id": message_id, "text": t, "parse_mode": "HTML", "reply_markup": kb})
        return

    if action == "toggle_premium":
        BOT_CONFIG["premium_enabled"] = not BOT_CONFIG.get("premium_enabled", True)
        save_db(sync_cloud=True)
        state_lbl = "ENABLED 🟢" if BOT_CONFIG["premium_enabled"] else "DISABLED 🔴"
        await tg_async(token, "answerCallbackQuery", {"callback_query_id": cb_id, "text": f"Premium Section {state_lbl}"})
        t, kb = get_admin_premium_menu()
        await tg_async(token, "editMessageText", {"chat_id": chat_id, "message_id": message_id, "text": t, "parse_mode": "HTML", "reply_markup": kb})
        return

    if action == "close":
        admin_pending_action.pop(ADMIN_ID, None)
        ADMIN_PANEL_MSGS.clear()
        await tg_async(token, "answerCallbackQuery", {"callback_query_id": cb_id})
        await tg_async(token, "deleteMessage", {"chat_id": chat_id, "message_id": message_id})
        return

    if action == "back":
        admin_pending_action.pop(ADMIN_ID, None)
        await prune_deleted_user_bots()
        await tg_async(token, "answerCallbackQuery", {"callback_query_id": cb_id})
        text, kb = get_admin_panel()
        await tg_async(token, "editMessageText", {"chat_id": chat_id, "message_id": message_id, "text": text, "parse_mode": "HTML", "reply_markup": kb})
        return

    if action == "prem_menu":
        admin_pending_action.pop(ADMIN_ID, None)
        await tg_async(token, "answerCallbackQuery", {"callback_query_id": cb_id})
        t, kb = get_admin_premium_menu()
        await tg_async(token, "editMessageText", {"chat_id": chat_id, "message_id": message_id, "text": t, "parse_mode": "HTML", "reply_markup": kb})
        return

    if action == "new_pch":
        admin_pending_action[ADMIN_ID] = "new_pch"
        await tg_async(token, "answerCallbackQuery", {"callback_query_id": cb_id})
        await tg_async(
            token,
            "editMessageText",
            {
                "chat_id": chat_id,
                "message_id": message_id,
                "text": "➕ <b>CREATE NEW PREMIUM CHANNEL</b>\n\n✍️ <b>Send Channel Name & Description separated by <code>|</code></b>\nExample:\n<code>VIP Gold Series | Exclusive HD Full Episodes</code>",
                "parse_mode": "HTML",
                "reply_markup": {"inline_keyboard": [[{"text": "🔙 Back", "callback_data": "adm:prem_menu"}]]},
            },
        )
        return

    if action == "up_pch" and len(parts) > 2:
        cid = parts[2]
        ch = PREMIUM_CHANNELS.get(cid)
        if not ch:
            return
        admin_pending_action[ADMIN_ID] = f"up_pch:{cid}"
        await tg_async(token, "answerCallbackQuery", {"callback_query_id": cb_id})
        await tg_async(
            token,
            "editMessageText",
            {
                "chat_id": chat_id,
                "message_id": message_id,
                "text": (
                    f"📤 <b>UPLOAD CONTENT TO: {ch['name']}</b>\n"
                    f"📦 Current Items in {ch['name']}: <code>{len(ch.get('videos', []))}</code>\n\n"
                    "👇 <b>Send Videos OR Written Story Script Messages now!</b>\n"
                    "<i>(Send <code>clear</code> to reset this channel's content)</i>"
                ),
                "parse_mode": "HTML",
                "reply_markup": {"inline_keyboard": [[{"text": "🔙 Back to Premium Menu", "callback_data": "adm:prem_menu"}]]},
            },
        )
        return

    if action == "pl_pch" and len(parts) > 2:
        cid = parts[2]
        ch = PREMIUM_CHANNELS.get(cid)
        if not ch:
            return
        admin_pending_action[ADMIN_ID] = f"pl_pch:{cid}"
        cur_plans = "\n".join([f"• {p['label']} ({p['days']} days) — {p['price']}" for p in ch.get("plans", [])])
        await tg_async(token, "answerCallbackQuery", {"callback_query_id": cb_id})
        await tg_async(
            token,
            "editMessageText",
            {
                "chat_id": chat_id,
                "message_id": message_id,
                "text": (
                    f"⚙️ <b>EDIT PLANS FOR: {ch['name']}</b>\n\n"
                    f"<b>Current Plans:</b>\n{cur_plans or 'None'}\n\n"
                    "✍️ <b>Send new plans (one per line) as:</b>\n<code>Label | Days | Price</code>\n\n"
                    "<i>(Or send <code>DELETE_CHANNEL</code> to remove this channel)</i>"
                ),
                "parse_mode": "HTML",
                "reply_markup": {"inline_keyboard": [[{"text": "🔙 Back to Premium Menu", "callback_data": "adm:prem_menu"}]]},
            },
        )
        return

    if action == "user_bots":
        await tg_async(token, "answerCallbackQuery", {"callback_query_id": cb_id, "text": "Checking live bots..."})
        await prune_deleted_user_bots()
        if not USER_BOTS or sum(len(v) for v in USER_BOTS.values()) == 0:
            await tg_async(
                token,
                "editMessageText",
                {"chat_id": chat_id, "message_id": message_id, "text": "🤖 <b>Users Created Personal Bot List & Tokens</b>\n\n<i>No active personal bots right now.</i>", "parse_mode": "HTML", "reply_markup": back_kb},
            )
            return

        lines = ["🤖 <b>ACTIVE USERS PERSONAL BOTS & TOKENS:</b>\n"]
        count = 0
        for uid, bots in USER_BOTS.items():
            st = get_user_state(int(uid))
            for b in bots:
                count += 1
                lines.append(
                    f"<b>{count}. Owner User ID:</b> <code>{uid}</code>\n"
                    f"   • <b>Bot:</b> @{b['username']} (Free Unlocked: <code>{st.get('total_free_unlocked', 0)}</code>)\n"
                    f"   • <b>Token:</b> <code>{b['token']}</code>\n"
                )
        await tg_async(
            token,
            "editMessageText",
            {"chat_id": chat_id, "message_id": message_id, "text": "\n".join(lines)[:4000], "parse_mode": "HTML", "reply_markup": back_kb},
        )
        return

    prompts = {
        "edit_ad_link": f"🔗 <b>CURRENT ADSTERRA DIRECT LINK:</b>\n<code>{BOT_CONFIG.get('adsterra_direct_link')}</code>\n\n✍️ <b>Send your new Adsterra Direct Link URL (https://...):</b>",
        "edit_caption": f"📝 <b>CURRENT REPLY MESSAGE:</b>\n<blockquote>{BOT_CONFIG['caption_text']}</blockquote>\n\n✍️ <b>Send new Reply Message text (use <code>{{mention}}</code> for user name):</b>",
        "edit_image": f"🖼 <b>CURRENT IMAGE URL:</b>\n<code>{BOT_CONFIG['image_url']}</code>\n\n✍️ <b>Send new Image URL:</b>",
        "edit_video": f"🎥 <b>CURRENT VIDEO URL:</b>\n<code>{BOT_CONFIG['video_url']}</code>\n\n✍️ <b>Send new Video URL:</b>",
        "edit_apk": f"📦 <b>CURRENT ANDROID APP URL:</b>\n<code>{BOT_CONFIG['apk_url']}</code>\n\n✍️ <b>Send new Android App Store / Download URL:</b>",
        "edit_btn1": f"🔘 <b>CURRENT BUTTON 1:</b>\n<code>{BOT_CONFIG['btn1_name']} | {BOT_CONFIG['btn1_url']}</code>\n\n✍️ <b>Send new Name | URL:</b>",
        "edit_btn2": f"🔘 <b>CURRENT BUTTON 2:</b>\n<code>{BOT_CONFIG['btn2_name']}</code>\n\n✍️ <b>Send new Button 2 Name:</b>",
        "edit_btn3": f"🔘 <b>CURRENT BUTTON 3:</b>\n<code>{BOT_CONFIG['btn3_name']} | {BOT_CONFIG['unlock_url']}</code>\n\n✍️ <b>Send new Name | URL:</b>",
        "edit_token": f"🔑 <b>CURRENT MASTER TOKEN:</b>\n<code>{BOT_CONFIG['master_token']}</code>\n\n✍️ <b>Send new Master Bot Token:</b>",
        "edit_upi_qr": f"💳 <b>CURRENT UPI ID & QR SETTINGS:</b>\n• UPI ID: <code>{BOT_CONFIG['upi_id']}</code>\n\n✍️ <b>Send new UPI ID OR send Payment QR Code photo directly!</b>",
        "upload_free": f"🎬 <b>FREE REWARD VIDEOS POOL (Current: {len(FREE_VIDEOS)})</b>\n\n📤 <b>Send or forward videos now!</b> (Send <code>clear</code> to reset)",
        "edit_limits": f"🔢 <b>CURRENT BATCH LIMITS:</b>\nFree Batch: <code>{BOT_CONFIG['free_video_limit']}</code> | Premium Batch: <code>{BOT_CONFIG['premium_batch_limit']}</code>\n\n✍️ <b>Send as <code>Free | Premium</code> (e.g. <code>5 | 20</code>):</b>",
        "edit_channel": f"📢 <b>CURRENT STORAGE CHANNEL ID:</b>\n<code>{BOT_CONFIG['storage_channel_id'] or 'Not Set'}</code>\n\n✍️ <b>Send Private Channel ID:</b>",
        "add_pbot": "➕ <b>RESTORE PERSONAL BOT:</b>\n\n✍️ <b>Send as <code>OwnerUserID | BotToken</code></b>:",
    }

    if action in prompts:
        admin_pending_action[ADMIN_ID] = action
        await tg_async(token, "answerCallbackQuery", {"callback_query_id": cb_id})
        await tg_async(
            token,
            "editMessageText",
            {"chat_id": chat_id, "message_id": message_id, "text": prompts[action], "parse_mode": "HTML", "reply_markup": back_kb},
        )


async def handle_admin_payment_decision(token: str, chat_id: int, message_id: int, cb_id: str, data: str):
    action, pay_id = data.split(":", 1)
    pay = PENDING_PAYMENTS.pop(pay_id, None)
    if not pay:
        await tg_async(token, "answerCallbackQuery", {"callback_query_id": cb_id, "text": "Already processed!", "show_alert": True})
        await tg_async(token, "deleteMessage", {"chat_id": chat_id, "message_id": message_id})
        return

    uid = pay["user_id"]
    ch_id = pay["channel_id"]
    ch = PREMIUM_CHANNELS.get(ch_id)
    ch_name = ch["name"] if ch else ch_id
    p_token = pay["bot_token"]
    p_username = pay["bot_username"]
    is_personal = (p_token != BOT_CONFIG["master_token"])

    await tg_async(token, "answerCallbackQuery", {"callback_query_id": cb_id, "text": "✅ Approved!" if action == "pay_ok" else "❌ Declined!"})
    await tg_async(token, "deleteMessage", {"chat_id": chat_id, "message_id": message_id})

    target_bot_id = await get_cached_bot_id(p_token)

    if action == "pay_ok":
        now_ts = time.time()
        expires_at = now_ts + (pay["days"] * 86400)
        USER_SUBSCRIPTIONS.setdefault(str(uid), {})[ch_id] = {
            "activated_at": now_ts,
            "expires_at": expires_at,
            "plan_label": pay["plan_label"],
            "price": pay["price"],
            "idx": 0,
        }
        save_db(sync_cloud=True)

        await clear_previous_private_msgs(p_token, target_bot_id, uid)
        if is_personal and target_bot_id:
            await ensure_persistent_personal_bottom_menu(p_token, target_bot_id, uid, force_refresh=True)

        r_ok = await tg_async(
            p_token,
            "sendMessage",
            {
                "chat_id": uid,
                "text": (
                    f"🎉 <b>VIP Subscription Approved & Activated!</b>\n\n"
                    f"📺 <b>Channel:</b> {ch_name}\n"
                    f"⏳ <b>Plan:</b> {pay['plan_label']} ({pay['price']})\n"
                    f"🗓 <b>Activated:</b> {format_ist_datetime(now_ts)}\n"
                    f"⏰ <b>Expires On:</b> {format_ist_datetime(expires_at)}\n\n"
                    f"🎬 <b>Delivering your {ch_name} content now...</b>"
                ),
                "parse_mode": "HTML",
            },
        )
        if r_ok.get("ok") and target_bot_id:
            await track_private_msg(target_bot_id, uid, r_ok["result"]["message_id"])

        await deliver_premium_channel_videos(p_token, uid, p_username, ch_id)
    else:
        await clear_previous_private_msgs(p_token, target_bot_id, uid)
        fail_res = await tg_async(
            p_token,
            "sendMessage",
            {
                "chat_id": uid,
                "text": (
                    "❌ <b>Subscription Verification Failed</b>\n\n"
                    f"⚠️ Your payment proof for <b>{ch_name}</b> ({pay['plan_label']}) could not be verified.\n"
                    "👇 <b>Tap 'Retry Payment' or try Watch & Unlock / Share & Unlock:</b>"
                ),
                "parse_mode": "HTML",
                "reply_markup": {
                    "inline_keyboard": [
                        [{"text": "🔄 Retry Payment", "callback_data": f"prem_ch:{ch_id}"}],
                        build_two_unlock_row(uid, p_username, is_personal=is_personal, is_private=True),
                        [{"text": "🔙 Back", "callback_data": "back_to_main_reward"}],
                    ]
                },
            },
        )
        if fail_res.get("ok") and target_bot_id:
            await track_private_msg(target_bot_id, uid, fail_res["result"]["message_id"])


async def copy_upload_to_storage_channel(token: str, from_chat_id: int, message_id: int):
    ch_id = BOT_CONFIG.get("storage_channel_id")
    if not ch_id:
        return
    try:
        await tg_async(token, "copyMessage", {"chat_id": int(ch_id), "from_chat_id": from_chat_id, "message_id": message_id})
    except Exception:
        pass


async def process_admin_message(token: str, msg: dict) -> bool:
    sender = msg.get("from", {})
    if sender.get("id") != ADMIN_ID:
        return False

    chat_id = msg["chat"]["id"]
    msg_id = msg.get("message_id", 0)
    is_private = msg["chat"].get("type") == "private"
    text_in = (msg.get("text") or "").strip()
    pending = admin_pending_action.get(ADMIN_ID)
    back_kb = {"inline_keyboard": [[{"text": "🔙 Back to Admin Panel", "callback_data": "adm:back"}]]}

    if text_in.startswith("/admin") and is_private:
        admin_pending_action.pop(ADMIN_ID, None)
        ADMIN_ACTIVE_REPLY_TARGET.pop(ADMIN_ID, None)
        await tg_async(token, "deleteMessage", {"chat_id": chat_id, "message_id": msg_id})
        await prune_deleted_user_bots()
        t, kb = get_admin_panel()
        await send_clean_admin_card(token, chat_id, t, kb)
        return True

    reply_to = msg.get("reply_to_message")
    if is_private and reply_to:
        bridge_target = ADMIN_CHAT_BRIDGE.get(reply_to.get("message_id"))
        if bridge_target:
            await deliver_admin_reply_to_user(bridge_target, msg)
            return True

    active_reply_target = ADMIN_ACTIVE_REPLY_TARGET.get(ADMIN_ID)
    if is_private and active_reply_target and not pending:
        ADMIN_ACTIVE_REPLY_TARGET.pop(ADMIN_ID, None)
        await deliver_admin_reply_to_user(active_reply_target, msg)
        return True

    if msg.get("photo") and pending == "edit_upi_qr" and is_private:
        BOT_CONFIG["qr_file_id"] = msg["photo"][-1]["file_id"]
        await copy_upload_to_storage_channel(token, chat_id, msg_id)
        save_db(sync_cloud=True)
        admin_pending_action.pop(ADMIN_ID, None)
        t, kb = get_admin_panel()
        await send_clean_admin_card(token, chat_id, "✅ <b>Payment QR Code Image Updated!</b>\n\n" + t, kb)
        return True

    doc = msg.get("document")
    if doc and is_private:
        fname = (doc.get("file_name") or "").lower()
        if fname.endswith(".apk") or pending == "edit_apk":
            BOT_CONFIG["apk_file_id"] = doc["file_id"]
            await copy_upload_to_storage_channel(token, chat_id, msg_id)
            save_db(sync_cloud=True)
            admin_pending_action.pop(ADMIN_ID, None)
            t, kb = get_admin_panel()
            await send_clean_admin_card(token, chat_id, f"✅ <b>APK Updated!</b>\n\n" + t, kb)
            return True

    vid = msg.get("video")
    if vid and pending and (pending == "upload_free" or pending.startswith("up_pch:")):
        await copy_upload_to_storage_channel(token, chat_id, msg_id)
        entry = {"type": "video", "file_id": vid["file_id"], "caption": msg.get("caption") or "", "bot_file_ids": {}}
        if pending == "upload_free":
            FREE_VIDEOS.append(entry)
            save_db(sync_cloud=True)
            await send_clean_admin_card(
                token,
                chat_id,
                f"✅ <b>Added to Free Reward Videos & Storage Channel!</b> (Total: <code>{len(FREE_VIDEOS)}</code>)\nSend more videos or tap Back.",
                back_kb,
            )
            return True
        else:
            cid = pending.split(":", 1)[1]
            ch = PREMIUM_CHANNELS.get(cid)
            if ch:
                ch.setdefault("videos", []).append(entry)
                save_db(sync_cloud=True)
                await send_clean_admin_card(
                    token,
                    chat_id,
                    f"✅ <b>Video Added to {ch['name']} & Storage Channel!</b> (Total: <code>{len(ch['videos'])}</code>)\nSend more videos/stories or tap Back.",
                    {"inline_keyboard": [[{"text": "🔙 Back to Premium Menu", "callback_data": "adm:prem_menu"}]]},
                )
            return True

    if not pending or not text_in:
        return False

    if pending == "upload_free" and text_in.lower() == "clear":
        FREE_VIDEOS.clear()
        save_db(sync_cloud=True)
        await send_clean_admin_card(token, chat_id, "🗑 <b>Free video pool cleared!</b>", back_kb)
        return True

    if pending.startswith("up_pch:"):
        cid = pending.split(":", 1)[1]
        ch = PREMIUM_CHANNELS.get(cid)
        if not ch:
            return True
        if text_in.lower() == "clear":
            ch["videos"] = []
            save_db(sync_cloud=True)
            await send_clean_admin_card(token, chat_id, "🗑 <b>Channel content cleared!</b>", {"inline_keyboard": [[{"text": "🔙 Back to Premium Menu", "callback_data": "adm:prem_menu"}]]})
            return True

        await copy_upload_to_storage_channel(token, chat_id, msg_id)
        ch.setdefault("videos", []).append({"type": "story", "text": text_in})
        save_db(sync_cloud=True)
        await send_clean_admin_card(
            token,
            chat_id,
            f"📖 <b>Story Script Added to {ch['name']} & Storage Channel!</b> (Total: <code>{len(ch['videos'])}</code>)\nSend more or tap Back.",
            {"inline_keyboard": [[{"text": "🔙 Back to Premium Menu", "callback_data": "adm:prem_menu"}]]},
        )
        return True

    if pending == "new_pch":
        cname, cdesc = [x.strip() for x in text_in.split("|", 1)] if "|" in text_in else (text_in, "VIP Exclusive Channel")
        slug = re.sub(r"[^a-z0-9]+", "_", cname.lower()).strip("_") or f"ch_{random.randint(100,999)}"
        if slug in PREMIUM_CHANNELS:
            slug = f"{slug}_{random.randint(10,99)}"
        PREMIUM_CHANNELS[slug] = {
            "name": cname,
            "desc": cdesc,
            "plans": [
                {"label": "1 Month", "days": 30, "price": "₹199"},
                {"label": "3 Months", "days": 90, "price": "₹499"},
                {"label": "6 Months", "days": 180, "price": "₹899"},
                {"label": "1 Year", "days": 365, "price": "₹1499"},
            ],
            "videos": [],
        }
        save_db(sync_cloud=True)
        admin_pending_action.pop(ADMIN_ID, None)
        t, kb = get_admin_premium_menu()
        await send_clean_admin_card(token, chat_id, f"✅ <b>Created Channel: {cname}!</b>\n\n" + t, kb)
        return True

    if pending.startswith("pl_pch:"):
        cid = pending.split(":", 1)[1]
        ch = PREMIUM_CHANNELS.get(cid)
        if not ch:
            return True
        if text_in == "DELETE_CHANNEL":
            PREMIUM_CHANNELS.pop(cid, None)
            save_db(sync_cloud=True)
            admin_pending_action.pop(ADMIN_ID, None)
            t, kb = get_admin_premium_menu()
            await send_clean_admin_card(token, chat_id, "🗑 <b>Channel Deleted!</b>\n\n" + t, kb)
            return True

        new_plans = []
        for line in text_in.splitlines():
            if "|" in line:
                parts = [x.strip() for x in line.split("|")]
                if len(parts) >= 3:
                    try:
                        new_plans.append({"label": parts[0], "days": int(parts[1]), "price": parts[2]})
                    except ValueError:
                        pass
        if new_plans:
            ch["plans"] = new_plans
            save_db(sync_cloud=True)
            admin_pending_action.pop(ADMIN_ID, None)
            t, kb = get_admin_premium_menu()
            await send_clean_admin_card(token, chat_id, f"✅ <b>Updated Plans for {ch['name']}!</b>\n\n" + t, kb)
        else:
            await send_clean_admin_card(token, chat_id, "⚠️ Invalid format. Use: `1 Month | 30 | ₹199`", back_kb)
        return True

    if pending == "edit_ad_link":
        BOT_CONFIG["adsterra_direct_link"] = text_in
    elif pending == "edit_upi_qr":
        BOT_CONFIG["upi_id"] = text_in
    elif pending == "edit_caption":
        BOT_CONFIG["caption_text"] = text_in
    elif pending == "edit_image":
        BOT_CONFIG["image_url"] = text_in
    elif pending == "edit_video":
        BOT_CONFIG["video_url"] = text_in
    elif pending == "edit_apk":
        BOT_CONFIG["apk_url"] = text_in
        BOT_CONFIG["apk_file_id"] = None
    elif pending == "edit_btn1" and "|" in text_in:
        BOT_CONFIG["btn1_name"], BOT_CONFIG["btn1_url"] = [x.strip() for x in text_in.split("|", 1)]
    elif pending == "edit_btn2":
        BOT_CONFIG["btn2_name"] = text_in
    elif pending == "edit_btn3" and "|" in text_in:
        BOT_CONFIG["btn3_name"], BOT_CONFIG["unlock_url"] = [x.strip() for x in text_in.split("|", 1)]
    elif pending == "edit_limits" and "|" in text_in:
        f_lim, p_lim = [int(x.strip()) for x in text_in.split("|", 1)]
        BOT_CONFIG["free_video_limit"] = max(1, f_lim)
        BOT_CONFIG["premium_batch_limit"] = max(1, p_lim)
    elif pending == "edit_channel":
        BOT_CONFIG["storage_channel_id"] = text_in
    elif pending == "add_pbot":
        if "|" in text_in:
            owner_part, p_tok = [x.strip() for x in text_in.split("|", 1)]
            target_owner_id = int(owner_part) if owner_part.isdigit() else ADMIN_ID
        else:
            p_tok = text_in.strip()
            target_owner_id = None

        if p_tok == BOT_CONFIG["master_token"]:
            await send_clean_admin_card(token, chat_id, "⚠️ That is the Master Bot token! Please enter a Personal Bot token.", back_kb)
            return True

        me_res = await tg_async(p_tok, "getMe")
        if me_res.get("ok"):
            b_user = me_res["result"]["username"]
            b_name = me_res["result"]["first_name"]
            b_id = me_res["result"]["id"]
            if target_owner_id is None:
                found_owner = find_owner_id_by_bot_token_or_id(token=p_tok, bot_id=b_id)
                target_owner_id = found_owner if found_owner else ADMIN_ID
            rec = {"bot_id": b_id, "token": p_tok, "username": b_user, "name": b_name}
            USER_BOTS[str(target_owner_id)] = [rec]
            st = get_user_state(target_owner_id)
            st["has_reward"] = True
            if st.get("total_free_unlocked", 0) <= 0:
                st["total_free_unlocked"] = BOT_CONFIG["free_video_limit"]
            st["active_personal_bot_id"] = b_id
            st["active_personal_username"] = b_user
            st["active_personal_token"] = p_tok
            save_db(sync_cloud=True)
            asyncio.create_task(bot_polling_worker(p_tok, target_owner_id, b_user, is_personal=True, drop_old=False))
            admin_pending_action.pop(ADMIN_ID, None)
            t, kb = get_admin_panel()
            await send_clean_admin_card(token, chat_id, f"✅ <b>Restored @{b_user}!</b>\n\n" + t, kb)
            return True
        else:
            await send_clean_admin_card(token, chat_id, "❌ Invalid or Deleted Bot Token!", back_kb)
            return True
    elif pending == "edit_token":
        BOT_CONFIG["master_token"] = text_in
        save_db(sync_cloud=True)
        admin_pending_action.pop(ADMIN_ID, None)
        await send_clean_admin_card(token, chat_id, "🔑 <b>Token Updated! Restarting...</b>")
        os.environ["BOT_TOKEN"] = text_in
        os._exit(0)

    save_db(sync_cloud=True)
    admin_pending_action.pop(ADMIN_ID, None)
    t, kb = get_admin_panel()
    await send_clean_admin_card(token, chat_id, "✅ <b>Updated Live!</b>\n\n" + t, kb)
    return True


# =========================================================
# CORE REPLY ENGINE (SINGLE-BOT GROUP LOCK + AUTO-DELETE OLD)
# =========================================================
async def send_main_media_reply(
    token: str,
    bot_id: int,
    bot_username: str,
    msg: dict,
    is_personal: bool = False,
    owner_id: int = 0,
):
    chat = msg.get("chat", {})
    chat_id = chat.get("id")
    if not chat_id:
        return

    sender = msg.get("from", {})
    if sender.get("id") == bot_id:
        return

    if not BOT_CONFIG["bot_active"]:
        return

    cleanup_memory()
    is_private = chat.get("type") == "private"
    user_id = sender.get("id", 0)

    if not is_private:
        if not is_bot_designated_group_responder(chat_id, bot_id, is_personal):
            return

    cd_key = f"group:{chat_id}" if not is_private else f"{bot_id}:{chat_id}"
    now = time.time()
    if now - user_cooldown.get(cd_key, 0) < COOLDOWN_SECONDS:
        return
    user_cooldown[cd_key] = now

    if sender:
        name = sender.get("first_name") or "Friend"
        mention = f'<a href="tg://user?id={user_id}">{name}</a>'
    elif msg.get("sender_chat"):
        mention = f"<b>{msg['sender_chat'].get('title') or 'Member'}</b>"
    else:
        mention = "<b>Friend</b>"

    try:
        caption = BOT_CONFIG["caption_text"].format(mention=mention)
    except Exception:
        caption = BOT_CONFIG["caption_text"]

    if not is_private:
        prev_grp = GROUP_LAST_MSG.pop(chat_id, None)
        if prev_grp:
            asyncio.create_task(
                tg_async(prev_grp["bot_token"], "deleteMessage", {"chat_id": chat_id, "message_id": prev_grp["message_id"]})
            )
    else:
        await clear_previous_private_msgs(token, bot_id, chat_id)

    current_media = media_toggle.get(cd_key, "image")
    kb = build_main_keyboard(bot_username, is_private=is_private, user_id=user_id, is_personal=is_personal, owner_id=owner_id)
    sent_res = None

    if current_media == "image":
        sent_res = await tg_async(token, "sendPhoto", {"chat_id": chat_id, "photo": BOT_CONFIG["image_url"], "caption": caption, "parse_mode": "HTML", "reply_markup": kb})
        if sent_res.get("ok"):
            media_toggle[cd_key] = "video"
        elif "not enough rights" not in sent_res.get("description", ""):
            sent_res = await tg_async(token, "sendVideo", {"chat_id": chat_id, "video": BOT_CONFIG["video_url"], "caption": caption, "parse_mode": "HTML", "reply_markup": kb})
            if sent_res.get("ok"):
                media_toggle[cd_key] = "image"
    else:
        sent_res = await tg_async(token, "sendVideo", {"chat_id": chat_id, "video": BOT_CONFIG["video_url"], "caption": caption, "parse_mode": "HTML", "reply_markup": kb})
        if sent_res.get("ok"):
            media_toggle[cd_key] = "image"
        elif "not enough rights" not in sent_res.get("description", ""):
            sent_res = await tg_async(token, "sendPhoto", {"chat_id": chat_id, "photo": BOT_CONFIG["image_url"], "caption": caption, "parse_mode": "HTML", "reply_markup": kb})
            if sent_res.get("ok"):
                media_toggle[cd_key] = "video"

    if not sent_res or not sent_res.get("ok"):
        sent_res = await tg_async(token, "sendMessage", {"chat_id": chat_id, "text": caption, "parse_mode": "HTML", "reply_markup": kb})

    if sent_res and sent_res.get("ok"):
        new_msg_id = sent_res["result"]["message_id"]
        if not is_private:
            GROUP_LAST_MSG[chat_id] = {"bot_token": token, "message_id": new_msg_id}
        else:
            await track_private_msg(bot_id, chat_id, new_msg_id)


# =========================================================
# RAW MANAGED BOT CREATION HANDLER (BOT API 9.6)
# =========================================================
async def process_managed_bot_creation(update_obj: dict):
    managed_info = update_obj.get("managed_bot")
    msg_obj = update_obj.get("message") or {}
    msg_managed = msg_obj.get("managed_bot_created")
    service_msg_id = msg_obj.get("message_id", 0)

    if not managed_info and not msg_managed:
        return

    bot_data = (managed_info or msg_managed).get("bot", {})
    creator_data = (managed_info or {}).get("user") or msg_obj.get("from", {})

    user_id = creator_data.get("id")
    first_name = creator_data.get("first_name", "Friend")
    new_bot_id = bot_data.get("id")
    new_bot_username = bot_data.get("username", "")
    new_bot_name = bot_data.get("first_name", "Personal Bot")

    if user_id and service_msg_id:
        await tg_async(BOT_CONFIG["master_token"], "deleteMessage", {"chat_id": user_id, "message_id": service_msg_id})

    if not user_id or not new_bot_id or new_bot_id in PROCESSED_BOT_IDS:
        return

    PROCESSED_BOT_IDS.add(new_bot_id)
    new_token, verified_info = await fetch_managed_bot_token_by_bot_id(BOT_CONFIG["master_token"], new_bot_id)
    if not new_token:
        return

    actual_username = verified_info.get("username") or new_bot_username
    st = get_user_state(user_id)

    bot_rec = {"bot_id": new_bot_id, "token": new_token, "username": actual_username, "name": new_bot_name, "owner_name": first_name}
    USER_BOTS[str(user_id)] = [bot_rec]
    st["has_reward"] = True
    if st.get("total_free_unlocked", 0) <= 0:
        st["total_free_unlocked"] = BOT_CONFIG["free_video_limit"]
    st["active_personal_bot_id"] = new_bot_id
    st["active_personal_username"] = actual_username
    st["active_personal_token"] = new_token
    save_db(sync_cloud=True)

    asyncio.create_task(bot_polling_worker(new_token, owner_id=user_id, bot_username=actual_username, is_personal=True, drop_old=False))
    await send_master_reward_card(user_id, first_name, actual_username)


# =========================================================
# UNIVERSAL POLLING WORKER FOR MASTER & EACH PERSONAL BOT
# =========================================================
async def bot_polling_worker(
    token: str,
    owner_id: int,
    bot_username: str = "",
    is_personal: bool = False,
    drop_old: bool = False,
):
    if token in RUNNING_TOKENS:
        return
    RUNNING_TOKENS.add(token)

    me_res = await tg_async(token, "getMe")
    if is_token_revoked_or_deleted(me_res):
        if is_personal:
            await handle_personal_bot_deleted(owner_id, token, bot_username, notify_user=True)
        RUNNING_TOKENS.discard(token)
        return

    if not me_res.get("ok"):
        RUNNING_TOKENS.discard(token)
        return

    bot_id = me_res["result"]["id"]
    bot_username = me_res["result"]["username"]
    BOT_ID_CACHE[token] = {"id": bot_id, "username": bot_username}

    if not is_personal:
        global MASTER_BOT_ID, MASTER_BOT_USERNAME
        MASTER_BOT_ID = bot_id
        MASTER_BOT_USERNAME = bot_username

    await tg_async(token, "deleteWebhook", {"drop_pending_updates": drop_old})
    logger.info("LIVE POLLING ACTIVE -> @%s (ID=%s, Owner=%s, Personal=%s)", bot_username, bot_id, owner_id, is_personal)

    offset = 0
    while True:
        try:
            updates_res = await tg_async(
                token,
                "getUpdates",
                {"offset": offset, "timeout": 20, "allowed_updates": ALL_ALLOWED_UPDATES},
                timeout=25,
            )

            if not updates_res.get("ok"):
                if is_personal and is_token_revoked_or_deleted(updates_res):
                    await handle_personal_bot_deleted(owner_id, token, bot_username, notify_user=True)
                    break
                await asyncio.sleep(2)
                continue

            for upd in updates_res.get("result", []):
                offset = upd["update_id"] + 1

                if not is_personal and ("managed_bot" in upd or "managed_bot_created" in upd.get("message", {})):
                    await process_managed_bot_creation(upd)
                    continue

                if "callback_query" in upd:
                    cq = upd["callback_query"]
                    cb_id = cq["id"]
                    cb_data = cq.get("data", "")
                    from_user = cq.get("from", {})
                    uid = from_user.get("id")
                    first_name = from_user.get("first_name", "Friend")
                    cq_msg = cq.get("message", {})
                    c_chat_id = cq_msg.get("chat", {}).get("id")
                    c_msg_id = cq_msg.get("message_id")

                    if not is_personal and cb_data.startswith("adm:") and uid == ADMIN_ID:
                        await handle_admin_callback(token, c_chat_id, c_msg_id, cb_id, cb_data)
                        continue

                    if not is_personal and (cb_data.startswith("pay_ok:") or cb_data.startswith("pay_no:")) and uid == ADMIN_ID:
                        await handle_admin_payment_decision(token, c_chat_id, c_msg_id, cb_id, cb_data)
                        continue

                    if not is_personal and cb_data.startswith("adm_chat_reply:") and uid == ADMIN_ID:
                        _, target_uid_str, via_b_user = cb_data.split(":", 2)
                        target_uid_int = int(target_uid_str)
                        resolved_tok = BOT_CONFIG["master_token"]
                        for b_list in USER_BOTS.values():
                            for b_rec in b_list:
                                if b_rec.get("username", "").lower() == via_b_user.lower():
                                    resolved_tok = b_rec["token"]
                                    break
                        ADMIN_ACTIVE_REPLY_TARGET[ADMIN_ID] = {
                            "target_user_id": target_uid_int,
                            "via_token": resolved_tok,
                            "via_bot_username": via_b_user,
                            "user_name": f"User {target_uid_int}",
                        }
                        await tg_async(token, "answerCallbackQuery", {"callback_query_id": cb_id})
                        await tg_async(token, "sendMessage", {"chat_id": ADMIN_ID, "text": f"✍️ <b>Type your reply for User <code>{target_uid_int}</code> (via @{via_b_user}):</b>", "parse_mode": "HTML"})
                        continue

                    if is_personal and uid != owner_id:
                        await tg_async(token, "answerCallbackQuery", {"callback_query_id": cb_id, "text": "🔒 This is a private personal bot. Tap 'Share & Unlock' to create your own bot!", "show_alert": True})
                        continue

                    await tg_async(token, "answerCallbackQuery", {"callback_query_id": cb_id})

                    if cb_data == "trigger_create_bot" and uid:
                        await send_managed_bot_prompt(token, uid, first_name)
                    elif cb_data == "my_plan_invoice" and c_chat_id and uid:
                        await send_my_plan_invoice(token, bot_id, c_chat_id, uid, first_name, bot_username)
                    elif cb_data in ("play_free_videos", "next_free_videos") and c_chat_id and uid:
                        USER_PAYMENT_FLOW.pop(str(c_chat_id), None)
                        await clear_previous_private_msgs(token, bot_id, c_chat_id)
                        await deliver_free_reward_videos(token, uid, bot_username, restart_from_zero=False)
                    elif cb_data == "back_to_main_reward" and c_chat_id and uid:
                        USER_PAYMENT_FLOW.pop(str(c_chat_id), None)
                        await clear_user_premium_videos(uid)
                        await clear_previous_private_msgs(token, bot_id, c_chat_id)
                        await send_main_media_reply(
                            token,
                            bot_id,
                            bot_username,
                            {"chat": {"id": c_chat_id, "type": "private"}, "from": from_user},
                            is_personal=is_personal,
                            owner_id=owner_id,
                        )
                    elif cb_data == "open_premium_store" and c_chat_id:
                        await send_premium_channel_store(token, bot_id, c_chat_id)
                    elif cb_data.startswith("prem_ch:") and c_chat_id:
                        cid = cb_data.split(":", 1)[1]
                        await send_channel_plans_card(token, bot_id, c_chat_id, cid)
                    elif cb_data.startswith("prem_plan:") and c_chat_id:
                        _, cid, pidx = cb_data.split(":", 2)
                        await send_payment_qr_card(token, bot_id, c_chat_id, cid, int(pidx))
                    elif cb_data.startswith("submit_proof:") and c_chat_id:
                        _, cid, pidx = cb_data.split(":", 2)
                        USER_PAYMENT_FLOW[str(c_chat_id)] = {
                            "channel_id": cid,
                            "plan_idx": int(pidx),
                            "awaiting_proof": True,
                            "bot_token": token,
                            "qr_msg_id": 0,
                        }
                        await clear_previous_private_msgs(token, bot_id, c_chat_id)
                        r_ask = await tg_async(
                            token,
                            "sendMessage",
                            {
                                "chat_id": c_chat_id,
                                "text": "📤 <b>SEND YOUR PAYMENT PROOF NOW</b>\n\n📸 Send a <b>Screenshot</b> OR type your <b>12-digit UTR / Transaction ID</b> below:",
                                "parse_mode": "HTML",
                                "reply_markup": {"inline_keyboard": [[{"text": "🔙 Back", "callback_data": f"prem_plan:{cid}:{pidx}"}]]},
                            },
                        )
                        if r_ask.get("ok"):
                            await track_private_msg(bot_id, c_chat_id, r_ask["result"]["message_id"])
                    elif cb_data.startswith("prem_next:") and uid:
                        cid = cb_data.split(":", 1)[1]
                        await deliver_premium_channel_videos(token, uid, bot_username, cid, restart_from_zero=False)
                    elif cb_data.startswith("prem_restart:") and uid:
                        cid = cb_data.split(":", 1)[1]
                        await deliver_premium_channel_videos(token, uid, bot_username, cid, restart_from_zero=True)
                    continue

                if "my_chat_member" in upd:
                    mcm = upd["my_chat_member"]
                    chat = mcm.get("chat", {})
                    chat_id = chat.get("id")
                    adder = mcm.get("from", {})
                    old_st = mcm.get("old_chat_member", {}).get("status")
                    new_st = mcm.get("new_chat_member", {}).get("status")

                    if chat.get("type") in ("group", "supergroup") and chat_id:
                        if old_st in ("left", "kicked") and new_st in ("member", "administrator"):
                            register_bot_in_group(chat_id, bot_id, is_personal=is_personal)

                            if is_personal and adder.get("id") == owner_id:
                                adder_name = adder.get("first_name", "Friend")
                                st = get_user_state(owner_id)
                                unlocked_groups = st.setdefault("unlocked_groups", [])
                                batch_add = BOT_CONFIG["free_video_limit"]
                                if chat_id not in unlocked_groups:
                                    unlocked_groups.append(chat_id)
                                st["total_free_unlocked"] = st.get("total_free_unlocked", 0) + batch_add
                                save_db(sync_cloud=True)

                                r_g = await tg_async(
                                    token,
                                    "sendMessage",
                                    {
                                        "chat_id": owner_id,
                                        "text": (
                                            f"🎉 <b>Congratulations {adder_name}!</b>\n\n"
                                            f"✅ +{batch_add} Free Videos Unlocked!\n"
                                            f"🎁 <b>Total Unlocked Free Videos:</b> <b>{st['total_free_unlocked']} Videos</b>\n"
                                            "👇 <b>Tap '▶️ PLAY VIDEOS' below to watch now:</b>"
                                        ),
                                        "parse_mode": "HTML",
                                        "reply_markup": {
                                            "inline_keyboard": [
                                                [{"text": "▶️ PLAY VIDEOS", "callback_data": "play_free_videos"}],
                                                [{"text": "🔙 Back", "callback_data": "back_to_main_reward"}],
                                            ]
                                        },
                                    },
                                )
                                if r_g.get("ok"):
                                    await track_private_msg(bot_id, owner_id, r_g["result"]["message_id"])

                        elif new_st in ("left", "kicked"):
                            unregister_bot_from_group(chat_id, bot_id)
                    continue

                msg = upd.get("message") or upd.get("edited_message") or upd.get("channel_post")
                if not msg:
                    continue

                if "managed_bot_created" in msg:
                    await tg_async(token, "deleteMessage", {"chat_id": msg["chat"]["id"], "message_id": msg["message_id"]})
                    continue

                if any(k in msg for k in ("new_chat_members", "left_chat_member", "group_chat_created")):
                    continue

                if not is_personal and await process_admin_message(token, msg):
                    continue

                chat = msg.get("chat", {})
                chat_id = chat.get("id")
                msg_id = msg.get("message_id", 0)
                is_private = chat.get("type") == "private"
                sender = msg.get("from", {})
                uid = sender.get("id", 0)
                first_name = sender.get("first_name", "Friend")
                text_in = (msg.get("text") or "").strip()

                if is_private and await handle_user_payment_proof_submission(token, bot_id, bot_username, msg):
                    continue

                if is_private and uid and uid != ADMIN_ID and not text_in.startswith("/"):
                    is_menu_btn = text_in in ("🎁 My Reward", "📋 My Plan", "💎 Premium", "🛒 Buy Premium", "🔓 Unlock Access", "➕ Unlock More") or text_in.startswith("💎 ")
                    if not is_menu_btn:
                        await forward_user_chat_to_admin(token, bot_username, is_personal, msg)

                if is_personal and is_private and uid != owner_id:
                    await send_main_media_reply(token, bot_id, bot_username, msg, is_personal=True, owner_id=owner_id)
                    continue

                if is_personal and is_private and uid == owner_id and text_in:
                    if text_in == "🎁 My Reward":
                        USER_PAYMENT_FLOW.pop(str(chat_id), None)
                        await clear_user_premium_videos(uid)
                        await clear_previous_private_msgs(token, bot_id, chat_id, user_msg_id=msg_id)
                        await deliver_free_reward_videos(token, uid, bot_username, restart_from_zero=False)
                        continue

                    if text_in == "📋 My Plan":
                        await tg_async(token, "deleteMessage", {"chat_id": chat_id, "message_id": msg_id})
                        await send_my_plan_invoice(token, bot_id, chat_id, uid, first_name, bot_username)
                        continue

                    if text_in in ("💎 Premium", "🛒 Buy Premium") and BOT_CONFIG.get("premium_enabled", True):
                        await tg_async(token, "deleteMessage", {"chat_id": chat_id, "message_id": msg_id})
                        await send_premium_channel_store(token, bot_id, chat_id)
                        continue

                    if text_in.startswith("💎 ") and BOT_CONFIG.get("premium_enabled", True):
                        selected_name = text_in[2:].strip().lower()
                        active_subs = get_active_user_subscriptions(uid)
                        matched_cid = None
                        for cid in active_subs:
                            if PREMIUM_CHANNELS.get(cid, {}).get("name", "").lower() == selected_name:
                                matched_cid = cid
                                break
                        if matched_cid:
                            USER_PAYMENT_FLOW.pop(str(chat_id), None)
                            await clear_previous_private_msgs(token, bot_id, chat_id, user_msg_id=msg_id)
                            await deliver_premium_channel_videos(token, uid, bot_username, matched_cid, restart_from_zero=False)
                            continue

                if text_in.startswith("/start"):
                    parts = text_in.split(maxsplit=1)
                    arg = parts[1].strip() if len(parts) > 1 else ""

                    if is_private and arg == "install":
                        doc_source = BOT_CONFIG["apk_file_id"] if (not is_personal and BOT_CONFIG["apk_file_id"]) else get_android_app_url()
                        sent = await tg_async(token, "sendDocument", {"chat_id": chat_id, "document": doc_source, "caption": "✅ <b>Ningthibi Leikol App (v3.2 Pro)</b>", "parse_mode": "HTML"})
                        if sent.get("ok") and not is_personal and not BOT_CONFIG["apk_file_id"]:
                            BOT_CONFIG["apk_file_id"] = sent["result"]["document"]["file_id"]
                            save_db(sync_cloud=True)
                        continue

                    if not is_personal and is_private:
                        existing = await ensure_user_existing_personal_bot(uid, notify_if_deleted=True)
                        if existing:
                            await send_master_reward_card(chat_id, first_name, existing["username"], user_msg_id_to_delete=msg_id)
                            continue

                        await send_main_media_reply(token, bot_id, bot_username, msg, is_personal=False, owner_id=0)
                        if arg == "unlock":
                            await send_managed_bot_prompt(token, chat_id, first_name, skip_existing_check=True)
                        continue

                    if is_personal and is_private and uid == owner_id:
                        USER_PAYMENT_FLOW.pop(str(chat_id), None)
                        await clear_previous_private_msgs(token, bot_id, chat_id, user_msg_id=msg_id)
                        await ensure_persistent_personal_bottom_menu(token, bot_id, uid, force_refresh=True)
                        st = get_user_state(uid)
                        if st.get("total_free_unlocked", 0) <= 0:
                            st["total_free_unlocked"] = BOT_CONFIG["free_video_limit"]
                            save_db(sync_cloud=True)
                        await send_main_media_reply(token, bot_id, bot_username, msg, is_personal=True, owner_id=owner_id)
                        continue

                if not is_personal and is_private:
                    existing = await ensure_user_existing_personal_bot(uid, notify_if_deleted=True)
                    if existing:
                        await send_master_reward_card(chat_id, first_name, existing["username"], user_msg_id_to_delete=msg_id)
                        continue

                await send_main_media_reply(token, bot_id, bot_username, msg, is_personal=is_personal, owner_id=owner_id)

        except Exception as loop_err:
            logger.error("Polling error on @%s: %s", bot_username, loop_err)
            await asyncio.sleep(2)


# =========================================================
# MAIN ENTRYPOINT
# =========================================================
async def async_main():
    global MAIN_EVENT_LOOP
    MAIN_EVENT_LOOP = asyncio.get_running_loop()

    load_db()
    await restore_state_from_storage_channel()
    asyncio.create_task(subscription_expiry_watchdog())

    for uid_str, bots in list(USER_BOTS.items()):
        for b in bots:
            if b.get("token") and b["token"] != BOT_CONFIG["master_token"]:
                asyncio.create_task(
                    bot_polling_worker(b["token"], owner_id=int(uid_str), bot_username=b["username"], is_personal=True, drop_old=False)
                )

    await bot_polling_worker(BOT_CONFIG["master_token"], owner_id=ADMIN_ID, is_personal=False, drop_old=True)


if __name__ == "__main__":
    threading.Thread(target=run_web, daemon=True).start()
    print("==========================================================")
    print("RAW MULTI-BOT + FUTURISTIC ADSTERRA MINI APP LIVE")
    print("==========================================================")
    asyncio.run(async_main())
