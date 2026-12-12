import asyncio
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
    "storage_channel_id": "-1006008169219",
    "caption_text": (
        "Hello {mention} 👋\n\n"
        "Manipur New Local Special Free — Loi yengba yarabne, apamba khudingmak ywrabne ✅ 🎉\n\n"
        "👇 <b>Tap the buttons below to watch, unlock, or install:</b>"
    ),
    "image_url": "https://i.ibb.co/j9p0TG0Z/IMG-20260616-200109-211.jpg",
    "video_url": "https://collectionstorage-collection-streamer.hf.space/153/video-2026-04-04_08-34-57.mp4?hash=bd3beb",
    "btn1_name": "🌐 iOS WebApp",
    "btn1_url": "https://manipurikhudolcom.blogspot.com",
    "btn2_name": "📲 Android App",
    "apk_url": "https://github.com/abikaabhi3-sketch/NingthibiLeikol.App/releases/download/V3.2/NingthibiLeikol.apk",
    "apk_file_id": None,
    "btn3_name": "🔓 Share & Unlock",
    "unlock_url": "https://t.me/+4ZhQCMSJ2jNlOTg1",
    "free_video_limit": 5,
    "premium_video_limit": 5,
}

# =========================================================
# IN-MEMORY + PERSISTENT DATABASE
# =========================================================
MAX_CACHE_SIZE = 5000

FREE_VIDEOS = []     # [{"file_id": str, "channel_msg_id": int|None, "caption": str, "bot_file_ids": {bot_id: file_id}}]
PREMIUM_VIDEOS = []  # [{"file_id": str, "channel_msg_id": int|None, "caption": str, "bot_file_ids": {bot_id: file_id}}]
USER_BOTS = {}       # {str(owner_user_id): [{"bot_id": int, "token": str, "username": str, "name": str, "mode": str}]}
USER_STATES = {}     # {str(owner_user_id): {...}}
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
COOLDOWN_SECONDS = 1

logging.basicConfig(
    format="%(asctime)s - %(levelname)s - %(message)s",
    level=logging.INFO,
)
logger = logging.getLogger("MultiBotEngine")


def save_db():
    try:
        data = {
            "config": BOT_CONFIG,
            "free_videos": FREE_VIDEOS,
            "premium_videos": PREMIUM_VIDEOS,
            "user_bots": USER_BOTS,
            "user_states": USER_STATES,
        }
        with open(DB_FILE, "w", encoding="utf-8") as f:
            json.dump(data, f)
    except Exception as e:
        logger.debug("DB save skipped: %s", e)


def load_db():
    global FREE_VIDEOS, PREMIUM_VIDEOS, USER_BOTS, USER_STATES
    if not os.path.exists(DB_FILE):
        return
    try:
        with open(DB_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        if "config" in data:
            saved_cfg = data["config"]
            saved_cfg["master_token"] = MASTER_TOKEN
            BOT_CONFIG.update(saved_cfg)
        FREE_VIDEOS = data.get("free_videos", [])
        PREMIUM_VIDEOS = data.get("premium_videos", [])
        USER_BOTS = data.get("user_bots", {})
        USER_STATES = data.get("user_states", {})
    except Exception as e:
        logger.debug("DB load skipped: %s", e)


def cleanup_memory():
    for store in (media_toggle, user_cooldown, GROUP_LAST_MSG, PRIVATE_BOT_MSGS):
        if len(store) > MAX_CACHE_SIZE:
            store.clear()


def get_user_state(user_id: int) -> dict:
    uid_str = str(user_id)
    if uid_str not in USER_STATES:
        USER_STATES[uid_str] = {
            "has_reward": False,
            "free_unlocked": False,
            "free_quota": 0,
            "free_idx": 0,
            "premium_unlocked": False,
            "premium_quota": 0,
            "premium_idx": 0,
            "pending_premium_bot": False,
            "active_personal_bot_id": 0,
            "active_personal_username": "",
            "active_personal_token": "",
        }
    return USER_STATES[uid_str]


def generate_suggested_bot_identity(first_name: str, is_premium: bool = False):
    clean_base = re.sub(r"[^a-zA-Z0-9]", "", (first_name or "user")).lower()[:10]
    if not clean_base or not clean_base[0].isalpha():
        clean_base = "user" + clean_base
    rand_digits = random.randint(10000000, 99999999)
    tag = "vip" if is_premium else ""
    username = f"{clean_base}{tag}{rand_digits}bot"
    safe_name = first_name if (first_name and first_name.strip() not in (".", "")) else "VIP"
    display_name = f"{safe_name} {'Premium' if is_premium else 'Special'}"
    return display_name, username


# =========================================================
# DIRECT TELEGRAM BOT API ENGINE (JSON + IN-MEMORY STREAM RELAY)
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
) -> dict:
    """
    Streams the video in RAM from Master Bot's Telegram file URL and uploads it directly
    through the User's Personal Bot token (0 bytes written to Render disk!).
    This guarantees videos ALWAYS appear inside the User's Personal Bot chat, NEVER Master Bot!
    """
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
            "reply_markup": json.dumps(reply_markup),
        }
        for k, v in fields.items():
            body_parts.append(f"--{boundary}\r\n".encode("utf-8"))
            body_parts.append(f'Content-Disposition: form-data; name="{k}"\r\n\r\n'.encode("utf-8"))
            body_parts.append(f"{v}\r\n".encode("utf-8"))

        body_parts.append(f"--{boundary}\r\n".encode("utf-8"))
        body_parts.append(
            b'Content-Disposition: form-data; name="video"; filename="reward_video.mp4"\r\n'
            b"Content-Type: video/mp4\r\n\r\n"
        )
        body_parts.append(video_bytes)
        body_parts.append(f"\r\n--{boundary}--\r\n".encode("utf-8"))

        multipart_body = b"".join(body_parts)
        req = urllib.request.Request(
            f"https://api.telegram.org/bot{personal_token}/sendVideo",
            data=multipart_body,
            headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=60) as up_resp:
            return json.loads(up_resp.read().decode("utf-8"))
    except Exception as err:
        logger.error("RAM stream relay failed: %s", err)
        return {"ok": False, "description": str(err)}


def is_token_revoked_or_deleted(api_res: dict) -> bool:
    if api_res.get("ok"):
        return False
    code = api_res.get("error_code") or api_res.get("http_status")
    desc = (api_res.get("description") or "").lower()
    if code in (401, 404):
        return True
    if "unauthorized" in desc or "not found" in desc:
        return True
    return False


async def backup_user_bot_to_channel(owner_id: int, bot_record: dict):
    ch_id = BOT_CONFIG.get("storage_channel_id")
    if not ch_id:
        return
    try:
        backup_payload = json.dumps({"owner_id": owner_id, "bot": bot_record})
        await tg_async(
            BOT_CONFIG["master_token"],
            "sendMessage",
            {
                "chat_id": int(ch_id),
                "text": f"#BOT_BACKUP\n<code>{backup_payload}</code>",
                "parse_mode": "HTML",
                "disable_notification": True,
            },
        )
    except Exception as e:
        logger.debug("Channel backup skipped: %s", e)


# =========================================================
# SINGLE-BOT PER GROUP COORDINATOR & CLEANUP HELPERS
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
    old_ids = PRIVATE_BOT_MSGS.pop(key, [])
    for mid in old_ids:
        await tg_async(token, "deleteMessage", {"chat_id": chat_id, "message_id": mid})


# =========================================================
# REAL-TIME PERSONAL BOT LIFECYCLE & DELETION WATCHDOG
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
        for cid in list(GROUP_BOT_MEMBERS.keys()):
            unregister_bot_from_group(cid, deleted_bot_id)

    st = get_user_state(owner_id)
    if st.get("active_personal_token") == deleted_token or not USER_BOTS.get(uid_str):
        st["has_reward"] = False
        st["free_unlocked"] = False
        st["free_quota"] = 0
        st["premium_unlocked"] = False
        st["premium_quota"] = 0
        st["pending_premium_bot"] = False
        st["active_personal_bot_id"] = 0
        st["active_personal_username"] = ""
        st["active_personal_token"] = ""

    save_db()
    logger.info("REALTIME CLEANUP: Personal Bot @%s deleted by user %s -> Rewards LOCKED.", deleted_username, owner_id)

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
        await send_managed_bot_prompt(BOT_CONFIG["master_token"], owner_id, "Friend", is_premium=False, skip_existing_check=True)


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
                    is_premium_bot=(latest.get("mode") == "premium"),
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
            rec = {"bot_id": b_id, "token": token, "username": b_user, "name": b_name, "mode": "free"}
            USER_BOTS[uid_str] = [rec]
            st["has_reward"] = True
            st["active_personal_bot_id"] = b_id
            st["active_personal_username"] = b_user
            st["active_personal_token"] = token
            save_db()

            asyncio.create_task(
                bot_polling_worker(
                    token,
                    owner_id=user_id,
                    bot_username=b_user,
                    is_personal=True,
                    is_premium_bot=False,
                    drop_old=False,
                )
            )
            return rec
        else:
            st["has_reward"] = False
            st["active_personal_bot_id"] = 0
            st["active_personal_username"] = ""
            st["active_personal_token"] = ""
            save_db()

    return None


async def send_managed_bot_prompt(
    token: str,
    chat_id: int,
    user_first_name: str,
    is_premium: bool = False,
    skip_existing_check: bool = False,
):
    if not skip_existing_check:
        existing = await ensure_user_existing_personal_bot(chat_id, notify_if_deleted=False)
        if existing:
            await send_master_reward_card(
                chat_id,
                user_first_name,
                existing["username"],
                is_premium_mode=is_premium,
            )
            return

    display_name, suggested_username = generate_suggested_bot_identity(user_first_name, is_premium=is_premium)
    req_id = random.randint(100000, 999999999)

    btn_label = (
        "💞 Create Personal Bot & Unlock Premium"
        if is_premium
        else "🤖 Create Personal Bot & Unlock"
    )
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
            save_db()

    return jsonify({"ok": res.get("ok", False)})


def run_web():
    port = int(os.environ.get("PORT", 8080))
    web_app.run(host="0.0.0.0", port=port)


# =========================================================
# BUTTON, KEYBOARD & REWARD MESSAGE BUILDERS
# =========================================================
def get_installer_url(user_id: int = 0, bot_username: str = "") -> str:
    b_user = bot_username or MASTER_BOT_USERNAME
    if RENDER_APP_URL:
        return f"{RENDER_APP_URL}/install?uid={user_id}&bot={b_user}"
    return BOT_CONFIG["apk_url"]


def build_main_keyboard(bot_username: str, is_private: bool = True, user_id: int = 0, is_personal: bool = False) -> dict:
    installer_url = get_installer_url(user_id, bot_username)

    if is_private:
        btn1 = {"text": BOT_CONFIG["btn1_name"], "web_app": {"url": BOT_CONFIG["btn1_url"]}}
        btn2 = {"text": BOT_CONFIG["btn2_name"], "web_app": {"url": installer_url}}
    else:
        btn1 = {"text": BOT_CONFIG["btn1_name"], "url": BOT_CONFIG["btn1_url"]}
        btn2 = {"text": BOT_CONFIG["btn2_name"], "url": installer_url}

    if not is_private:
        btn3 = {"text": BOT_CONFIG["btn3_name"], "url": f"https://t.me/{MASTER_BOT_USERNAME}?start=unlock"}
    elif is_personal:
        btn3 = {"text": BOT_CONFIG["btn3_name"], "url": f"https://t.me/{bot_username}?startgroup=unlock"}
    else:
        btn3 = {"text": BOT_CONFIG["btn3_name"], "callback_data": "trigger_create_bot"}

    return {"inline_keyboard": [[btn1, btn2], [btn3]]}


def build_video_reward_keyboard(user_id: int, bot_username: str) -> dict:
    """
    Attached to EVERY reward video sent inside the user's Personal Bot:
      - Row 1: [🌐 iOS WebApp] (https://manipurikhudolcom.blogspot.com) | [📲 Android App] (App Installer)
      - Row 2: [➕ Unlock More] (Add Personal Bot to Group)
    """
    installer_url = get_installer_url(user_id, bot_username)
    add_group_url = f"https://t.me/{bot_username}?startgroup=unlock"
    return {
        "inline_keyboard": [
            [
                {"text": "🌐 iOS WebApp", "web_app": {"url": "https://manipurikhudolcom.blogspot.com"}},
                {"text": "📲 Android App", "web_app": {"url": installer_url}},
            ],
            [
                {"text": "➕ Unlock More", "url": add_group_url},
            ],
        ]
    }


def build_free_unlock_keyboard(user_id: int, bot_username: str, is_private: bool = True) -> dict:
    installer_url = get_installer_url(user_id, bot_username)
    dl_btn = (
        {"text": "📲 Download App", "web_app": {"url": installer_url}}
        if is_private
        else {"text": "📲 Download App", "url": installer_url}
    )
    add_grp_url = f"https://t.me/{bot_username}?startgroup=premium"
    return {
        "inline_keyboard": [
            [{"text": "🔓 Join Unlock", "url": BOT_CONFIG["unlock_url"]}],
            [dl_btn, {"text": "💞 Unlock Premium", "url": add_grp_url}],
        ]
    }


def build_premium_unlock_keyboard(user_id: int, bot_username: str, is_private: bool = True) -> dict:
    installer_url = get_installer_url(user_id, bot_username)
    dl_btn = (
        {"text": "📲 Download App", "web_app": {"url": installer_url}}
        if is_private
        else {"text": "📲 Download App", "url": installer_url}
    )
    return {
        "inline_keyboard": [
            [{"text": "🔓 Join Unlock", "url": BOT_CONFIG["unlock_url"]}],
            [dl_btn],
        ]
    }


def build_master_post_creation_bottom_keyboard() -> dict:
    return {
        "keyboard": [
            [
                {"text": "🔓 Unlock Access"},
                {"text": "➕ Unlock More"},
            ]
        ],
        "resize_keyboard": True,
        "is_persistent": True,
    }


async def send_master_reward_card(
    chat_id: int,
    first_name: str,
    p_username: str,
    is_premium_mode: bool = False,
    user_msg_id_to_delete: int = 0,
):
    await clear_previous_private_msgs(
        BOT_CONFIG["master_token"],
        MASTER_BOT_ID,
        chat_id,
        user_msg_id=user_msg_id_to_delete,
    )

    start_param = "premium_ready" if is_premium_mode else "unlocked"
    personal_bot_url = f"https://t.me/{p_username}?start={start_param}"
    add_group_url = f"https://t.me/{p_username}?startgroup=unlock"
    join_unlock_url = BOT_CONFIG["unlock_url"]
    vid_count = BOT_CONFIG["premium_video_limit" if is_premium_mode else "free_video_limit"]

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

    r2 = await tg_async(
        BOT_CONFIG["master_token"],
        "sendMessage",
        {
            "chat_id": chat_id,
            "text": "⚡",
            "reply_markup": build_master_post_creation_bottom_keyboard(),
        },
    )
    if r2.get("ok"):
        await tg_async(
            BOT_CONFIG["master_token"],
            "deleteMessage",
            {"chat_id": chat_id, "message_id": r2["result"]["message_id"]},
        )


# =========================================================
# PERSONAL-BOT ONLY VIDEO REWARD DELIVERY ENGINE
# =========================================================
async def deliver_reward_videos(personal_token: str, user_id: int, bot_username: str, tier: str = "free"):
    """
    Delivers reward videos EXCLUSIVELY through the User's Personal Bot (`personal_token`),
    NEVER through Master Bot! Attaches the 'Watch unlimited videos in one place' message
    and 3 buttons ([🌐 iOS WebApp] [📲 Android App] / [➕ Unlock More]) to EVERY video.
    """
    state = get_user_state(user_id)
    pool = FREE_VIDEOS if tier == "free" else PREMIUM_VIDEOS
    quota_key = "free_quota" if tier == "free" else "premium_quota"
    idx_key = "free_idx" if tier == "free" else "premium_idx"
    unlocked_key = "free_unlocked" if tier == "free" else "premium_unlocked"

    if not pool:
        await tg_async(
            personal_token,
            "sendMessage",
            {
                "chat_id": user_id,
                "text": (
                    f"🎬 <b>{tier.upper()} Reward Unlocked!</b>\n"
                    "<i>(Videos will appear here as soon as Admin uploads them to the pool.)</i>"
                ),
                "parse_mode": "HTML",
            },
        )
        return

    quota = state[quota_key]
    if quota <= 0:
        state[unlocked_key] = False
        save_db()
        relock_url = f"https://t.me/{bot_username}?startgroup=unlock"
        await tg_async(
            personal_token,
            "sendMessage",
            {
                "chat_id": user_id,
                "text": (
                    f"🔒 <b>{tier.title()} Video Limit Reached!</b>\n\n"
                    f"You watched your batch of <b>{BOT_CONFIG[tier + '_video_limit']}</b> videos.\n"
                    "👉 <b>Add your bot to another group</b> to unlock the next batch automatically!"
                ),
                "parse_mode": "HTML",
                "reply_markup": {
                    "inline_keyboard": [[{"text": "➕ Unlock More", "url": relock_url}]]
                },
            },
        )
        return

    video_kb = build_video_reward_keyboard(user_id, bot_username)
    sent_count = 0

    while state[quota_key] > 0 and pool:
        vid_item = pool[state[idx_key] % len(pool)]
        state[idx_key] += 1
        state[quota_key] -= 1
        sent_count += 1

        custom_cap = (vid_item.get("caption") or "").strip()
        video_caption = (
            f"{custom_cap}\n\n" if custom_cap else ""
        ) + (
            f"🎬 <b>{tier.title()} Reward Video #{sent_count}</b>\n\n"
            "✨ <b>Watch unlimited videos in one place!</b>\n"
            "👇 <i>Tap iOS WebApp or Android App below to watch full collection:</i>"
        )

        # 1. Check if this Personal Bot already has its own cached Telegram file_id for this video
        bot_cache = vid_item.setdefault("bot_file_ids", {})
        cached_p_file_id = bot_cache.get(bot_username)

        if cached_p_file_id:
            res = await tg_async(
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
            if res.get("ok"):
                await asyncio.sleep(0.35)
                continue

        # 2. Stream via RAM from Master Bot file_id and upload directly via Personal Bot token!
        # (Never falls back to sending in Master Bot chat!)
        relay_res = await asyncio.to_thread(
            relay_video_via_personal_bot_sync,
            BOT_CONFIG["master_token"],
            personal_token,
            vid_item["file_id"],
            user_id,
            video_caption,
            video_kb,
        )
        if relay_res.get("ok"):
            new_p_file_id = relay_res.get("result", {}).get("video", {}).get("file_id")
            if new_p_file_id:
                bot_cache[bot_username] = new_p_file_id
                save_db()
        else:
            logger.warning("Could not deliver video #%s via @%s: %s", sent_count, bot_username, relay_res)

        await asyncio.sleep(0.35)

    state[unlocked_key] = False
    save_db()
    relock_url = f"https://t.me/{bot_username}?startgroup=unlock"
    await tg_async(
        personal_token,
        "sendMessage",
        {
            "chat_id": user_id,
            "text": (
                f"✅ <b>Delivered {sent_count} {tier.title()} Videos!</b>\n"
                "🔒 <i>Videos are now re-locked. Add your bot to another group to unlock more!</i>"
            ),
            "parse_mode": "HTML",
            "reply_markup": {
                "inline_keyboard": [[{"text": "➕ Unlock More", "url": relock_url}]]
            },
        },
    )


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
                st["premium_unlocked"] = False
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
        save_db()


def get_admin_panel():
    status_icon = "🟢 ON (Active)" if BOT_CONFIG["bot_active"] else "🔴 OFF (Paused)"
    toggle_label = "🔴 Turn Bot OFF" if BOT_CONFIG["bot_active"] else "🟢 Turn Bot ON"
    total_user_bots = sum(len(v) for v in USER_BOTS.values())

    text = (
        "🛠 <b>MASTER ADMIN CONTROL PANEL</b>\n"
        f"👤 <b>Admin ID:</b> <code>{ADMIN_ID}</code>\n"
        f"📡 <b>Bot Status:</b> {status_icon}\n"
        f"🤖 <b>Active User Personal Bots:</b> <code>{total_user_bots}</code>\n"
        f"🎬 <b>Free Videos Pool:</b> <code>{len(FREE_VIDEOS)}</code> (Batch: <code>{BOT_CONFIG['free_video_limit']}</code>)\n"
        f"💞 <b>Premium Videos Pool:</b> <code>{len(PREMIUM_VIDEOS)}</code> (Batch: <code>{BOT_CONFIG['premium_video_limit']}</code>)\n\n"
        "👇 <b>Tap any button below to view current value & edit:</b>"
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
                {"text": "🎬 Upload Free Videos", "callback_data": "adm:upload_free"},
                {"text": "💞 Upload Premium Videos", "callback_data": "adm:upload_premium"},
            ],
            [
                {"text": "🔢 Video Batch Limit (5/10)", "callback_data": "adm:edit_limits"},
                {"text": "📢 Storage Channel ID", "callback_data": "adm:edit_channel"},
            ],
            [
                {"text": f"🤖 Users Bot List & Tokens ({total_user_bots})", "callback_data": "adm:user_bots"},
                {"text": "➕ Restore Personal Bot", "callback_data": "adm:add_pbot"},
            ],
            [{"text": "❌ Close Panel", "callback_data": "adm:close"}],
        ]
    }
    return text, keyboard


async def handle_admin_callback(token: str, chat_id: int, message_id: int, cb_id: str, data: str):
    action = data.split(":")[1]
    back_kb = {"inline_keyboard": [[{"text": "🔙 Back to Admin Panel", "callback_data": "adm:back"}]]}

    if action == "toggle_bot":
        BOT_CONFIG["bot_active"] = not BOT_CONFIG["bot_active"]
        save_db()
        await tg_async(token, "answerCallbackQuery", {"callback_query_id": cb_id, "text": f"Bot is now {'ON 🟢' if BOT_CONFIG['bot_active'] else 'OFF 🔴'}"})
        text, kb = get_admin_panel()
        await tg_async(token, "editMessageText", {"chat_id": chat_id, "message_id": message_id, "text": text, "parse_mode": "HTML", "reply_markup": kb})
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
            for b in bots:
                count += 1
                lines.append(
                    f"<b>{count}. User ID:</b> <code>{uid}</code>\n"
                    f"   • <b>Bot:</b> @{b['username']} ({b.get('mode', 'free').upper()})\n"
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
        "edit_apk": f"📦 <b>CURRENT APK URL:</b>\n<code>{BOT_CONFIG['apk_url']}</code>\n\n✍️ <b>Send new APK URL OR send/forward your .apk file directly:</b>",
        "edit_btn1": f"🔘 <b>CURRENT BUTTON 1:</b>\n<code>{BOT_CONFIG['btn1_name']} | {BOT_CONFIG['btn1_url']}</code>\n\n✍️ <b>Send new Name | URL:</b>",
        "edit_btn2": f"🔘 <b>CURRENT BUTTON 2:</b>\n<code>{BOT_CONFIG['btn2_name']}</code>\n\n✍️ <b>Send new Button 2 Name:</b>",
        "edit_btn3": f"🔘 <b>CURRENT BUTTON 3:</b>\n<code>{BOT_CONFIG['btn3_name']} | {BOT_CONFIG['unlock_url']}</code>\n\n✍️ <b>Send new Name | URL:</b>",
        "edit_token": f"🔑 <b>CURRENT MASTER TOKEN:</b>\n<code>{BOT_CONFIG['master_token']}</code>\n\n✍️ <b>Send new Master Bot Token:</b>",
        "upload_free": f"🎬 <b>FREE REWARD VIDEOS POOL (Current: {len(FREE_VIDEOS)})</b>\n\n📤 <b>Send or forward videos now!</b> (Send <code>clear</code> to reset)",
        "upload_premium": f"💞 <b>PREMIUM REWARD VIDEOS POOL (Current: {len(PREMIUM_VIDEOS)})</b>\n\n📤 <b>Send or forward videos now!</b> (Send <code>clear</code> to reset)",
        "edit_limits": f"🔢 <b>CURRENT BATCH LIMITS:</b>\nFree: <code>{BOT_CONFIG['free_video_limit']}</code> | Premium: <code>{BOT_CONFIG['premium_video_limit']}</code>\n\n✍️ <b>Send new limits as <code>Free | Premium</code> (e.g. <code>5 | 10</code>):</b>",
        "edit_channel": f"📢 <b>CURRENT STORAGE CHANNEL ID:</b>\n<code>{BOT_CONFIG['storage_channel_id'] or 'Not Set'}</code>\n\n✍️ <b>Send Private Channel ID (e.g. <code>-1006008169219</code>):</b>",
        "add_pbot": "➕ <b>RESTORE / START A PERSONAL BOT TOKEN:</b>\n\n✍️ <b>Send the Personal Bot Token (e.g. <code>123456:ABC...</code>) to activate it live:</b>",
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


async def process_admin_message(token: str, msg: dict) -> bool:
    sender = msg.get("from", {})
    if sender.get("id") != ADMIN_ID:
        return False

    chat_id = msg["chat"]["id"]
    is_private = msg["chat"].get("type") == "private"
    text_in = (msg.get("text") or "").strip()
    pending = admin_pending_action.get(ADMIN_ID)
    back_kb = {"inline_keyboard": [[{"text": "🔙 Back to Admin Panel", "callback_data": "adm:back"}]]}

    if text_in.startswith("/admin") and is_private:
        admin_pending_action.pop(ADMIN_ID, None)
        await prune_deleted_user_bots()
        t, kb = get_admin_panel()
        await tg_async(token, "sendMessage", {"chat_id": chat_id, "text": t, "parse_mode": "HTML", "reply_markup": kb})
        return True

    doc = msg.get("document")
    if doc and is_private:
        fname = (doc.get("file_name") or "").lower()
        if fname.endswith(".apk") or pending == "edit_apk":
            BOT_CONFIG["apk_file_id"] = doc["file_id"]
            save_db()
            admin_pending_action.pop(ADMIN_ID, None)
            t, kb = get_admin_panel()
            await tg_async(token, "sendMessage", {"chat_id": chat_id, "text": f"✅ <b>APK Updated!</b> (<code>{doc.get('file_name')}</code>)\n\n" + t, "parse_mode": "HTML", "reply_markup": kb})
            return True

    vid = msg.get("video")
    if vid and pending in ("upload_free", "upload_premium"):
        channel_msg_id = None
        if BOT_CONFIG["storage_channel_id"]:
            copied = await tg_async(
                token,
                "copyMessage",
                {
                    "chat_id": int(BOT_CONFIG["storage_channel_id"]),
                    "from_chat_id": chat_id,
                    "message_id": msg["message_id"],
                },
            )
            if copied.get("ok"):
                channel_msg_id = copied["result"]["message_id"]

        entry = {
            "file_id": vid["file_id"],
            "channel_msg_id": channel_msg_id,
            "caption": msg.get("caption") or "",
            "bot_file_ids": {},
        }
        if pending == "upload_free":
            FREE_VIDEOS.append(entry)
            total, label = len(FREE_VIDEOS), "Free Reward"
        else:
            PREMIUM_VIDEOS.append(entry)
            total, label = len(PREMIUM_VIDEOS), "Premium"

        save_db()
        await tg_async(
            token,
            "sendMessage",
            {
                "chat_id": chat_id,
                "text": f"✅ <b>Added to {label} Videos!</b> (Total: <code>{total}</code>)\nSend more videos or tap Back.",
                "parse_mode": "HTML",
                "reply_markup": back_kb,
            },
        )
        return True

    if not pending or not text_in:
        return False

    if pending in ("upload_free", "upload_premium") and text_in.lower() == "clear":
        if pending == "upload_free":
            FREE_VIDEOS.clear()
        else:
            PREMIUM_VIDEOS.clear()
        save_db()
        await tg_async(token, "sendMessage", {"chat_id": chat_id, "text": "🗑 <b>Video pool cleared!</b>", "parse_mode": "HTML", "reply_markup": back_kb})
        return True

    if pending == "edit_caption":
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
        BOT_CONFIG["premium_video_limit"] = max(1, p_lim)
    elif pending == "edit_channel":
        BOT_CONFIG["storage_channel_id"] = text_in
    elif pending == "add_pbot":
        if text_in == BOT_CONFIG["master_token"]:
            await tg_async(token, "sendMessage", {"chat_id": chat_id, "text": "⚠️ That is the Master Bot token! Please enter a Personal Bot token.", "reply_markup": back_kb})
            return True
        me_res = await tg_async(text_in, "getMe")
        if me_res.get("ok"):
            b_user = me_res["result"]["username"]
            b_name = me_res["result"]["first_name"]
            b_id = me_res["result"]["id"]
            rec = {"bot_id": b_id, "token": text_in, "username": b_user, "name": b_name, "mode": "free"}
            USER_BOTS.setdefault(str(ADMIN_ID), []).append(rec)
            st = get_user_state(ADMIN_ID)
            st["has_reward"] = True
            st["active_personal_bot_id"] = b_id
            st["active_personal_username"] = b_user
            st["active_personal_token"] = text_in
            save_db()
            await backup_user_bot_to_channel(ADMIN_ID, rec)
            asyncio.create_task(bot_polling_worker(text_in, ADMIN_ID, b_user, is_personal=True, drop_old=False))
        else:
            await tg_async(token, "sendMessage", {"chat_id": chat_id, "text": "❌ Invalid or Deleted Bot Token!", "reply_markup": back_kb})
            return True
    elif pending == "edit_token":
        BOT_CONFIG["master_token"] = text_in
        save_db()
        admin_pending_action.pop(ADMIN_ID, None)
        await tg_async(token, "sendMessage", {"chat_id": chat_id, "text": "🔑 <b>Token Updated! Restarting...</b>", "parse_mode": "HTML"})
        os.environ["BOT_TOKEN"] = text_in
        os._exit(0)

    save_db()
    admin_pending_action.pop(ADMIN_ID, None)
    t, kb = get_admin_panel()
    await tg_async(token, "sendMessage", {"chat_id": chat_id, "text": "✅ <b>Updated Live!</b>\n\n" + t, "parse_mode": "HTML", "reply_markup": kb})
    return True


# =========================================================
# CORE REPLY ENGINE (SINGLE-BOT GROUP LOCK + AUTO-DELETE OLD)
# =========================================================
async def send_main_media_reply(token: str, bot_id: int, bot_username: str, msg: dict, is_personal: bool = False):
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
    kb = build_main_keyboard(bot_username, is_private=is_private, user_id=user_id, is_personal=is_personal)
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
    logger.info("NEW MANAGED BOT CREATED: @%s (bot_id=%s) by user_id=%s", new_bot_username, new_bot_id, user_id)

    new_token, verified_info = await fetch_managed_bot_token_by_bot_id(BOT_CONFIG["master_token"], new_bot_id)
    if not new_token:
        logger.error("Failed to fetch token for @%s (bot_id=%s)", new_bot_username, new_bot_id)
        return

    actual_username = verified_info.get("username") or new_bot_username
    st = get_user_state(user_id)
    is_premium_creation = st["pending_premium_bot"]
    mode = "premium" if is_premium_creation else "free"

    bot_rec = {
        "bot_id": new_bot_id,
        "token": new_token,
        "username": actual_username,
        "name": new_bot_name,
        "mode": mode,
    }
    USER_BOTS[str(user_id)] = [bot_rec]
    st["has_reward"] = True
    st["active_personal_bot_id"] = new_bot_id
    st["active_personal_username"] = actual_username
    st["active_personal_token"] = new_token
    save_db()

    await backup_user_bot_to_channel(user_id, bot_rec)

    asyncio.create_task(
        bot_polling_worker(
            new_token,
            owner_id=user_id,
            bot_username=actual_username,
            is_personal=True,
            is_premium_bot=is_premium_creation,
            drop_old=False,
        )
    )

    await send_master_reward_card(user_id, first_name, actual_username, is_premium_mode=is_premium_creation)


# =========================================================
# UNIVERSAL POLLING WORKER FOR MASTER & EACH PERSONAL BOT
# =========================================================
async def bot_polling_worker(
    token: str,
    owner_id: int,
    bot_username: str = "",
    is_personal: bool = False,
    is_premium_bot: bool = False,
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
        logger.error("Invalid token for polling worker: %s", me_res)
        RUNNING_TOKENS.discard(token)
        return

    bot_id = me_res["result"]["id"]
    bot_username = me_res["result"]["username"]
    if not is_personal:
        global MASTER_BOT_ID, MASTER_BOT_USERNAME
        MASTER_BOT_ID = bot_id
        MASTER_BOT_USERNAME = bot_username

    await tg_async(token, "deleteWebhook", {"drop_pending_updates": drop_old})
    logger.info("LIVE POLLING ACTIVE -> @%s (ID=%s, Personal=%s)", bot_username, bot_id, is_personal)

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

                    await tg_async(token, "answerCallbackQuery", {"callback_query_id": cb_id})

                    if cb_data == "trigger_create_bot" and uid:
                        await send_managed_bot_prompt(token, uid, first_name, is_premium=False)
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

                            if is_personal and adder.get("id") != bot_id:
                                adder_id = adder["id"]
                                adder_name = adder.get("first_name", "Friend")
                                st = get_user_state(adder_id)

                                if is_premium_bot or st["pending_premium_bot"]:
                                    st["pending_premium_bot"] = False
                                    st["premium_unlocked"] = True
                                    st["premium_quota"] = BOT_CONFIG["premium_video_limit"]
                                    save_db()
                                    kb = build_premium_unlock_keyboard(adder_id, bot_username, True)
                                    await tg_async(
                                        token,
                                        "sendMessage",
                                        {
                                            "chat_id": adder_id,
                                            "text": (
                                                f"💞 <b>PREMIUM UNLOCKED, {adder_name}!</b>\n\n"
                                                f"🎁 You unlocked <b>{BOT_CONFIG['premium_video_limit']} VIP Premium Videos</b>!\n"
                                                "👇 Sending your exclusive videos now..."
                                            ),
                                            "parse_mode": "HTML",
                                            "reply_markup": kb,
                                        },
                                    )
                                    await deliver_reward_videos(token, adder_id, bot_username, tier="premium")
                                else:
                                    st["free_unlocked"] = True
                                    st["free_quota"] = BOT_CONFIG["free_video_limit"]
                                    save_db()
                                    kb = build_free_unlock_keyboard(adder_id, bot_username, True)
                                    await tg_async(
                                        token,
                                        "sendMessage",
                                        {
                                            "chat_id": adder_id,
                                            "text": (
                                                f"🎉 <b>Congratulations {adder_name}!</b>\n\n"
                                                "✅ Group ta bot add toubirakpagi thagatchari! Nanggi Reward Unlock tourabni.\n"
                                                f"🎬 Sending <b>{BOT_CONFIG['free_video_limit']} Free Reward Videos</b> now..."
                                            ),
                                            "parse_mode": "HTML",
                                            "reply_markup": kb,
                                        },
                                    )
                                    await deliver_reward_videos(token, adder_id, bot_username, tier="free")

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

                # Handle Bottom Bar Buttons in Master Bot Private Chat: [🔓 Unlock Access] & [➕ Unlock More]
                if not is_personal and is_private and text_in in ("🔓 Unlock Access", "➕ Unlock More"):
                    existing = await ensure_user_existing_personal_bot(uid, notify_if_deleted=True)
                    if existing:
                        p_user = existing["username"]
                        st = get_user_state(uid)
                        if text_in == "🔓 Unlock Access":
                            await send_master_reward_card(
                                chat_id,
                                first_name,
                                p_user,
                                is_premium_mode=st.get("premium_unlocked", False),
                                user_msg_id_to_delete=msg_id,
                            )
                        else:
                            await clear_previous_private_msgs(token, bot_id, chat_id, user_msg_id=msg_id)
                            url = f"https://t.me/{p_user}?startgroup=unlock"
                            r_more = await tg_async(
                                token,
                                "sendMessage",
                                {
                                    "chat_id": chat_id,
                                    "text": f"👇 <b>Tap below to add @{p_user} to any group & unlock more reward videos:</b>",
                                    "parse_mode": "HTML",
                                    "reply_markup": {"inline_keyboard": [[{"text": f"➕ Add @{p_user} to Group", "url": url}]]},
                                },
                            )
                            if r_more.get("ok"):
                                await track_private_msg(bot_id, chat_id, r_more["result"]["message_id"])
                    continue

                # Handle /start commands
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
                            save_db()
                        continue

                    # MASTER BOT PRIVATE START:
                    if not is_personal and is_private:
                        existing = await ensure_user_existing_personal_bot(uid, notify_if_deleted=True)
                        if existing:
                            st = get_user_state(uid)
                            await send_master_reward_card(
                                chat_id,
                                first_name,
                                existing["username"],
                                is_premium_mode=st.get("premium_unlocked", False),
                                user_msg_id_to_delete=msg_id,
                            )
                            continue

                        await send_main_media_reply(token, bot_id, bot_username, msg, is_personal=False)
                        if arg == "unlock":
                            await send_managed_bot_prompt(token, chat_id, first_name, is_premium=False, skip_existing_check=True)
                        continue

                    # PERSONAL BOT PRIVATE START:
                    if is_personal and is_private:
                        await send_main_media_reply(token, bot_id, bot_username, msg, is_personal=True)
                        st = get_user_state(uid)

                        if arg == "premium_ready" or is_premium_bot:
                            add_grp_url = f"https://t.me/{bot_username}?startgroup=premium"
                            await tg_async(
                                token,
                                "sendMessage",
                                {
                                    "chat_id": chat_id,
                                    "text": (
                                        f"💞 <b>Welcome to Your Premium Bot @{bot_username}!</b>\n\n"
                                        f"👉 Tap below to add this bot to any group and unlock <b>{BOT_CONFIG['premium_video_limit']} VIP Premium Videos</b>!"
                                    ),
                                    "parse_mode": "HTML",
                                    "reply_markup": {
                                        "inline_keyboard": [
                                            [{"text": "💞 Add Bot to Group & Unlock Premium", "url": add_grp_url}]
                                        ]
                                    },
                                },
                            )
                        else:
                            st["free_unlocked"] = True
                            st["free_quota"] = BOT_CONFIG["free_video_limit"]
                            save_db()
                            kb = build_free_unlock_keyboard(uid, bot_username, True)
                            await tg_async(
                                token,
                                "sendMessage",
                                {
                                    "chat_id": chat_id,
                                    "text": (
                                        f"🎉 <b>Unlocked Successfully, {first_name}!</b>\n\n"
                                        f"✅ Your Personal Bot <b>@{bot_username}</b> is active!\n"
                                        f"🎬 Sending <b>{BOT_CONFIG['free_video_limit']} Reward Videos</b> below..."
                                    ),
                                    "parse_mode": "HTML",
                                    "reply_markup": kb,
                                },
                            )
                            await deliver_reward_videos(token, uid, bot_username, tier="free")
                        continue

                # In Master Bot private chat, if user already has a personal bot, show ONLY clean Reward Card
                if not is_personal and is_private:
                    existing = await ensure_user_existing_personal_bot(uid, notify_if_deleted=True)
                    if existing:
                        st = get_user_state(uid)
                        await send_master_reward_card(
                            chat_id,
                            first_name,
                            existing["username"],
                            is_premium_mode=st.get("premium_unlocked", False),
                            user_msg_id_to_delete=msg_id,
                        )
                        continue

                # Default: Reply with Main Media + Buttons
                await send_main_media_reply(token, bot_id, bot_username, msg, is_personal=is_personal)

        except Exception as loop_err:
            logger.error("Polling error on @%s: %s", bot_username, loop_err)
            await asyncio.sleep(2)


# =========================================================
# MAIN ENTRYPOINT
# =========================================================
async def async_main():
    load_db()

    for uid_str, bots in list(USER_BOTS.items()):
        for b in bots:
            if b.get("token") and b["token"] != BOT_CONFIG["master_token"]:
                asyncio.create_task(
                    bot_polling_worker(
                        b["token"],
                        owner_id=int(uid_str),
                        bot_username=b["username"],
                        is_personal=True,
                        is_premium_bot=(b.get("mode") == "premium"),
                        drop_old=False,
                    )
                )

    await bot_polling_worker(BOT_CONFIG["master_token"], owner_id=ADMIN_ID, is_personal=False, drop_old=True)


if __name__ == "__main__":
    threading.Thread(target=run_web, daemon=True).start()
    print("==================================================")
    print("RAW MULTI-BOT ENGINE + PERSONAL BOT VIDEO STREAM")
    print("==================================================")
    asyncio.run(async_main())
