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
USER_BOTS = {}            # {str(owner_user_id): [{"bot_id": int, "token": str, "username": str, "name": str, "owner_name": str}]}
USER_STATES = {}          # {str(owner_user_id): {"free_quota": int, "free_idx": int, "unlocked_groups": [int], ...}}
USER_SUBSCRIPTIONS = {}   # {str(user_id): {channel_id: {"activated_at": float, "expires_at": float, "plan_label": str, "price": str, "idx": int}}}
USER_PAYMENT_FLOW = {}    # {str(user_id): {"channel_id": str, "plan_idx": int, "awaiting_proof": bool, "bot_token": str, "qr_msg_id": int}}
PENDING_PAYMENTS = {}     # {pay_id: {...}}
ACTIVE_PREMIUM_MSGS = {}  # {str(user_id): [{"bot_token": str, "chat_id": int, "message_id": int}]}

PERSISTENT_MENU_ANCHORS = {}  # {f"{bot_id}:{chat_id}": message_id}
ADMIN_CHAT_BRIDGE = {}
ADMIN_ACTIVE_REPLY_TARGET = {}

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
COOLDOWN_SECONDS = 1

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
    """Persists all User Bots, Free Reward Quotas, Subscriptions & Content to Storage Channel."""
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
        logger.warning("Could not access storage channel %s: %s", ch_id, chat_res)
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
                logger.info(
                    "CLOUD RESTORE SUCCESS: %d user bots, %d user states & %d subscriptions restored!",
                    sum(len(v) for v in USER_BOTS.values()),
                    len(USER_STATES),
                    len(USER_SUBSCRIPTIONS),
                )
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
            "free_unlocked": False,
            "free_quota": 0,
            "free_idx": 0,
            "unlocked_groups": [],
            "active_personal_bot_id": 0,
            "active_personal_username": "",
            "active_personal_token": "",
            "active_premium_channel": "",
        }
    return USER_STATES[uid_str]


def get_active_user_subscriptions(user_id: int) -> dict:
    uid_str = str(user_id)
    subs = USER_SUBSCRIPTIONS.get(uid_str, {})
    now = time.time()
    active = {}
    for cid, info in subs.items():
        if info.get("expires_at", 0) > now and cid in PREMIUM_CHANNELS:
            active[cid] = info
    return active


def generate_suggested_bot_identity(first_name: str):
    clean_base = re.sub(r"[^a-zA-Z0-9]", "", (first_name or "user")).lower()[:10]
    if not clean_base or not clean_base[0].isalpha():
        clean_base = "user" + clean_base
    rand_digits = random.randint(10000000, 99999999)
    username = f"{clean_base}{rand_digits}bot"
    safe_name = first_name if (first_name and first_name.strip() not in (".", "")) else "VIP"
    display_name = f"{safe_name} Special"
    return display_name, username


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
        fields = {
            "chat_id": str(chat_id),
            "caption": caption,
            "parse_mode": "HTML",
        }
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
        await tg_async(token, "deleteMessage", {"chat_id": chat_id, "message_id": user_msg_id})

    key = f"{bot_id}:{chat_id}"
    anchor_id = PERSISTENT_MENU_ANCHORS.get(key)
    old_ids = PRIVATE_BOT_MSGS.pop(key, [])
    for mid in old_ids:
        if anchor_id and mid == anchor_id:
            continue
        await tg_async(token, "deleteMessage", {"chat_id": chat_id, "message_id": mid})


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
            "text": "👑 <b>Personal VIP Control Menu Active</b>\n<i>Use the bottom buttons anytime to open your VIP channels, plans, or support chat:</i>",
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
        await tg_async(
            item["bot_token"],
            "deleteMessage",
            {"chat_id": item["chat_id"], "message_id": item["message_id"]},
        )
    if items:
        save_db(sync_cloud=False)


# =========================================================
# TWO-WAY LIVE SUPPORT CHAT BRIDGE (USER <-> BOT <-> ADMIN)
# =========================================================
async def forward_user_chat_to_admin(
    via_token: str,
    via_bot_username: str,
    is_personal: bool,
    msg: dict,
):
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
        "inline_keyboard": [
            [{"text": f"💬 Reply to {user_name}", "callback_data": f"adm_chat_reply:{uid}:{via_bot_username}"}]
        ]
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
    formatted_text = (
        "💬 <b>Message from Admin Support:</b>\n\n"
        f"{text_reply}"
    )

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
        st["free_unlocked"] = False
        st["free_quota"] = 0
        st["unlocked_groups"] = []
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
                    f"🔒 <b>Rewards Locked!</b>\n\n"
                    f"⚠️ You deleted {bot_label}, so your unlocked rewards have been <b>automatically locked</b>.\n"
                    "👇 <b>Create a new Personal Bot below to unlock your rewards again:</b>"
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
        if latest["token"] not in RUNNING_TOKENS:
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

                        if p_bot_id:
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


async def send_managed_bot_prompt(
    token: str,
    chat_id: int,
    user_first_name: str,
    skip_existing_check: bool = False,
):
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
# FUTURISTIC GLASSMORPHISM INSTALLER WEB SERVER
# =========================================================
web_app = Flask(__name__)

INSTALLER_HTML = """
<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0, maximum-scale=1.0, user-scalable=no">
    <title>Ningthibi Leikol App — Official Installer</title>
    <script src="https://telegram.org/js/telegram-web-app.js"></script>
    <style>
        :root {
            --bg-dark: #090b10;
            --card-bg: rgba(20, 25, 38, 0.88);
            --accent: #6366f1;
            --accent-glow: rgba(99, 102, 241, 0.45);
            --success: #10b981;
            --success-glow: rgba(16, 185, 129, 0.45);
            --text-main: #f8fafc;
            --text-muted: #94a3b8;
        }
        * { box-sizing: border-box; margin: 0; padding: 0; font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif; }
        body {
            background: radial-gradient(circle at top, #171e31 0%, var(--bg-dark) 75%);
            color: var(--text-main);
            min-height: 100vh;
            display: flex;
            align-items: center;
            justify-content: center;
            padding: 18px;
        }
        .container {
            width: 100%;
            max-width: 410px;
            background: var(--card-bg);
            backdrop-filter: blur(20px);
            -webkit-backdrop-filter: blur(20px);
            border: 1px solid rgba(255, 255, 255, 0.09);
            border-radius: 26px;
            padding: 28px 22px;
            box-shadow: 0 25px 50px -12px rgba(0, 0, 0, 0.75);
            text-align: center;
        }
        .badge {
            display: inline-flex;
            align-items: center;
            gap: 6px;
            background: rgba(16, 185, 129, 0.14);
            color: #34d399;
            border: 1px solid rgba(16, 185, 129, 0.3);
            padding: 5px 12px;
            border-radius: 999px;
            font-size: 11px;
            font-weight: 700;
            letter-spacing: 0.5px;
            text-transform: uppercase;
            margin-bottom: 18px;
        }
        .app-icon {
            width: 82px;
            height: 82px;
            margin: 0 auto 16px;
            border-radius: 22px;
            background: linear-gradient(135deg, #6366f1, #ec4899);
            display: flex;
            align-items: center;
            justify-content: center;
            font-size: 38px;
            box-shadow: 0 12px 28px var(--accent-glow);
        }
        h1 { font-size: 22px; font-weight: 800; letter-spacing: -0.3px; margin-bottom: 4px; }
        .subtitle { font-size: 13px; color: var(--text-muted); margin-bottom: 20px; }
        .meta-grid {
            display: grid;
            grid-template-columns: repeat(3, 1fr);
            gap: 8px;
            background: rgba(15, 23, 42, 0.6);
            border: 1px solid rgba(255, 255, 255, 0.06);
            border-radius: 16px;
            padding: 12px 8px;
            margin-bottom: 22px;
        }
        .meta-item span { display: block; font-size: 11px; color: var(--text-muted); }
        .meta-item strong { font-size: 13px; color: #e2e8f0; margin-top: 2px; display: block; }
        .progress-wrapper { margin-bottom: 20px; text-align: left; }
        .progress-header { display: flex; justify-content: space-between; font-size: 12px; font-weight: 600; margin-bottom: 8px; color: #cbd5e1; }
        .progress-track {
            width: 100%;
            height: 10px;
            background: rgba(255, 255, 255, 0.08);
            border-radius: 999px;
            overflow: hidden;
        }
        .progress-bar {
            width: 0%;
            height: 100%;
            background: linear-gradient(90deg, #6366f1, #38bdf8, #10b981);
            border-radius: 999px;
            transition: width 0.25s ease;
        }
        .btn {
            display: flex;
            align-items: center;
            justify-content: center;
            gap: 8px;
            width: 100%;
            padding: 15px 18px;
            border-radius: 16px;
            border: none;
            font-size: 15px;
            font-weight: 700;
            cursor: pointer;
            text-decoration: none;
            transition: transform 0.15s ease, box-shadow 0.2s ease;
        }
        .btn:active { transform: scale(0.97); }
        .btn-primary {
            background: linear-gradient(135deg, #6366f1, #4f46e5);
            color: #fff;
            box-shadow: 0 10px 25px var(--accent-glow);
        }
        .btn-install {
            display: none;
            background: linear-gradient(135deg, #10b981, #059669);
            color: #fff;
            box-shadow: 0 10px 25px var(--success-glow);
            animation: pulse 1.8s infinite;
        }
        @keyframes pulse {
            0% { box-shadow: 0 0 0 0 rgba(16, 185, 129, 0.55); }
            70% { box-shadow: 0 0 0 12px rgba(16, 185, 129, 0); }
            100% { box-shadow: 0 0 0 0 rgba(16, 185, 129, 0); }
        }
        .steps-box {
            display: none;
            margin-top: 18px;
            background: rgba(16, 185, 129, 0.08);
            border: 1px solid rgba(16, 185, 129, 0.25);
            border-radius: 16px;
            padding: 14px;
            text-align: left;
            font-size: 12.5px;
            line-height: 1.55;
            color: #d1fae5;
        }
        .steps-box strong { color: #6ee7b7; display: block; margin-bottom: 4px; font-size: 13px; }
    </style>
</head>
<body>
    <div class="container">
        <div class="badge">✔ VERIFIED OFFICIAL RELEASE</div>
        <div class="app-icon">👑</div>
        <h1>Ningthibi Leikol</h1>
        <p class="subtitle">Manipur New Local Special • Fast & Ad-Free App</p>

        <div class="meta-grid">
            <div class="meta-item"><span>Version</span><strong>v3.2 Pro</strong></div>
            <div class="meta-item"><span>Platform</span><strong>Android APK</strong></div>
            <div class="meta-item"><span>License</span><strong>100% Free</strong></div>
        </div>

        <div class="progress-wrapper">
            <div class="progress-header">
                <span id="statusText">Preparing secure package...</span>
                <span id="percentText">0%</span>
            </div>
            <div class="progress-track">
                <div class="progress-bar" id="progressBar"></div>
            </div>
        </div>

        <button type="button" id="downloadingBtn" class="btn btn-primary">
            ⏳ Downloading Package...
        </button>

        <button type="button" id="installNowBtn" class="btn btn-install" onclick="finishAndInstall()">
            📲 Install App Now (v3.2)
        </button>

        <div class="steps-box" id="installSteps">
            <strong>✅ Ready! How to Install on Device:</strong>
            1. Tap <b>Install App Now (v3.2)</b> above.<br>
            2. The APK file is pushed directly to your <b>Telegram Chat</b> (No extra browser needed).<br>
            3. Tap the APK file in chat & press <b>Install</b>!
        </div>
    </div>

    <script>
        const tg = window.Telegram && window.Telegram.WebApp ? window.Telegram.WebApp : null;
        let userId = "{{ uid }}";
        const targetBot = "{{ bot_username }}";

        if (tg) {
            tg.ready();
            tg.expand();
            if (tg.initDataUnsafe && tg.initDataUnsafe.user && tg.initDataUnsafe.user.id) {
                userId = tg.initDataUnsafe.user.id;
            }
        }

        const apkUrl = "{{ apk_url }}";
        const progressBar = document.getElementById("progressBar");
        const percentText = document.getElementById("percentText");
        const statusText = document.getElementById("statusText");
        const downloadingBtn = document.getElementById("downloadingBtn");
        const installNowBtn = document.getElementById("installNowBtn");
        const installSteps = document.getElementById("installSteps");

        let apkSent = false;

        function pushApkToTelegram() {
            if (!userId || apkSent) return;
            apkSent = true;
            fetch("/api/send-apk", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ user_id: userId, bot_username: targetBot })
            }).catch(() => {});
        }

        function finishAndInstall() {
            pushApkToTelegram();
            if (tg && targetBot) {
                tg.openTelegramLink("https://t.me/" + targetBot);
                setTimeout(() => tg.close(), 300);
            } else if (targetBot) {
                window.location.href = "https://t.me/" + targetBot + "?start=install";
            } else {
                window.location.href = apkUrl;
            }
        }

        let progress = 0;
        const timer = setInterval(() => {
            progress += Math.floor(Math.random() * 15) + 10;
            if (progress >= 60 && !apkSent) {
                pushApkToTelegram();
            }
            if (progress >= 100) {
                progress = 100;
                clearInterval(timer);

                progressBar.style.width = "100%";
                percentText.innerText = "100%";
                statusText.innerText = "Ready to Install!";

                downloadingBtn.style.display = "none";
                installNowBtn.style.display = "flex";
                installSteps.style.display = "block";
            } else {
                progressBar.style.width = progress + "%";
                percentText.innerText = progress + "%";
                if (progress > 40) statusText.innerText = "Transferring NingthibiLeikol.apk...";
            }
        }, 200);
    </script>
</body>
</html>
"""


@web_app.route("/")
def home():
    return f"Ningthibi Leikol Multi-Bot Engine Active! Running Bots: {len(RUNNING_TOKENS)}"


@web_app.route("/install")
def install_page():
    uid = request.args.get("uid", "")
    b_user = request.args.get("bot", MASTER_BOT_USERNAME)
    return render_template_string(
        INSTALLER_HTML,
        apk_url=BOT_CONFIG["apk_url"],
        bot_username=b_user,
        uid=uid,
    )


@web_app.route("/api/send-apk", methods=["POST"])
def api_send_apk():
    data = request.get_json(silent=True) or {}
    user_id = data.get("user_id")
    bot_username = data.get("bot_username", MASTER_BOT_USERNAME)
    if not user_id:
        return jsonify({"ok": False, "error": "Missing user_id"}), 400

    token_to_use = BOT_CONFIG["master_token"]
    for uid_bots in USER_BOTS.values():
        for b in uid_bots:
            if b["username"].lower() == str(bot_username).lower():
                token_to_use = b["token"]
                break

    doc_source = (
        BOT_CONFIG["apk_file_id"]
        if (token_to_use == BOT_CONFIG["master_token"] and BOT_CONFIG["apk_file_id"])
        else BOT_CONFIG["apk_url"]
    )
    caption = (
        "✅ <b>Ningthibi Leikol App (v3.2 Pro)</b>\n\n"
        "📲 <b>Tap the APK file above & press Install!</b>\n"
        "<i>(Direct device installation — no extra browser required)</i>"
    )

    res = tg_call(
        token_to_use,
        "sendDocument",
        {
            "chat_id": int(user_id),
            "document": doc_source,
            "caption": caption,
            "parse_mode": "HTML",
        },
    )
    if res.get("ok") and token_to_use == BOT_CONFIG["master_token"] and not BOT_CONFIG["apk_file_id"]:
        doc_id = res.get("result", {}).get("document", {}).get("file_id")
        if doc_id:
            BOT_CONFIG["apk_file_id"] = doc_id
            save_db(sync_cloud=True)

    return jsonify({"ok": res.get("ok", False)})


def run_web():
    port = int(os.environ.get("PORT", 8080))
    web_app.run(host="0.0.0.0", port=port)


# =========================================================
# BUTTON, KEYBOARD & PREMIUM STORE BUILDERS
# =========================================================
def get_android_app_url() -> str:
    """Direct Appteka store link for Android App / Download App buttons."""
    return BOT_CONFIG.get("apk_url") or "https://appteka.store/app/0bar348335"


def build_main_keyboard(
    bot_username: str,
    is_private: bool = True,
    user_id: int = 0,
    is_personal: bool = False,
    owner_id: int = 0,
) -> dict:
    if is_personal and is_private and user_id == owner_id:
        add_group_url = f"https://t.me/{bot_username}?startgroup=unlock"
        return {
            "inline_keyboard": [
                [
                    {"text": "📋 My Plan", "callback_data": "my_plan_invoice"},
                    {"text": "▶️ PLAY VIDEOS", "callback_data": "play_free_videos"},
                ],
                [
                    {"text": "➕ Unlock More", "url": add_group_url},
                ],
            ]
        }

    android_url = get_android_app_url()
    if is_private:
        btn1 = {"text": BOT_CONFIG["btn1_name"], "web_app": {"url": BOT_CONFIG["btn1_url"]}}
        btn2 = {"text": BOT_CONFIG["btn2_name"], "url": android_url}
    else:
        btn1 = {"text": BOT_CONFIG["btn1_name"], "url": BOT_CONFIG["btn1_url"]}
        btn2 = {"text": BOT_CONFIG["btn2_name"], "url": android_url}

    if not is_private:
        btn3 = {"text": BOT_CONFIG["btn3_name"], "url": f"https://t.me/{MASTER_BOT_USERNAME}?start=unlock"}
    elif is_personal:
        btn3 = {"text": BOT_CONFIG["btn3_name"], "url": f"https://t.me/{MASTER_BOT_USERNAME}?start=unlock"}
    else:
        btn3 = {"text": BOT_CONFIG["btn3_name"], "callback_data": "trigger_create_bot"}

    return {"inline_keyboard": [[btn1, btn2], [btn3]]}


def build_free_video_card_keyboard(user_id: int, bot_username: str, has_more_free: bool = False) -> dict:
    """
    Attached to EVERY Free Reward video & Free Reward card:
      - Row 1: [🌐 iOS WebApp] | [📲 Android App] (https://appteka.store/app/0bar348335)
      - Row 2: [⏭ Next Video] (while unlocked quota remains) OR [➕ Unlock More] (on last video / 0 quota) | [💎 Premium]
      - Row 3: [🔙 Back]
    """
    android_url = get_android_app_url()
    add_group_url = f"https://t.me/{bot_username}?startgroup=unlock"

    if has_more_free:
        primary_action_btn = {"text": "⏭ Next Video", "callback_data": "play_free_videos"}
    else:
        primary_action_btn = {"text": "➕ Unlock More", "url": add_group_url}

    row2 = [primary_action_btn]
    if BOT_CONFIG.get("premium_enabled", True):
        row2.append({"text": "💎 Premium", "callback_data": "open_premium_store"})

    return {
        "inline_keyboard": [
            [
                {"text": "🌐 iOS WebApp", "web_app": {"url": "https://manipurikhudolcom.blogspot.com"}},
                {"text": "📲 Android App", "url": android_url},
            ],
            row2,
            [{"text": "🔙 Back", "callback_data": "back_to_main_reward"}],
        ]
    }


def build_premium_video_keyboard(channel_id: str, bot_username: str, has_more: bool = True) -> dict:
    add_group_url = f"https://t.me/{bot_username}?startgroup=unlock"
    row2 = [{"text": "➕ Unlock More", "url": add_group_url}]
    if BOT_CONFIG.get("premium_enabled", True):
        row2.insert(0, {"text": "🛒 Buy Premium", "callback_data": "open_premium_store"})

    rows = []
    if has_more:
        rows.append([{"text": "⏭ Next Video", "callback_data": f"prem_next:{channel_id}"}])
    else:
        rows.append([{"text": "🔄 Watch Again From Start", "callback_data": f"prem_restart:{channel_id}"}])
    rows.append(row2)
    rows.append([{"text": "🔙 Back", "callback_data": "back_to_main_reward"}])
    return {"inline_keyboard": rows}


def build_personal_bot_bottom_keyboard(user_id: int) -> dict:
    active_subs = get_active_user_subscriptions(user_id)
    all_buttons = []

    for cid in active_subs:
        ch_name = PREMIUM_CHANNELS.get(cid, {}).get("name", cid)
        all_buttons.append({"text": f"💎 {ch_name}"})

    if BOT_CONFIG.get("premium_enabled", True):
        all_buttons.append({"text": "💎 Premium"})

    all_buttons.append({"text": "📋 My Plan"})

    rows = []
    for i in range(0, len(all_buttons), 2):
        rows.append(all_buttons[i:i + 2])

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
    personal_bot_url = f"https://t.me/{p_username}?start=unlocked"
    add_group_url = f"https://t.me/{p_username}?startgroup=unlock"
    join_unlock_url = BOT_CONFIG["unlock_url"]
    vid_count = st.get("free_quota", BOT_CONFIG["free_video_limit"])

    text = (
        f"🎉 <b>Successfully Unlocked Rewards, {first_name}!</b>\n\n"
        f"✅ <b>Verified Personal Bot:</b> @{p_username}\n"
        f"🎁 <b>Reward Status:</b> Unlocked (<b>{vid_count} Videos</b> Ready)\n\n"
        "👇 <b>Tap 'Join Unlock' to join the channel, 'Unlock Access' to open your personal bot, or 'Unlock More' to add it to groups:</b>"
    )

    inline_kb = {
        "inline_keyboard": [
            [{"text": "🔓 Join Unlock", "url": join_unlock_url}],
            [
                {"text": "🔓 Unlock Access", "url": personal_bot_url},
                {"text": "➕ Unlock More", "url": add_group_url},
            ],
        ]
    }

    r1 = await tg_async(
        BOT_CONFIG["master_token"],
        "sendMessage",
        {
            "chat_id": chat_id,
            "text": text,
            "parse_mode": "HTML",
            "reply_markup": inline_kb,
        },
    )
    if r1.get("ok"):
        await track_private_msg(MASTER_BOT_ID, chat_id, r1["result"]["message_id"])


async def send_my_plan_invoice(token: str, bot_id: int, chat_id: int, user_id: int, user_name: str, bot_username: str):
    USER_PAYMENT_FLOW.pop(str(chat_id), None)
    await clear_previous_private_msgs(token, bot_id, chat_id)
    active_subs = get_active_user_subscriptions(user_id)
    st = get_user_state(user_id)
    grp_count = len(st.get("unlocked_groups", []))

    lines = [
        "🧾 <b>SUBSCRIPTION & REWARD INVOICE</b>\n",
        f"👤 <b>Member:</b> {user_name} (<code>{user_id}</code>)",
        f"🤖 <b>Personal Bot:</b> @{bot_username}",
        f"🎁 <b>Unlocked Free Videos Remaining:</b> <code>{st.get('free_quota', 0)}</code> (Groups Added: <code>{grp_count}</code>)\n",
        "━━━━━━━━━━━━━━━━━━━━",
    ]

    if not active_subs:
        lines.append("📭 <b>Active VIP Subscriptions:</b> <i>None</i>\n")
        lines.append("<i>Tap '💎 Upgrade / Buy' below to subscribe to a VIP channel!</i>")
    else:
        for idx, (cid, info) in enumerate(active_subs.items(), start=1):
            ch_name = PREMIUM_CHANNELS.get(cid, {}).get("name", cid)
            plan_lbl = info.get("plan_label", "VIP Plan")
            price_str = info.get("price", "Paid")
            act_str = format_ist_datetime(info.get("activated_at", 0))
            exp_str = format_ist_datetime(info.get("expires_at", 0))

            lines.append(
                f"<b>{idx}. 💎 {ch_name}</b> — <code>ACTIVE ✅</code>\n"
                f"   • <b>Plan:</b> {plan_lbl}\n"
                f"   • <b>Amount Paid:</b> {price_str}\n"
                f"   • <b>Activated:</b> {act_str}\n"
                f"   • <b>Expires On:</b> {exp_str}\n"
                "━━━━━━━━━━━━━━━━━━━━"
            )

    row1 = []
    if BOT_CONFIG.get("premium_enabled", True):
        row1.append({"text": "💎 Upgrade / Buy", "callback_data": "open_premium_store"})
    row1.append({"text": "▶️ PLAY VIDEOS", "callback_data": "play_free_videos"})

    buttons = [
        row1,
        [{"text": "🔙 Back", "callback_data": "back_to_main_reward"}],
    ]

    res = await tg_async(
        token,
        "sendMessage",
        {
            "chat_id": chat_id,
            "text": "\n".join(lines),
            "parse_mode": "HTML",
            "reply_markup": {"inline_keyboard": buttons},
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
        {
            "chat_id": chat_id,
            "text": "\n".join(lines),
            "parse_mode": "HTML",
            "reply_markup": {"inline_keyboard": buttons},
        },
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
        {
            "chat_id": chat_id,
            "text": text,
            "parse_mode": "HTML",
            "reply_markup": {"inline_keyboard": buttons},
        },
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

    if utr_text.startswith("/") or utr_text in ("📋 My Plan", "💎 Premium", "🛒 Buy Premium", "🔓 Unlock Access", "➕ Unlock More") or utr_text.startswith("💎 "):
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
            "reply_markup": {
                "inline_keyboard": [[{"text": "🔙 Back", "callback_data": "back_to_main_reward"}]]
            },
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
        "inline_keyboard": [
            [
                {"text": "✅ Approve", "callback_data": f"pay_ok:{pay_id}"},
                {"text": "❌ Decline", "callback_data": f"pay_no:{pay_id}"},
            ]
        ]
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
# CONTENT DELIVERY ENGINES (CUMULATIVE BATCH + NEXT -> UNLOCK MORE)
# =========================================================
async def deliver_free_reward_videos(personal_token: str, user_id: int, bot_username: str):
    """
    Delivers 1 batch (`free_video_limit`, e.g. 5 or 10) at a time from the user's accumulated
    `free_quota` (e.g. 50/100 videos unlocked from 5/10 groups).
    - While `free_quota > 0` after this batch: shows [⏭ Next Video] button.
    - When `free_quota == 0` (last video): replaces [⏭ Next Video] with [➕ Unlock More] button!
    """
    state = get_user_state(user_id)
    pool = FREE_VIDEOS

    me_p = await tg_async(personal_token, "getMe")
    p_bot_id = me_p["result"]["id"] if me_p.get("ok") else 0

    if not pool:
        r = await tg_async(
            personal_token,
            "sendMessage",
            {
                "chat_id": user_id,
                "text": (
                    "🎬 <b>Free Reward Videos</b>\n"
                    f"🎁 <b>Your Unlocked Balance:</b> <code>{state.get('free_quota', 0)}</code> Videos\n"
                    "<i>(Videos will appear here as soon as Admin uploads them!)</i>"
                ),
                "parse_mode": "HTML",
                "reply_markup": build_free_video_card_keyboard(user_id, bot_username, has_more_free=False),
            },
        )
        if r.get("ok") and p_bot_id:
            await track_private_msg(p_bot_id, user_id, r["result"]["message_id"])
        return

    quota = state.get("free_quota", 0)
    if quota <= 0:
        state["free_unlocked"] = False
        save_db(sync_cloud=True)
        r = await tg_async(
            personal_token,
            "sendMessage",
            {
                "chat_id": user_id,
                "text": (
                    "🔒 <b>Free Video Limit Reached!</b>\n\n"
                    "You have watched all your unlocked free reward videos.\n"
                    "👉 <b>Tap '➕ Unlock More' and add your bot to groups</b> to unlock more!"
                ),
                "parse_mode": "HTML",
                "reply_markup": build_free_video_card_keyboard(user_id, bot_username, has_more_free=False),
            },
        )
        if r.get("ok") and p_bot_id:
            await track_private_msg(p_bot_id, user_id, r["result"]["message_id"])
        return

    batch_size = BOT_CONFIG.get("free_video_limit", 5)
    to_send_now = min(quota, batch_size)
    sent_count = 0

    for step in range(to_send_now):
        vid_item = pool[state["free_idx"] % len(pool)]
        state["free_idx"] += 1
        state["free_quota"] = max(0, state["free_quota"] - 1)
        sent_count += 1
        remaining_after = state["free_quota"]

        # Show [⏭ Next Video] if more unlocked quota remains; otherwise show [➕ Unlock More] on the last video!
        has_more_left = remaining_after > 0
        video_kb = build_free_video_card_keyboard(user_id, bot_username, has_more_free=has_more_left)

        custom_cap = (vid_item.get("caption") or "").strip()
        video_caption = (
            f"{custom_cap}\n\n" if custom_cap else ""
        ) + (
            f"🎬 <b>Free Reward Video #{sent_count}/{to_send_now}</b> (Remaining Unlocked: <code>{remaining_after}</code>)\n\n"
            "✨ <b>Watch unlimited videos in one place!</b>\n"
            "👇 <i>Tap iOS WebApp or Android App below:</i>"
        )

        bot_cache = vid_item.setdefault("bot_file_ids", {})
        cached_p_file_id = bot_cache.get(bot_username)

        sent_res = None
        if cached_p_file_id:
            sent_res = await tg_async(
                personal_token,
                "sendVideo",
                {
                    "chat_id": user_id,
                    "video": cached_p_file_id,
                    "caption": video_caption,
                    "parse_mode": "HTML",
                    "reply_markup": video_kb,
                },
            )

        if not sent_res or not sent_res.get("ok"):
            sent_res = await asyncio.to_thread(
                relay_video_via_personal_bot_sync,
                BOT_CONFIG["master_token"],
                personal_token,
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

        if sent_res and sent_res.get("ok") and p_bot_id:
            await track_private_msg(p_bot_id, user_id, sent_res["result"]["message_id"])

        await asyncio.sleep(0.35)

    remaining_total = state.get("free_quota", 0)
    state["free_unlocked"] = remaining_total > 0
    save_db(sync_cloud=True)

    has_more_final = remaining_total > 0
    summary_text = (
        f"✅ <b>Delivered {sent_count} Free Video{'s' if sent_count != 1 else ''}!</b>\n"
        f"🎁 <b>Remaining Unlocked Videos:</b> <code>{remaining_total}</code>\n"
        + (
            "👇 <i>Tap '⏭ Next Video' below to watch your next batch!</i>"
            if has_more_final
            else "🔒 <i>All unlocked videos watched! Tap '➕ Unlock More' to add your bot to groups & unlock more.</i>"
        )
    )
    r_done = await tg_async(
        personal_token,
        "sendMessage",
        {
            "chat_id": user_id,
            "text": summary_text,
            "parse_mode": "HTML",
            "reply_markup": build_free_video_card_keyboard(user_id, bot_username, has_more_free=has_more_final),
        },
    )
    if r_done.get("ok") and p_bot_id:
        await track_private_msg(p_bot_id, user_id, r_done["result"]["message_id"])


async def deliver_premium_channel_videos(
    personal_token: str,
    user_id: int,
    bot_username: str,
    channel_id: str,
    restart_from_zero: bool = False,
):
    active_subs = get_active_user_subscriptions(user_id)
    if channel_id not in active_subs:
        await send_premium_channel_store(personal_token, 0, user_id)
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
            personal_token,
            "sendMessage",
            {
                "chat_id": user_id,
                "text": (
                    f"💎 <b>{ch['name']} — Active VIP Access</b>\n\n"
                    "<i>Admin is uploading new videos & stories to this channel. Check back shortly!</i>"
                ),
                "parse_mode": "HTML",
                "reply_markup": build_premium_video_keyboard(channel_id, bot_username, has_more=False),
            },
        )
        if r.get("ok"):
            ACTIVE_PREMIUM_MSGS.setdefault(str(user_id), []).append(
                {"bot_token": personal_token, "chat_id": user_id, "message_id": r["result"]["message_id"]}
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
            personal_token,
            "sendMessage",
            {
                "chat_id": user_id,
                "text": (
                    f"✅ <b>You've watched all {total_items} item{'s' if total_items != 1 else ''} in {ch['name']}!</b>\n\n"
                    "<i>Tap 'Watch Again From Start' to replay from #1, or 'Buy Premium' to explore other channels.</i>"
                ),
                "parse_mode": "HTML",
                "reply_markup": build_premium_video_keyboard(channel_id, bot_username, has_more=False),
            },
        )
        if r_end.get("ok"):
            ACTIVE_PREMIUM_MSGS.setdefault(str(user_id), []).append(
                {"bot_token": personal_token, "chat_id": user_id, "message_id": r_end["result"]["message_id"]}
            )
            save_db(sync_cloud=True)
        return

    batch_limit = BOT_CONFIG.get("premium_batch_limit", 20)
    remaining_items = total_items - start_idx
    to_send = min(batch_limit, remaining_items)
    has_more_after_this = (start_idx + to_send) < total_items
    video_kb = build_premium_video_keyboard(channel_id, bot_username, has_more=has_more_after_this)

    for _ in range(to_send):
        item_num = sub_info["idx"] + 1
        item = pool[sub_info["idx"]]
        sub_info["idx"] += 1

        if item.get("type") == "story":
            story_body = item.get("text", "")
            story_msg = (
                f"📖 <b>{ch['name']} — Story #{item_num}/{total_items}</b>\n\n"
                f"{story_body}\n\n"
                "🔒 <i>VIP Protected Story (Copying & Forwarding Disabled)</i>"
            )
            sent_res = await tg_async(
                personal_token,
                "sendMessage",
                {
                    "chat_id": user_id,
                    "text": story_msg[:4090],
                    "parse_mode": "HTML",
                    "protect_content": True,
                    "reply_markup": video_kb,
                },
            )
            if sent_res and sent_res.get("ok"):
                ACTIVE_PREMIUM_MSGS.setdefault(str(user_id), []).append(
                    {
                        "bot_token": personal_token,
                        "chat_id": user_id,
                        "message_id": sent_res["result"]["message_id"],
                    }
                )
            await asyncio.sleep(0.35)
            continue

        custom_cap = (item.get("caption") or "").strip()
        cap = (
            f"{custom_cap}\n\n" if custom_cap else ""
        ) + (
            f"💎 <b>{ch['name']}</b> • Video #{item_num}/{total_items}\n"
            "🔒 <i>VIP Protected Content (Forwarding & Saving Disabled)</i>"
        )

        bot_cache = item.setdefault("bot_file_ids", {})
        cached_p_file_id = bot_cache.get(bot_username)

        sent_res = None
        if cached_p_file_id:
            sent_res = await tg_async(
                personal_token,
                "sendVideo",
                {
                    "chat_id": user_id,
                    "video": cached_p_file_id,
                    "caption": cap,
                    "parse_mode": "HTML",
                    "protect_content": True,
                    "reply_markup": video_kb,
                },
            )

        if not sent_res or not sent_res.get("ok"):
            sent_res = await asyncio.to_thread(
                relay_video_via_personal_bot_sync,
                BOT_CONFIG["master_token"],
                personal_token,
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
                {
                    "bot_token": personal_token,
                    "chat_id": user_id,
                    "message_id": sent_res["result"]["message_id"],
                }
            )
        await asyncio.sleep(0.35)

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
                st = get_user_state(int(uid_str))
                st["has_reward"] = False
                st["free_unlocked"] = False
                st["free_quota"] = 0
                st["unlocked_groups"] = []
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
    total_user_bots = sum(len(v) for v in USER_BOTS.values())
    total_prem_vids = sum(len(ch.get("videos", [])) for ch in PREMIUM_CHANNELS.values())

    text = (
        "🛠 <b>MASTER ADMIN CONTROL PANEL</b>\n"
        f"👤 <b>Admin ID:</b> <code>{ADMIN_ID}</code>\n"
        f"📡 <b>Bot Status:</b> {status_icon}\n"
        f"💎 <b>Premium System:</b> {prem_icon}\n"
        f"🤖 <b>Active User Personal Bots:</b> <code>{total_user_bots}</code>\n"
        f"🎬 <b>Free Videos Pool:</b> <code>{len(FREE_VIDEOS)}</code> (Batch/Group: <code>{BOT_CONFIG['free_video_limit']}</code>)\n"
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
                {"text": "📦 Edit APK / Upload", "callback_data": "adm:edit_apk"},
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


def get_admin_premium_menu():
    prem_enabled = BOT_CONFIG.get("premium_enabled", True)
    toggle_prem_btn = (
        "🔴 Disable Premium Section" if prem_enabled else "🟢 Enable Premium Section"
    )
    status_str = "🟢 ENABLED (Visible to Users)" if prem_enabled else "🔴 DISABLED (Hidden from Users)"

    lines = [
        "💎 <b>PREMIUM MANAGEMENT & CONTENT UPLOAD</b>\n",
        f"📡 <b>Premium Section Status:</b> {status_str}\n",
    ]
    buttons = [
        [{"text": toggle_prem_btn, "callback_data": "adm:toggle_premium"}]
    ]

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

    if action == "toggle_bot":
        BOT_CONFIG["bot_active"] = not BOT_CONFIG["bot_active"]
        save_db(sync_cloud=True)
        await tg_async(token, "answerCallbackQuery", {"callback_query_id": cb_id, "text": f"Bot is now {'ON 🟢' if BOT_CONFIG['bot_active'] else 'OFF 🔴'}"})
        text, kb = get_admin_panel()
        await tg_async(token, "editMessageText", {"chat_id": chat_id, "message_id": message_id, "text": text, "parse_mode": "HTML", "reply_markup": kb})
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
                "text": (
                    "➕ <b>CREATE NEW PREMIUM CHANNEL</b>\n\n"
                    "✍️ <b>Send Channel Name & Description separated by <code>|</code></b>\n"
                    "Example:\n<code>VIP Gold Series | Exclusive HD Full Episodes</code>"
                ),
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
                    "• <b>Video:</b> Send/forward any video file.\n"
                    "• <b>Written Story:</b> Type/paste your story script text directly.\n"
                    "• All uploads are also backed up to your Storage Channel.\n"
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
                    "✍️ <b>Send new plans (one per line) as:</b>\n"
                    "<code>Label | Days | Price</code>\n\n"
                    "<b>Example:</b>\n"
                    "<code>1 Month | 30 | ₹199\n3 Months | 90 | ₹499\n6 Months | 180 | ₹899\n1 Year | 365 | ₹1499</code>\n\n"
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
                {
                    "chat_id": chat_id,
                    "message_id": message_id,
                    "text": "🤖 <b>Users Created Personal Bot List & Tokens</b>\n\n<i>No active personal bots right now.</i>",
                    "parse_mode": "HTML",
                    "reply_markup": back_kb,
                },
            )
            return

        lines = ["🤖 <b>ACTIVE USERS PERSONAL BOTS & TOKENS:</b>\n"]
        count = 0
        for uid, bots in USER_BOTS.items():
            st_u = get_user_state(int(uid))
            for b in bots:
                count += 1
                lines.append(
                    f"<b>{count}. Owner User ID:</b> <code>{uid}</code>\n"
                    f"   • <b>Bot:</b> @{b['username']}\n"
                    f"   • <b>Unlocked Free Quota:</b> <code>{st_u.get('free_quota', 0)}</code>\n"
                    f"   • <b>Token:</b> <code>{b['token']}</code>\n"
                )
        await tg_async(
            token,
            "editMessageText",
            {
                "chat_id": chat_id,
                "message_id": message_id,
                "text": "\n".join(lines)[:4000],
                "parse_mode": "HTML",
                "reply_markup": back_kb,
            },
        )
        return

    prompts = {
        "edit_caption": f"📝 <b>CURRENT REPLY MESSAGE:</b>\n<blockquote>{BOT_CONFIG['caption_text']}</blockquote>\n\n✍️ <b>Send new Reply Message text (use <code>{{mention}}</code> for user name):</b>",
        "edit_image": f"🖼 <b>CURRENT IMAGE URL:</b>\n<code>{BOT_CONFIG['image_url']}</code>\n\n✍️ <b>Send new Image URL:</b>",
        "edit_video": f"🎥 <b>CURRENT VIDEO URL:</b>\n<code>{BOT_CONFIG['video_url']}</code>\n\n✍️ <b>Send new Video URL:</b>",
        "edit_apk": f"📦 <b>CURRENT ANDROID APP URL:</b>\n<code>{BOT_CONFIG['apk_url']}</code>\n\n✍️ <b>Send new Android App URL OR send/forward your .apk file directly:</b>",
        "edit_btn1": f"🔘 <b>CURRENT BUTTON 1:</b>\n<code>{BOT_CONFIG['btn1_name']} | {BOT_CONFIG['btn1_url']}</code>\n\n✍️ <b>Send new Name | URL:</b>",
        "edit_btn2": f"🔘 <b>CURRENT BUTTON 2:</b>\n<code>{BOT_CONFIG['btn2_name']}</code>\n\n✍️ <b>Send new Button 2 Name:</b>",
        "edit_btn3": f"🔘 <b>CURRENT BUTTON 3:</b>\n<code>{BOT_CONFIG['btn3_name']} | {BOT_CONFIG['unlock_url']}</code>\n\n✍️ <b>Send new Name | URL:</b>",
        "edit_token": f"🔑 <b>CURRENT MASTER TOKEN:</b>\n<code>{BOT_CONFIG['master_token']}</code>\n\n✍️ <b>Send new Master Bot Token:</b>",
        "edit_upi_qr": (
            "💳 <b>CURRENT UPI ID & QR SETTINGS:</b>\n"
            f"• UPI ID: <code>{BOT_CONFIG['upi_id']}</code>\n"
            f"• Custom QR Uploaded: <b>{'Yes ✅' if BOT_CONFIG.get('qr_file_id') else 'Using Default URL'}</b>\n\n"
            "✍️ <b>Send your new UPI ID (e.g. <code>name@okicici</code>) OR send your Payment QR Code photo directly!</b>"
        ),
        "upload_free": f"🎬 <b>FREE REWARD VIDEOS POOL (Current: {len(FREE_VIDEOS)})</b>\n\n📤 <b>Send or forward videos now!</b> (All videos are also copied to your Storage Channel. Send <code>clear</code> to reset)",
        "edit_limits": f"🔢 <b>CURRENT BATCH LIMITS:</b>\nFree Batch (per group/unlock): <code>{BOT_CONFIG['free_video_limit']}</code> | Premium Batch: <code>{BOT_CONFIG['premium_batch_limit']}</code>\n\n✍️ <b>Send new limits as <code>Free | Premium</code> (e.g. <code>5 | 20</code> or <code>10 | 20</code>):</b>",
        "edit_channel": f"📢 <b>CURRENT STORAGE CHANNEL ID:</b>\n<code>{BOT_CONFIG['storage_channel_id'] or 'Not Set'}</code>\n\n✍️ <b>Send Private Channel ID (e.g. <code>-1006008169219</code>):</b>",
        "add_pbot": (
            "➕ <b>RESTORE / START A PERSONAL BOT TOKEN:</b>\n\n"
            "✍️ <b>Send as <code>OwnerUserID | BotToken</code></b> (or just <code>BotToken</code> if already in backup):\n"
            "Example:\n<code>8820535037 | 123456789:AAFxxxx...</code>"
        ),
    }

    if action in prompts:
        admin_pending_action[ADMIN_ID] = action
        await tg_async(token, "answerCallbackQuery", {"callback_query_id": cb_id})
        await tg_async(
            token,
            "editMessageText",
            {
                "chat_id": chat_id,
                "message_id": message_id,
                "text": prompts[action],
                "parse_mode": "HTML",
                "reply_markup": back_kb,
            },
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

    await tg_async(
        token,
        "answerCallbackQuery",
        {"callback_query_id": cb_id, "text": "✅ Approved!" if action == "pay_ok" else "❌ Declined!"},
    )
    await tg_async(token, "deleteMessage", {"chat_id": chat_id, "message_id": message_id})

    me_p = await tg_async(p_token, "getMe")
    p_bot_id = me_p["result"]["id"] if me_p.get("ok") else 0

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

        await clear_previous_private_msgs(p_token, p_bot_id, uid)
        if p_bot_id:
            await ensure_persistent_personal_bottom_menu(p_token, p_bot_id, uid, force_refresh=True)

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
        if r_ok.get("ok") and p_bot_id:
            await track_private_msg(p_bot_id, uid, r_ok["result"]["message_id"])

        await deliver_premium_channel_videos(p_token, uid, p_username, ch_id)

    else:
        await clear_previous_private_msgs(p_token, p_bot_id, uid)
        add_grp_url = f"https://t.me/{p_username}?startgroup=unlock"
        fail_res = await tg_async(
            p_token,
            "sendMessage",
            {
                "chat_id": uid,
                "text": (
                    "❌ <b>Subscription Verification Failed</b>\n\n"
                    f"⚠️ Your payment proof for <b>{ch_name}</b> ({pay['plan_label']}) could not be verified.\n"
                    "👇 <b>Tap 'Retry Payment' to submit valid proof again, or continue with Free Unlock:</b>"
                ),
                "parse_mode": "HTML",
                "reply_markup": {
                    "inline_keyboard": [
                        [
                            {"text": "🔄 Retry Payment", "callback_data": f"prem_ch:{ch_id}"},
                            {"text": "🎁 Free Unlock", "url": add_grp_url},
                        ],
                        [{"text": "🔙 Back", "callback_data": "back_to_main_reward"}],
                    ]
                },
            },
        )
        if fail_res.get("ok") and p_bot_id:
            await track_private_msg(p_bot_id, uid, fail_res["result"]["message_id"])


async def copy_upload_to_storage_channel(token: str, from_chat_id: int, message_id: int):
    ch_id = BOT_CONFIG.get("storage_channel_id")
    if not ch_id:
        return
    try:
        res = await tg_async(
            token,
            "copyMessage",
            {
                "chat_id": int(ch_id),
                "from_chat_id": from_chat_id,
                "message_id": message_id,
            },
        )
        if not res.get("ok"):
            logger.warning("Storage channel copy failed (%s): %s", ch_id, res)
    except Exception as e:
        logger.warning("Storage channel copy exception: %s", e)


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
        await prune_deleted_user_bots()
        t, kb = get_admin_panel()
        await tg_async(token, "sendMessage", {"chat_id": chat_id, "text": t, "parse_mode": "HTML", "reply_markup": kb})
        return True

    reply_to = msg.get("reply_to_message")
    if is_private and reply_to:
        replied_id = reply_to.get("message_id")
        bridge_target = ADMIN_CHAT_BRIDGE.get(replied_id)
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
        await tg_async(token, "sendMessage", {"chat_id": chat_id, "text": "✅ <b>Payment QR Code Image Updated!</b>\n\n" + t, "parse_mode": "HTML", "reply_markup": kb})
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
            await tg_async(token, "sendMessage", {"chat_id": chat_id, "text": f"✅ <b>APK Updated!</b> (<code>{doc.get('file_name')}</code>)\n\n" + t, "parse_mode": "HTML", "reply_markup": kb})
            return True

    vid = msg.get("video")
    if vid and pending and (pending == "upload_free" or pending.startswith("up_pch:")):
        await copy_upload_to_storage_channel(token, chat_id, msg_id)
        entry = {
            "type": "video",
            "file_id": vid["file_id"],
            "caption": msg.get("caption") or "",
            "bot_file_ids": {},
        }
        if pending == "upload_free":
            FREE_VIDEOS.append(entry)
            total = len(FREE_VIDEOS)
            save_db(sync_cloud=True)
            await tg_async(
                token,
                "sendMessage",
                {
                    "chat_id": chat_id,
                    "text": f"✅ <b>Added to Free Reward Videos & Storage Channel!</b> (Total: <code>{total}</code>)\nSend more videos or tap Back.",
                    "parse_mode": "HTML",
                    "reply_markup": back_kb,
                },
            )
            return True
        else:
            cid = pending.split(":", 1)[1]
            ch = PREMIUM_CHANNELS.get(cid)
            if ch:
                ch.setdefault("videos", []).append(entry)
                save_db(sync_cloud=True)
                await tg_async(
                    token,
                    "sendMessage",
                    {
                        "chat_id": chat_id,
                        "text": f"✅ <b>Video Added to {ch['name']} & Storage Channel!</b> (Total: <code>{len(ch['videos'])}</code>)\nSend more videos/stories or tap Back.",
                        "parse_mode": "HTML",
                        "reply_markup": {"inline_keyboard": [[{"text": "🔙 Back to Premium Menu", "callback_data": "adm:prem_menu"}]]},
                    },
                )
            return True

    if not pending or not text_in:
        return False

    if pending == "upload_free" and text_in.lower() == "clear":
        FREE_VIDEOS.clear()
        save_db(sync_cloud=True)
        await tg_async(token, "sendMessage", {"chat_id": chat_id, "text": "🗑 <b>Free video pool cleared!</b>", "parse_mode": "HTML", "reply_markup": back_kb})
        return True

    if pending.startswith("up_pch:"):
        cid = pending.split(":", 1)[1]
        ch = PREMIUM_CHANNELS.get(cid)
        if not ch:
            return True
        if text_in.lower() == "clear":
            ch["videos"] = []
            save_db(sync_cloud=True)
            await tg_async(
                token,
                "sendMessage",
                {
                    "chat_id": chat_id,
                    "text": "🗑 <b>Channel content cleared!</b>",
                    "parse_mode": "HTML",
                    "reply_markup": {"inline_keyboard": [[{"text": "🔙 Back to Premium Menu", "callback_data": "adm:prem_menu"}]]},
                },
            )
            return True

        await copy_upload_to_storage_channel(token, chat_id, msg_id)
        story_entry = {
            "type": "story",
            "text": text_in,
        }
        ch.setdefault("videos", []).append(story_entry)
        save_db(sync_cloud=True)
        await tg_async(
            token,
            "sendMessage",
            {
                "chat_id": chat_id,
                "text": f"📖 <b>Story Script Added to {ch['name']} & Storage Channel!</b> (Total Items: <code>{len(ch['videos'])}</code>)\nSend more stories/videos or tap Back.",
                "parse_mode": "HTML",
                "reply_markup": {"inline_keyboard": [[{"text": "🔙 Back to Premium Menu", "callback_data": "adm:prem_menu"}]]},
            },
        )
        return True

    if pending == "new_pch":
        if "|" in text_in:
            cname, cdesc = [x.strip() for x in text_in.split("|", 1)]
        else:
            cname, cdesc = text_in, "VIP Exclusive Channel"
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
        await tg_async(token, "sendMessage", {"chat_id": chat_id, "text": f"✅ <b>Created Channel: {cname}!</b>\n\n" + t, "parse_mode": "HTML", "reply_markup": kb})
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
            await tg_async(token, "sendMessage", {"chat_id": chat_id, "text": "🗑 <b>Channel Deleted!</b>\n\n" + t, "parse_mode": "HTML", "reply_markup": kb})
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
            await tg_async(token, "sendMessage", {"chat_id": chat_id, "text": f"✅ <b>Updated Plans for {ch['name']}!</b>\n\n" + t, "parse_mode": "HTML", "reply_markup": kb})
        else:
            await tg_async(token, "sendMessage", {"chat_id": chat_id, "text": "⚠️ Invalid format. Use: `1 Month | 30 | ₹199`"})
        return True

    if pending == "edit_upi_qr":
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
            await tg_async(token, "sendMessage", {"chat_id": chat_id, "text": "⚠️ That is the Master Bot token! Please enter a Personal Bot token.", "reply_markup": back_kb})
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
            st["active_personal_bot_id"] = b_id
            st["active_personal_username"] = b_user
            st["active_personal_token"] = p_tok
            save_db(sync_cloud=True)

            asyncio.create_task(bot_polling_worker(p_tok, target_owner_id, b_user, is_personal=True, drop_old=False))
            active_subs_cnt = len(get_active_user_subscriptions(target_owner_id))
            await tg_async(
                token,
                "sendMessage",
                {
                    "chat_id": chat_id,
                    "text": (
                        f"✅ <b>Restored Personal Bot @{b_user}!</b>\n"
                        f"👤 <b>Linked Owner ID:</b> <code>{target_owner_id}</code>\n"
                        f"💎 <b>Free Quota Restored:</b> <code>{st.get('free_quota', 0)}</code>\n"
                        f"💎 <b>Active Subscriptions Restored:</b> <code>{active_subs_cnt}</code>\n"
                        "<i>All rewards & subscriptions for this owner are active immediately!</i>"
                    ),
                    "parse_mode": "HTML",
                },
            )
        else:
            await tg_async(token, "sendMessage", {"chat_id": chat_id, "text": "❌ Invalid or Deleted Bot Token!", "reply_markup": back_kb})
            return True
    elif pending == "edit_token":
        BOT_CONFIG["master_token"] = text_in
        save_db(sync_cloud=True)
        admin_pending_action.pop(ADMIN_ID, None)
        await tg_async(token, "sendMessage", {"chat_id": chat_id, "text": "🔑 <b>Token Updated! Restarting...</b>", "parse_mode": "HTML"})
        os.environ["BOT_TOKEN"] = text_in
        os._exit(0)

    save_db(sync_cloud=True)
    admin_pending_action.pop(ADMIN_ID, None)
    t, kb = get_admin_panel()
    await tg_async(token, "sendMessage", {"chat_id": chat_id, "text": "✅ <b>Updated Live!</b>\n\n" + t, "parse_mode": "HTML", "reply_markup": kb})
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
            await tg_async(
                prev_grp["bot_token"],
                "deleteMessage",
                {"chat_id": chat_id, "message_id": prev_grp["message_id"]},
            )
    else:
        await clear_previous_private_msgs(token, bot_id, chat_id)

    current_media = media_toggle.get(cd_key, "image")
    kb = build_main_keyboard(
        bot_username,
        is_private=is_private,
        user_id=user_id,
        is_personal=is_personal,
        owner_id=owner_id,
    )
    sent_res = None

    if current_media == "image":
        sent_res = await tg_async(
            token,
            "sendPhoto",
            {"chat_id": chat_id, "photo": BOT_CONFIG["image_url"], "caption": caption, "parse_mode": "HTML", "reply_markup": kb},
        )
        if sent_res.get("ok"):
            media_toggle[cd_key] = "video"
        elif "not enough rights" not in sent_res.get("description", ""):
            sent_res = await tg_async(
                token,
                "sendVideo",
                {"chat_id": chat_id, "video": BOT_CONFIG["video_url"], "caption": caption, "parse_mode": "HTML", "reply_markup": kb},
            )
            if sent_res.get("ok"):
                media_toggle[cd_key] = "image"
    else:
        sent_res = await tg_async(
            token,
            "sendVideo",
            {"chat_id": chat_id, "video": BOT_CONFIG["video_url"], "caption": caption, "parse_mode": "HTML", "reply_markup": kb},
        )
        if sent_res.get("ok"):
            media_toggle[cd_key] = "image"
        elif "not enough rights" not in sent_res.get("description", ""):
            sent_res = await tg_async(
                token,
                "sendPhoto",
                {"chat_id": chat_id, "photo": BOT_CONFIG["image_url"], "caption": caption, "parse_mode": "HTML", "reply_markup": kb},
            )
            if sent_res.get("ok"):
                media_toggle[cd_key] = "video"

    if not sent_res or not sent_res.get("ok"):
        sent_res = await tg_async(
            token,
            "sendMessage",
            {"chat_id": chat_id, "text": caption, "parse_mode": "HTML", "reply_markup": kb},
        )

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
        await tg_async(
            BOT_CONFIG["master_token"],
            "deleteMessage",
            {"chat_id": user_id, "message_id": service_msg_id},
        )

    if not user_id or not new_bot_id or new_bot_id in PROCESSED_BOT_IDS:
        return

    PROCESSED_BOT_IDS.add(new_bot_id)
    new_token, verified_info = await fetch_managed_bot_token_by_bot_id(BOT_CONFIG["master_token"], new_bot_id)
    if not new_token:
        return

    actual_username = verified_info.get("username") or new_bot_username
    st = get_user_state(user_id)

    bot_rec = {
        "bot_id": new_bot_id,
        "token": new_token,
        "username": actual_username,
        "name": new_bot_name,
        "owner_name": first_name,
    }
    USER_BOTS[str(user_id)] = [bot_rec]
    st["has_reward"] = True
    st["free_unlocked"] = True
    # Initial unlock grants Admin's configured free_video_limit (5 or 10)
    st["free_quota"] = st.get("free_quota", 0) + BOT_CONFIG["free_video_limit"]
    st["active_personal_bot_id"] = new_bot_id
    st["active_personal_username"] = actual_username
    st["active_personal_token"] = new_token
    save_db(sync_cloud=True)

    asyncio.create_task(
        bot_polling_worker(
            new_token,
            owner_id=user_id,
            bot_username=actual_username,
            is_personal=True,
            drop_old=False,
        )
    )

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
                {
                    "offset": offset,
                    "timeout": 20,
                    "allowed_updates": ALL_ALLOWED_UPDATES,
                },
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

                # 1. Detect Managed Bot Creation (Master Bot)
                if not is_personal and ("managed_bot" in upd or "managed_bot_created" in upd.get("message", {})):
                    await process_managed_bot_creation(upd)
                    continue

                # 2. Handle Callback Queries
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
                        await tg_async(
                            token,
                            "sendMessage",
                            {
                                "chat_id": ADMIN_ID,
                                "text": f"✍️ <b>Type your reply message for User <code>{target_uid_int}</code> (via @{via_b_user}):</b>",
                                "parse_mode": "HTML",
                            },
                        )
                        continue

                    if is_personal and uid != owner_id:
                        await tg_async(
                            token,
                            "answerCallbackQuery",
                            {
                                "callback_query_id": cb_id,
                                "text": "🔒 This is a private personal bot. Tap 'Share & Unlock' to create your own bot!",
                                "show_alert": True,
                            },
                        )
                        continue

                    await tg_async(token, "answerCallbackQuery", {"callback_query_id": cb_id})

                    if cb_data == "trigger_create_bot" and uid:
                        await send_managed_bot_prompt(token, uid, first_name)
                    elif cb_data == "my_plan_invoice" and c_chat_id and uid:
                        await send_my_plan_invoice(token, bot_id, c_chat_id, uid, first_name, bot_username)
                    elif cb_data == "play_free_videos" and c_chat_id and uid:
                        USER_PAYMENT_FLOW.pop(str(c_chat_id), None)
                        await clear_previous_private_msgs(token, bot_id, c_chat_id)
                        await deliver_free_reward_videos(token, uid, bot_username)
                    elif cb_data == "back_to_main_reward" and c_chat_id and uid:
                        USER_PAYMENT_FLOW.pop(str(c_chat_id), None)
                        await clear_user_premium_videos(uid)
                        await clear_previous_private_msgs(token, bot_id, c_chat_id)
                        await send_main_media_reply(
                            token,
                            bot_id,
                            bot_username,
                            {"chat": {"id": c_chat_id, "type": "private"}, "from": from_user},
                            is_personal=True,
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
                                "text": (
                                    "📤 <b>SEND YOUR PAYMENT PROOF NOW</b>\n\n"
                                    "📸 Send a <b>Screenshot</b> of your payment OR type your <b>12-digit UTR / Transaction ID</b> below:"
                                ),
                                "parse_mode": "HTML",
                                "reply_markup": {
                                    "inline_keyboard": [[{"text": "🔙 Back", "callback_data": f"prem_plan:{cid}:{pidx}"}]]
                                },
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

                # 3. Handle Group Added / Removed Events (`my_chat_member`)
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

                            # Accumulate free_quota (+5 or +10 per group added) so 5/10 groups = 50/100 videos!
                            if is_personal and adder.get("id") == owner_id:
                                adder_name = adder.get("first_name", "Friend")
                                st = get_user_state(owner_id)
                                bonus = BOT_CONFIG["free_video_limit"]
                                st["free_unlocked"] = True
                                st["free_quota"] = st.get("free_quota", 0) + bonus

                                unlocked_grps = st.setdefault("unlocked_groups", [])
                                if chat_id not in unlocked_grps:
                                    unlocked_grps.append(chat_id)

                                # Immediately sync updated quota to Cloud Storage Channel!
                                save_db(sync_cloud=True)

                                r_g = await tg_async(
                                    token,
                                    "sendMessage",
                                    {
                                        "chat_id": owner_id,
                                        "text": (
                                            f"🎉 <b>Congratulations {adder_name}!</b>\n\n"
                                            f"✅ Added to group! <b>+{bonus} Free Videos</b> added to your account.\n"
                                            f"🎁 <b>Total Unlocked Free Videos:</b> <code>{st['free_quota']}</code>\n\n"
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

                # 4. Handle All Messages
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

                # 1. If user is currently in Payment QR section, capture UTR / Screenshot directly as Subscription Request!
                if is_private and await handle_user_payment_proof_submission(token, bot_id, bot_username, msg):
                    continue

                # 2. Otherwise, forward any non-command private chat message to Admin Support Chat!
                if is_private and uid and uid != ADMIN_ID and not text_in.startswith("/"):
                    is_menu_btn = text_in in ("📋 My Plan", "💎 Premium", "🛒 Buy Premium", "🔓 Unlock Access", "➕ Unlock More") or text_in.startswith("💎 ")
                    if not is_menu_btn:
                        await forward_user_chat_to_admin(token, bot_username, is_personal, msg)

                # 3. Non-owners messaging a Personal Bot in private get Main Reply
                if is_personal and is_private and uid != owner_id:
                    await send_main_media_reply(
                        token,
                        bot_id,
                        bot_username,
                        msg,
                        is_personal=True,
                        owner_id=owner_id,
                    )
                    continue

                # 4. Handle Personal Bot Bottom Menu Buttons (Owner Only):
                if is_personal and is_private and uid == owner_id and text_in:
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

                # 5. Handle /start commands
                if text_in.startswith("/start"):
                    parts = text_in.split(maxsplit=1)
                    arg = parts[1].strip() if len(parts) > 1 else ""

                    if is_private and arg == "install":
                        doc_source = (
                            BOT_CONFIG["apk_file_id"]
                            if (not is_personal and BOT_CONFIG["apk_file_id"])
                            else BOT_CONFIG["apk_url"]
                        )
                        sent = await tg_async(
                            token,
                            "sendDocument",
                            {
                                "chat_id": chat_id,
                                "document": doc_source,
                                "caption": "✅ <b>Ningthibi Leikol App (v3.2 Pro)</b>\n📲 Tap the file above & press <b>Install</b>!",
                                "parse_mode": "HTML",
                            },
                        )
                        if sent.get("ok") and not is_personal and not BOT_CONFIG["apk_file_id"]:
                            BOT_CONFIG["apk_file_id"] = sent["result"]["document"]["file_id"]
                            save_db(sync_cloud=True)
                        continue

                    # MASTER BOT PRIVATE START:
                    if not is_personal and is_private:
                        existing = await ensure_user_existing_personal_bot(uid, notify_if_deleted=True)
                        if existing:
                            await send_master_reward_card(
                                chat_id,
                                first_name,
                                existing["username"],
                                user_msg_id_to_delete=msg_id,
                            )
                            continue

                        await send_main_media_reply(token, bot_id, bot_username, msg, is_personal=False, owner_id=0)
                        if arg == "unlock":
                            await send_managed_bot_prompt(token, chat_id, first_name, skip_existing_check=True)
                        continue

                    # PERSONAL BOT PRIVATE START (Owner Only):
                    if is_personal and is_private and uid == owner_id:
                        USER_PAYMENT_FLOW.pop(str(chat_id), None)
                        await clear_previous_private_msgs(token, bot_id, chat_id, user_msg_id=msg_id)
                        await ensure_persistent_personal_bottom_menu(token, bot_id, uid, force_refresh=True)
                        await send_main_media_reply(
                            token,
                            bot_id,
                            bot_username,
                            msg,
                            is_personal=True,
                            owner_id=owner_id,
                        )
                        # Preserve any accumulated free_quota from previous sessions / cloud backup!
                        st = get_user_state(uid)
                        if not st.get("has_reward"):
                            st["has_reward"] = True
                            st["free_unlocked"] = True
                            st["free_quota"] = BOT_CONFIG["free_video_limit"]
                            save_db(sync_cloud=True)
                        continue

                # In Master Bot private chat, if user already has a personal bot, show ONLY clean Reward Card
                if not is_personal and is_private:
                    existing = await ensure_user_existing_personal_bot(uid, notify_if_deleted=True)
                    if existing:
                        await send_master_reward_card(
                            chat_id,
                            first_name,
                            existing["username"],
                            user_msg_id_to_delete=msg_id,
                        )
                        continue

                # Default: Reply with Main Media + Buttons
                await send_main_media_reply(
                    token,
                    bot_id,
                    bot_username,
                    msg,
                    is_personal=is_personal,
                    owner_id=owner_id,
                )

        except Exception as loop_err:
            logger.error("Polling error on @%s: %s", bot_username, loop_err)
            await asyncio.sleep(2)


# =========================================================
# MAIN ENTRYPOINT
# =========================================================
async def async_main():
    load_db()
    await restore_state_from_storage_channel()
    asyncio.create_task(subscription_expiry_watchdog())

    for uid_str, bots in list(USER_BOTS.items()):
        for b in bots:
            if b.get("token") and b["token"] != BOT_CONFIG["master_token"]:
                asyncio.create_task(
                    bot_polling_worker(
                        b["token"],
                        owner_id=int(uid_str),
                        bot_username=b["username"],
                        is_personal=True,
                        drop_old=False,
                    )
                )

    await bot_polling_worker(BOT_CONFIG["master_token"], owner_id=ADMIN_ID, is_personal=False, drop_old=True)


if __name__ == "__main__":
    threading.Thread(target=run_web, daemon=True).start()
    print("==========================================================")
    print("RAW MULTI-BOT + CUMULATIVE QUOTA & CLOUD BACKUP STARTED")
    print("==========================================================")
    asyncio.run(async_main())
