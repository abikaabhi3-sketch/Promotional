import asyncio
import json
import logging
import os
import random
import re
import threading
import time
import urllib.request
from flask import Flask, jsonify, render_template_string, request
from telegram import (
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    KeyboardButton,
    ReplyKeyboardMarkup,
    ReplyKeyboardRemove,
    Update,
    WebAppInfo,
)
from telegram.constants import ChatMemberStatus, ChatType
from telegram.ext import (
    Application,
    ApplicationBuilder,
    CallbackQueryHandler,
    ChatMemberHandler,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)

# =========================================================
# CORE CONFIGURATION
# =========================================================
MASTER_TOKEN = os.environ.get("BOT_TOKEN", "9139653672:AAE8LJZhzQ-G-LfD6BGe3HM9Ae1ubJRImEA")
ADMIN_ID = 8844973990
RENDER_APP_URL = os.environ.get("RENDER_EXTERNAL_URL", "").rstrip("/")

# =========================================================
# DYNAMIC CONFIGURATION (EDITABLE LIVE VIA /admin)
# =========================================================
BOT_CONFIG = {
    "master_token": MASTER_TOKEN,
    "bot_active": True,
    "storage_channel_id": "",  # Optional: Private channel ID (e.g. -1001234567890) for multi-bot video sharing
    "caption_text": (
        "Hello {mention} 👋\n\n"
        "Manipur New Local Special Free — Loi yengba yarabne, apamba khudingmak ywrabne ✅ 🎉\n\n"
        "👇 <b>Tap the buttons below to watch, unlock, or install:</b>"
    ),
    "image_url": "https://i.ibb.co/j9p0TG0Z/IMG-20260616-200109-211.jpg",
    "video_url": "https://collectionstorage-collection-streamer.hf.space/153/video-2026-04-04_08-34-57.mp4?hash=bd3beb",
    "btn1_name": "🌐 WebApp",
    "btn1_url": "https://manipurikhudolcom.blogspot.com",
    "btn2_name": "📲 Install App",
    "apk_url": "https://github.com/abikaabhi3-sketch/NingthibiLeikol.App/releases/download/V3.2/NingthibiLeikol.apk",
    "apk_file_id": None,
    "btn3_name": "🔓 Share & Unlock",
    "unlock_url": "https://t.me/+4ZhQCMSJ2jNlOTg1",
    "free_video_limit": 5,      # How many Free Reward videos to send before relock
    "premium_video_limit": 5,   # How many Premium videos to send before relock
}

# =========================================================
# BOUNDED IN-MEMORY DATABASE (ZERO DISK STORAGE USED)
# =========================================================
MAX_CACHE_SIZE = 5000

# Media pools stored as list of dicts: {"file_id": str, "channel_msg_id": int | None, "caption": str}
FREE_VIDEOS = []
PREMIUM_VIDEOS = []

# User personal bots: {user_id: [{"token": str, "username": str, "name": str, "mode": "free"|"premium"}]}
USER_BOTS = {}
ACTIVE_BOT_APPS = {}  # {token: Application}
BOT_OWNER_MAP = {}    # {bot_id: owner_user_id}

# User unlock states:
# {user_id: {"free_unlocked": bool, "free_quota": int, "free_idx": int,
#            "premium_unlocked": bool, "premium_quota": int, "premium_idx": int,
#            "pending_premium_bot": bool}}
USER_STATES = {}

last_messages = {}
media_toggle = {}
user_cooldown = {}
admin_pending_action = {}
MASTER_BOT_USERNAME = ""
MAIN_EVENT_LOOP = None
COOLDOWN_SECONDS = 1

# =========================================================
# LOGGING (CONSOLE ONLY - ZERO RENDER DISK USED)
# =========================================================
logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO,
)
logger = logging.getLogger(__name__)


def cleanup_memory():
    for store in (last_messages, media_toggle, user_cooldown):
        if len(store) > MAX_CACHE_SIZE:
            store.clear()


def get_user_state(user_id: int) -> dict:
    if user_id not in USER_STATES:
        USER_STATES[user_id] = {
            "free_unlocked": False,
            "free_quota": 0,
            "free_idx": 0,
            "premium_unlocked": False,
            "premium_quota": 0,
            "premium_idx": 0,
            "pending_premium_bot": False,
        }
    return USER_STATES[user_id]


def reset_user_state(user_id: int):
    USER_STATES[user_id] = {
        "free_unlocked": False,
        "free_quota": 0,
        "free_idx": 0,
        "premium_unlocked": False,
        "premium_quota": 0,
        "premium_idx": 0,
        "pending_premium_bot": False,
    }


def generate_suggested_bot_identity(first_name: str, is_premium: bool = False):
    clean_base = re.sub(r"[^a-zA-Z0-9]", "", (first_name or "user")).lower()[:10]
    if not clean_base or not clean_base[0].isalpha():
        clean_base = "user" + clean_base
    rand_digits = random.randint(10000000, 99999999)
    tag = "vip" if is_premium else ""
    username = f"{clean_base}{tag}{rand_digits}bot"
    display_name = f"{first_name or 'VIP'} {'Premium' if is_premium else 'Special'}"
    return display_name, username


# =========================================================
# RAW TELEGRAM API HELPER (FOR BOT API 9.6 MANAGED BOTS)
# =========================================================
def tg_api_call(token: str, method: str, payload: dict):
    try:
        req = urllib.request.Request(
            f"https://api.telegram.org/bot{token}/{method}",
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=20) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except Exception as err:
        logger.error("TG API %s failed: %s", method, err)
        return {"ok": False, "description": str(err)}


async def send_managed_bot_prompt(token: str, chat_id: int, user_first_name: str, is_premium: bool = False):
    """Sends Telegram Bot API 9.6 KeyboardButtonRequestManagedBot prompt."""
    display_name, suggested_username = generate_suggested_bot_identity(user_first_name, is_premium=is_premium)
    req_id = random.randint(100000, 999999999)

    btn_label = (
        "💞 Create Personal Bot & Unlock Premium"
        if is_premium
        else "🤖 Create Personal Bot & Unlock"
    )
    prompt_text = (
        "💞 <b>Step 1: Create Your Personal Premium Bot</b>\n\n"
        f"👇 Tap <b>'{btn_label}'</b> below and press <b>Create</b> in the pop-up!\n"
        f"✨ Auto-generated Username: <code>@{suggested_username}</code>\n"
        "<i>(Once created, add your personal bot to any group to unlock Premium Videos!)</i>"
        if is_premium
        else
        "🤖 <b>Create Your Personal Bot & Unlock Rewards!</b>\n\n"
        f"👇 Tap <b>'{btn_label}'</b> below and press <b>Create</b> in the pop-up!\n"
        f"✨ Auto-generated Username: <code>@{suggested_username}</code>\n"
        "<i>(Your personal bot will auto-activate and unlock your reward videos immediately!)</i>"
    )

    payload = {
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
    }
    return await asyncio.to_thread(tg_api_call, token, "sendMessage", payload)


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
    return f"Ningthibi Leikol Multi-Bot Engine Active! Managed Bots Running: {len(ACTIVE_BOT_APPS)}"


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

    # Find matching token for the bot the user interacted with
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

    res = tg_api_call(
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

    return jsonify({"ok": res.get("ok", False)})


def run_web():
    port = int(os.environ.get("PORT", 8080))
    web_app.run(host="0.0.0.0", port=port)


# =========================================================
# BUTTON & REWARD MESSAGE BUILDERS
# =========================================================
def get_installer_url(user_id: int = 0, bot_username: str = "") -> str:
    b_user = bot_username or MASTER_BOT_USERNAME
    if RENDER_APP_URL:
        return f"{RENDER_APP_URL}/install?uid={user_id}&bot={b_user}"
    return BOT_CONFIG["apk_url"]


def main_buttons(bot_username: str, is_private: bool = True, user_id: int = 0, is_personal_bot: bool = False):
    installer_url = get_installer_url(user_id, bot_username)

    if is_private:
        btn1 = InlineKeyboardButton(BOT_CONFIG["btn1_name"], web_app=WebAppInfo(url=BOT_CONFIG["btn1_url"]))
        btn2 = InlineKeyboardButton(BOT_CONFIG["btn2_name"], web_app=WebAppInfo(url=installer_url))
    else:
        btn1 = InlineKeyboardButton(BOT_CONFIG["btn1_name"], url=BOT_CONFIG["btn1_url"])
        btn2 = InlineKeyboardButton(BOT_CONFIG["btn2_name"], url=installer_url)

    # In Group -> Share & Unlock redirects straight to Master Bot Private Start (?start=unlock)
    # In Private -> Triggers personal bot creation / group add
    if not is_private:
        unlock_url = f"https://t.me/{MASTER_BOT_USERNAME}?start=unlock"
        btn3 = InlineKeyboardButton(BOT_CONFIG["btn3_name"], url=unlock_url)
    elif is_personal_bot:
        add_grp_url = f"https://t.me/{bot_username}?startgroup=unlock"
        btn3 = InlineKeyboardButton(BOT_CONFIG["btn3_name"], url=add_grp_url)
    else:
        btn3 = InlineKeyboardButton(BOT_CONFIG["btn3_name"], callback_data="trigger_create_bot")

    return InlineKeyboardMarkup([[btn1, btn2], [btn3]])


def get_free_unlock_keyboard(user_id: int, bot_username: str, is_private: bool = True):
    installer_url = get_installer_url(user_id, bot_username)
    dl_btn = (
        InlineKeyboardButton("📲 Download App", web_app=WebAppInfo(url=installer_url))
        if is_private
        else InlineKeyboardButton("📲 Download App", url=installer_url)
    )
    return InlineKeyboardMarkup(
        [
            [InlineKeyboardButton("🔓 Join Unlock", url=BOT_CONFIG["unlock_url"])],
            [dl_btn, InlineKeyboardButton("💞 Unlock Premium", callback_data="unlock_premium_flow")],
        ]
    )


def get_premium_unlock_keyboard(user_id: int, bot_username: str, is_private: bool = True):
    installer_url = get_installer_url(user_id, bot_username)
    dl_btn = (
        InlineKeyboardButton("📲 Download App", web_app=WebAppInfo(url=installer_url))
        if is_private
        else InlineKeyboardButton("📲 Download App", url=installer_url)
    )
    return InlineKeyboardMarkup(
        [
            [InlineKeyboardButton("🔓 Join Unlock", url=BOT_CONFIG["unlock_url"])],
            [dl_btn],
        ]
    )


# =========================================================
# VIDEO REWARD DELIVERY ENGINE (WITH AUTO-RELOCK QUOTA)
# =========================================================
async def deliver_reward_videos(
    token: str,
    user_id: int,
    bot_username: str,
    tier: str = "free",  # "free" or "premium"
):
    state = get_user_state(user_id)
    pool = FREE_VIDEOS if tier == "free" else PREMIUM_VIDEOS
    quota_key = "free_quota" if tier == "free" else "premium_quota"
    idx_key = "free_idx" if tier == "free" else "premium_idx"
    unlocked_key = "free_unlocked" if tier == "free" else "premium_unlocked"

    if not pool:
        await asyncio.to_thread(
            tg_api_call,
            token,
            "sendMessage",
            {
                "chat_id": user_id,
                "text": (
                    f"🎬 <b>{tier.upper()} Reward Unlocked!</b>\n"
                    "<i>(Admin has not uploaded videos to this pool yet. Check back shortly!)</i>"
                ),
                "parse_mode": "HTML",
            },
        )
        return

    quota = state[quota_key]
    if quota <= 0:
        state[unlocked_key] = False
        relock_url = (
            f"https://t.me/{bot_username}?startgroup=premium"
            if tier == "premium"
            else f"https://t.me/{bot_username}?startgroup=unlock"
        )
        await asyncio.to_thread(
            tg_api_call,
            token,
            "sendMessage",
            {
                "chat_id": user_id,
                "text": (
                    f"🔒 <b>{tier.title()} Video Limit Reached!</b>\n\n"
                    f"You have watched your batch of <b>{BOT_CONFIG[tier + '_video_limit']}</b> videos.\n"
                    "👉 <b>Add your bot to another group</b> to unlock the next batch automatically!"
                ),
                "parse_mode": "HTML",
                "reply_markup": {
                    "inline_keyboard": [
                        [{"text": "➕ Share & Unlock Next Batch", "url": relock_url}]
                    ]
                },
            },
        )
        return

    sent_count = 0
    while state[quota_key] > 0 and pool:
        vid_item = pool[state[idx_key] % len(pool)]
        state[idx_key] += 1
        state[quota_key] -= 1
        sent_count += 1

        cap = vid_item.get("caption") or f"🎬 <b>{tier.title()} Special Video #{sent_count}</b>"

        # Method 1: Copy from Storage Channel (works across ALL Personal Bots!)
        if BOT_CONFIG["storage_channel_id"] and vid_item.get("channel_msg_id"):
            res = await asyncio.to_thread(
                tg_api_call,
                token,
                "copyMessage",
                {
                    "chat_id": user_id,
                    "from_chat_id": BOT_CONFIG["storage_channel_id"],
                    "message_id": vid_item["channel_msg_id"],
                    "caption": cap,
                    "parse_mode": "HTML",
                },
            )
            if res.get("ok"):
                await asyncio.sleep(0.4)
                continue

        # Method 2: Fallback via Master Bot file_id
        await asyncio.to_thread(
            tg_api_call,
            BOT_CONFIG["master_token"],
            "sendVideo",
            {
                "chat_id": user_id,
                "video": vid_item["file_id"],
                "caption": cap,
                "parse_mode": "HTML",
            },
        )
        await asyncio.sleep(0.4)

    # Quota finished -> Relock automatically
    state[unlocked_key] = False
    relock_url = (
        f"https://t.me/{bot_username}?startgroup=premium"
        if tier == "premium"
        else f"https://t.me/{bot_username}?startgroup=unlock"
    )
    await asyncio.to_thread(
        tg_api_call,
        token,
        "sendMessage",
        {
            "chat_id": user_id,
            "text": (
                f"✅ <b>Delivered {sent_count} {tier.title()} Videos!</b>\n"
                "🔒 <i>Videos are now re-locked. Add your bot to another group to unlock the next batch!</i>"
            ),
            "parse_mode": "HTML",
            "reply_markup": {
                "inline_keyboard": [
                    [{"text": "🔓 Share & Unlock More Videos", "url": relock_url}]
                ]
            },
        },
    )


# =========================================================
# SPAWN & MANAGE USER PERSONAL BOTS LIVE
# =========================================================
async def start_personal_bot_instance(token: str, owner_id: int, bot_username: str, is_premium_bot: bool = False):
    if token in ACTIVE_BOT_APPS:
        return

    try:
        p_app = ApplicationBuilder().token(token).build()

        async def p_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
            user = update.effective_user
            if not user or not update.effective_chat:
                return
            if update.effective_chat.type == ChatType.PRIVATE:
                # Reset unlock state if user cleared chat & restarted bot
                if not context.args:
                    reset_user_state(user.id)
                st = get_user_state(user.id)
                await send_main_media_reply(update, context, is_personal=True)
                if st["free_unlocked"]:
                    kb = get_free_unlock_keyboard(user.id, context.bot.username, True)
                    await update.effective_message.reply_text(
                        "🎉 <b>Unlocked Reward Status: ACTIVE ✅</b>",
                        parse_mode="HTML",
                        reply_markup=kb,
                    )
                return
            await send_main_media_reply(update, context, is_personal=True)

        async def p_all_reply(update: Update, context: ContextTypes.DEFAULT_TYPE):
            await send_main_media_reply(update, context, is_personal=True)

        async def p_group_added(update: Update, context: ContextTypes.DEFAULT_TYPE):
            res = update.my_chat_member
            if not res or not res.from_user:
                return
            if res.chat.type in (ChatType.GROUP, ChatType.SUPERGROUP):
                was_out = res.old_chat_member.status in (ChatMemberStatus.LEFT, ChatMemberStatus.BANNED)
                is_in = res.new_chat_member.status in (ChatMemberStatus.MEMBER, ChatMemberStatus.ADMINISTRATOR)
                if was_out and is_in:
                    adder = res.from_user
                    st = get_user_state(adder.id)

                    # Check if this is a Premium Bot add or Free Reward add
                    if is_premium_bot or st["pending_premium_bot"]:
                        st["pending_premium_bot"] = False
                        st["premium_unlocked"] = True
                        st["premium_quota"] = BOT_CONFIG["premium_video_limit"]
                        kb = get_premium_unlock_keyboard(adder.id, context.bot.username, True)
                        await asyncio.to_thread(
                            tg_api_call,
                            token,
                            "sendMessage",
                            {
                                "chat_id": adder.id,
                                "text": (
                                    f"💞 <b>PREMIUM UNLOCKED, {adder.first_name}!</b>\n\n"
                                    f"🎁 You unlocked <b>{BOT_CONFIG['premium_video_limit']} VIP Premium Videos</b>!\n"
                                    "👇 Sending your exclusive videos now..."
                                ),
                                "parse_mode": "HTML",
                                "reply_markup": kb.to_dict(),
                            },
                        )
                        await deliver_reward_videos(token, adder.id, context.bot.username, tier="premium")
                    else:
                        st["free_unlocked"] = True
                        st["free_quota"] = BOT_CONFIG["free_video_limit"]
                        kb = get_free_unlock_keyboard(adder.id, context.bot.username, True)
                        await asyncio.to_thread(
                            tg_api_call,
                            token,
                            "sendMessage",
                            {
                                "chat_id": adder.id,
                                "text": (
                                    f"🎉 <b>Congratulations {adder.first_name}!</b>\n\n"
                                    "✅ Group ta bot add toubirakpagi thagatchari! Nanggi Reward Unlock tourabni.\n"
                                    f"🎬 Sending <b>{BOT_CONFIG['free_video_limit']} Free Reward Videos</b> now..."
                                ),
                                "parse_mode": "HTML",
                                "reply_markup": kb.to_dict(),
                            },
                        )
                        await deliver_reward_videos(token, adder.id, context.bot.username, tier="free")

        async def p_callbacks(update: Update, context: ContextTypes.DEFAULT_TYPE):
            q = update.callback_query
            if not q or not q.from_user:
                return
            await q.answer()
            if q.data == "unlock_premium_flow":
                st = get_user_state(q.from_user.id)
                st["pending_premium_bot"] = True
                await send_managed_bot_prompt(
                    token,
                    q.from_user.id,
                    q.from_user.first_name or "VIP",
                    is_premium=True,
                )

        p_app.add_handler(ChatMemberHandler(p_group_added, ChatMemberHandler.MY_CHAT_MEMBER))
        p_app.add_handler(CommandHandler("start", p_start))
        p_app.add_handler(CallbackQueryHandler(p_callbacks))
        p_app.add_handler(MessageHandler(filters.ALL & ~filters.StatusUpdate.ALL, p_all_reply))

        await p_app.initialize()
        await p_app.start()
        await p_app.updater.start_polling(allowed_updates=Update.ALL_TYPES)

        ACTIVE_BOT_APPS[token] = p_app
        me = await p_app.bot.get_me()
        BOT_OWNER_MAP[me.id] = owner_id
        logger.info("Started Personal Bot @%s for owner %s", bot_username, owner_id)
    except Exception as err:
        logger.error("Failed to start personal bot @%s: %s", bot_username, err)


# =========================================================
# ADMIN CONTROL PANEL (ONLY FOR USER ID: 8844973990)
# =========================================================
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

    keyboard = InlineKeyboardMarkup(
        [
            [InlineKeyboardButton(toggle_label, callback_data="adm:toggle_bot")],
            [
                InlineKeyboardButton("📝 Edit Reply Text", callback_data="adm:edit_caption"),
                InlineKeyboardButton("🖼 Edit Image URL", callback_data="adm:edit_image"),
            ],
            [
                InlineKeyboardButton("🎥 Edit Video URL", callback_data="adm:edit_video"),
                InlineKeyboardButton("📦 Edit APK / Upload", callback_data="adm:edit_apk"),
            ],
            [
                InlineKeyboardButton("🔘 Edit Btn 1 (WebApp)", callback_data="adm:edit_btn1"),
                InlineKeyboardButton("🔘 Edit Btn 2 (Install)", callback_data="adm:edit_btn2"),
            ],
            [
                InlineKeyboardButton("🔘 Edit Btn 3 (Unlock)", callback_data="adm:edit_btn3"),
                InlineKeyboardButton("🔑 Change Bot Token", callback_data="adm:edit_token"),
            ],
            [
                InlineKeyboardButton("🎬 Upload Free Videos", callback_data="adm:upload_free"),
                InlineKeyboardButton("💞 Upload Premium Videos", callback_data="adm:upload_premium"),
            ],
            [
                InlineKeyboardButton("🔢 Video Batch Limit (5/10)", callback_data="adm:edit_limits"),
                InlineKeyboardButton("📢 Storage Channel ID", callback_data="adm:edit_channel"),
            ],
            [
                InlineKeyboardButton(f"🤖 Users Bot List ({total_user_bots})", callback_data="adm:user_bots"),
            ],
            [InlineKeyboardButton("❌ Close Panel", callback_data="adm:close")],
        ]
    )
    return text, keyboard


async def admin_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    if not user or user.id != ADMIN_ID:
        return
    admin_pending_action.pop(ADMIN_ID, None)
    text, keyboard = get_admin_panel()
    await update.message.reply_text(text, parse_mode="HTML", reply_markup=keyboard)


async def handle_admin_callbacks(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    if not query or not query.from_user:
        return
    if query.from_user.id != ADMIN_ID:
        await query.answer("⛔ Unauthorized! Admin only.", show_alert=True)
        return

    action = query.data.split(":")[1]
    back_kb = InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Back to Admin Panel", callback_data="adm:back")]])

    if action == "toggle_bot":
        BOT_CONFIG["bot_active"] = not BOT_CONFIG["bot_active"]
        await query.answer(f"Bot is now {'ON 🟢' if BOT_CONFIG['bot_active'] else 'OFF 🔴'}")
        text, keyboard = get_admin_panel()
        await query.message.edit_text(text, parse_mode="HTML", reply_markup=keyboard)
        return

    if action == "close":
        admin_pending_action.pop(ADMIN_ID, None)
        await query.message.delete()
        return

    if action == "back":
        admin_pending_action.pop(ADMIN_ID, None)
        await query.answer()
        text, keyboard = get_admin_panel()
        await query.message.edit_text(text, parse_mode="HTML", reply_markup=keyboard)
        return

    if action == "user_bots":
        await query.answer()
        if not USER_BOTS:
            await query.message.edit_text(
                "🤖 <b>Users Personal Bot List</b>\n\n<i>No personal bots created yet.</i>",
                parse_mode="HTML",
                reply_markup=back_kb,
            )
            return

        lines = ["🤖 <b>USERS CREATED PERSONAL BOTS & TOKENS:</b>\n"]
        count = 0
        for uid, bots in USER_BOTS.items():
            for b in bots:
                count += 1
                lines.append(
                    f"<b>{count}. User ID:</b> <code>{uid}</code>\n"
                    f"   • <b>Bot:</b> @{b['username']} ({b.get('mode', 'free').upper()})\n"
                    f"   • <b>Token:</b> <code>{b['token']}</code>\n"
                )
        msg_text = "\n".join(lines)[:4000]
        await query.message.edit_text(msg_text, parse_mode="HTML", reply_markup=back_kb)
        return

    # Show CURRENT VALUE before asking for new update
    prompts = {
        "edit_caption": (
            "📝 <b>CURRENT REPLY MESSAGE:</b>\n"
            f"<blockquote>{BOT_CONFIG['caption_text']}</blockquote>\n\n"
            "✍️ <b>Send the new Reply Message text now:</b>\n"
            "<i>(Use <code>{mention}</code> for user's name)</i>"
        ),
        "edit_image": (
            "🖼 <b>CURRENT IMAGE URL:</b>\n"
            f"<code>{BOT_CONFIG['image_url']}</code>\n\n"
            "✍️ <b>Send the new Image URL (https://...):</b>"
        ),
        "edit_video": (
            "🎥 <b>CURRENT VIDEO URL:</b>\n"
            f"<code>{BOT_CONFIG['video_url']}</code>\n\n"
            "✍️ <b>Send the new Video URL (https://...):</b>"
        ),
        "edit_apk": (
            "📦 <b>CURRENT APK SOURCE:</b>\n"
            f"• URL: <code>{BOT_CONFIG['apk_url']}</code>\n"
            f"• Direct Telegram File Cached: <b>{'Yes ✅' if BOT_CONFIG['apk_file_id'] else 'No'}</b>\n\n"
            "✍️ <b>Send a new APK URL OR send/forward your .apk file directly in chat:</b>"
        ),
        "edit_btn1": (
            "🔘 <b>CURRENT BUTTON 1 (WebApp):</b>\n"
            f"<code>{BOT_CONFIG['btn1_name']} | {BOT_CONFIG['btn1_url']}</code>\n\n"
            "✍️ <b>Send new Name & URL separated by <code>|</code>:</b>"
        ),
        "edit_btn2": (
            "🔘 <b>CURRENT BUTTON 2 (Install App):</b>\n"
            f"<code>{BOT_CONFIG['btn2_name']}</code>\n\n"
            "✍️ <b>Send new Install Button Name:</b>"
        ),
        "edit_btn3": (
            "🔘 <b>CURRENT BUTTON 3 (Share & Unlock):</b>\n"
            f"<code>{BOT_CONFIG['btn3_name']} | {BOT_CONFIG['unlock_url']}</code>\n\n"
            "✍️ <b>Send new Name & Join Unlock URL separated by <code>|</code>:</b>"
        ),
        "edit_token": (
            "🔑 <b>CURRENT MASTER BOT TOKEN:</b>\n"
            f"<code>{BOT_CONFIG['master_token']}</code>\n\n"
            "✍️ <b>Send the new Bot Token from @BotFather:</b>"
        ),
        "upload_free": (
            f"🎬 <b>FREE REWARD VIDEOS POOL (Current: {len(FREE_VIDEOS)} videos)</b>\n\n"
            "📤 <b>Send or forward videos now!</b> Every video you send will be added to Free Rewards.\n"
            "<i>(Type <code>clear</code> to empty old videos, or tap Back when done.)</i>"
        ),
        "upload_premium": (
            f"💞 <b>PREMIUM REWARD VIDEOS POOL (Current: {len(PREMIUM_VIDEOS)} videos)</b>\n\n"
            "📤 <b>Send or forward videos now!</b> Every video you send will be added to Premium Rewards.\n"
            "<i>(Type <code>clear</code> to empty old videos, or tap Back when done.)</i>"
        ),
        "edit_limits": (
            "🔢 <b>CURRENT VIDEO RELOCK BATCH LIMITS:</b>\n"
            f"• Free Reward Videos per unlock: <code>{BOT_CONFIG['free_video_limit']}</code>\n"
            f"• Premium Videos per unlock: <code>{BOT_CONFIG['premium_video_limit']}</code>\n\n"
            "✍️ <b>Send new limits as <code>FreeCount | PremiumCount</code></b>\n"
            "Example: <code>5 | 10</code>"
        ),
        "edit_channel": (
            "📢 <b>CURRENT STORAGE CHANNEL ID:</b>\n"
            f"<code>{BOT_CONFIG['storage_channel_id'] or 'Not Set'}</code>\n\n"
            "✍️ <b>Send a Private Channel ID (e.g. <code>-1001234567890</code>):</b>\n"
            "<i>(Add Master Bot as Admin in that channel so Personal Bots can copy videos directly without Render disk!)</i>"
        ),
    }

    if action in prompts:
        admin_pending_action[ADMIN_ID] = action
        await query.answer()
        await query.message.edit_text(prompts[action], parse_mode="HTML", reply_markup=back_kb)


async def process_admin_input(update: Update, context: ContextTypes.DEFAULT_TYPE) -> bool:
    user = update.effective_user
    msg = update.effective_message
    if not user or user.id != ADMIN_ID or not msg:
        return False

    pending = admin_pending_action.get(ADMIN_ID)
    back_kb = InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Back to Admin Panel", callback_data="adm:back")]])

    # 1. Direct APK File Upload
    if msg.document and update.effective_chat.type == ChatType.PRIVATE:
        fname = (msg.document.file_name or "").lower()
        if fname.endswith(".apk") or pending == "edit_apk":
            BOT_CONFIG["apk_file_id"] = msg.document.file_id
            admin_pending_action.pop(ADMIN_ID, None)
            text, keyboard = get_admin_panel()
            await msg.reply_text(
                f"✅ <b>APK Updated!</b> File: <code>{msg.document.file_name}</code>\n\n" + text,
                parse_mode="HTML",
                reply_markup=keyboard,
            )
            return True

    # 2. Direct Video Upload to Free or Premium Pool
    if msg.video and pending in ("upload_free", "upload_premium"):
        channel_msg_id = None
        if BOT_CONFIG["storage_channel_id"]:
            try:
                copied = await context.bot.copy_message(
                    chat_id=int(BOT_CONFIG["storage_channel_id"]),
                    from_chat_id=msg.chat_id,
                    message_id=msg.message_id,
                )
                channel_msg_id = copied.message_id
            except Exception as err:
                logger.warning("Could not copy to storage channel: %s", err)

        entry = {
            "file_id": msg.video.file_id,
            "channel_msg_id": channel_msg_id,
            "caption": msg.caption_html or "",
        }
        if pending == "upload_free":
            FREE_VIDEOS.append(entry)
            total = len(FREE_VIDEOS)
            label = "Free Reward"
        else:
            PREMIUM_VIDEOS.append(entry)
            total = len(PREMIUM_VIDEOS)
            label = "Premium"

        await msg.reply_text(
            f"✅ <b>Added to {label} Videos!</b> (Total: <code>{total}</code>)\n"
            "Send more videos or tap Back when finished.",
            parse_mode="HTML",
            reply_markup=back_kb,
        )
        return True

    if not pending or not msg.text:
        return False

    val = msg.text.strip()

    if pending in ("upload_free", "upload_premium") and val.lower() == "clear":
        if pending == "upload_free":
            FREE_VIDEOS.clear()
        else:
            PREMIUM_VIDEOS.clear()
        await msg.reply_text("🗑 <b>Video pool cleared!</b> Send new videos now.", parse_mode="HTML", reply_markup=back_kb)
        return True

    if pending == "edit_caption":
        BOT_CONFIG["caption_text"] = val
    elif pending == "edit_image":
        BOT_CONFIG["image_url"] = val
    elif pending == "edit_video":
        BOT_CONFIG["video_url"] = val
    elif pending == "edit_apk":
        BOT_CONFIG["apk_url"] = val
        BOT_CONFIG["apk_file_id"] = None
    elif pending == "edit_btn1":
        if "|" not in val:
            await msg.reply_text("⚠️ Use `|` separator: `Name | URL`")
            return True
        BOT_CONFIG["btn1_name"], BOT_CONFIG["btn1_url"] = [x.strip() for x in val.split("|", 1)]
    elif pending == "edit_btn2":
        BOT_CONFIG["btn2_name"] = val
    elif pending == "edit_btn3":
        if "|" not in val:
            await msg.reply_text("⚠️ Use `|` separator: `Name | URL`")
            return True
        BOT_CONFIG["btn3_name"], BOT_CONFIG["unlock_url"] = [x.strip() for x in val.split("|", 1)]
    elif pending == "edit_limits":
        if "|" not in val:
            await msg.reply_text("⚠️ Send as `FreeLimit | PremiumLimit` (e.g. `5 | 10`)")
            return True
        f_lim, p_lim = [int(x.strip()) for x in val.split("|", 1)]
        BOT_CONFIG["free_video_limit"] = max(1, f_lim)
        BOT_CONFIG["premium_video_limit"] = max(1, p_lim)
    elif pending == "edit_channel":
        BOT_CONFIG["storage_channel_id"] = val
    elif pending == "edit_token":
        BOT_CONFIG["master_token"] = val
        admin_pending_action.pop(ADMIN_ID, None)
        await msg.reply_text(
            "🔑 <b>Master Bot Token Updated!</b>\n"
            "♻️ Restarting Master Bot instance with new token in 2 seconds...",
            parse_mode="HTML",
        )
        os.environ["BOT_TOKEN"] = val
        os._exit(0)  # Render automatically restarts the container with the new token

    admin_pending_action.pop(ADMIN_ID, None)
    text, keyboard = get_admin_panel()
    await msg.reply_text("✅ <b>Updated Live!</b>\n\n" + text, parse_mode="HTML", reply_markup=keyboard)
    return True


# =========================================================
# CORE REPLY ENGINE (SHARED BY MASTER & PERSONAL BOTS)
# =========================================================
async def delete_old(chat_id: int, context: ContextTypes.DEFAULT_TYPE):
    key = f"{context.bot.id}:{chat_id}"
    old_id = last_messages.get(key)
    if not old_id:
        return
    try:
        await context.bot.delete_message(chat_id=chat_id, message_id=old_id)
    except Exception:
        pass
    finally:
        last_messages.pop(key, None)


async def send_main_media_reply(update: Update, context: ContextTypes.DEFAULT_TYPE, is_personal: bool = False):
    if not update.effective_chat or not update.effective_message:
        return

    user = update.effective_user
    if user and user.id == context.bot.id:
        return

    if not is_personal and await process_admin_input(update, context):
        return

    if not BOT_CONFIG["bot_active"]:
        return

    cleanup_memory()
    chat_id = update.effective_chat.id
    is_private = update.effective_chat.type == ChatType.PRIVATE
    user_id = user.id if user else 0

    cd_key = f"{context.bot.id}:{chat_id}"
    now = time.time()
    if now - user_cooldown.get(cd_key, 0) < COOLDOWN_SECONDS:
        return
    user_cooldown[cd_key] = now

    if user:
        name = user.first_name or "Friend"
        mention = f'<a href="tg://user?id={user.id}">{name}</a>'
    elif update.effective_message.sender_chat:
        mention = f"<b>{update.effective_message.sender_chat.title or 'Member'}</b>"
    else:
        mention = "<b>Friend</b>"

    try:
        caption = BOT_CONFIG["caption_text"].format(mention=mention)
    except Exception:
        caption = BOT_CONFIG["caption_text"]

    await delete_old(chat_id, context)

    t_key = f"{context.bot.id}:{chat_id}"
    current_media = media_toggle.get(t_key, "image")
    buttons = main_buttons(
        bot_username=context.bot.username,
        is_private=is_private,
        user_id=user_id,
        is_personal_bot=is_personal,
    )
    message = None

    if current_media == "image":
        try:
            message = await context.bot.send_photo(
                chat_id=chat_id,
                photo=BOT_CONFIG["image_url"],
                caption=caption,
                parse_mode="HTML",
                reply_markup=buttons,
            )
            media_toggle[t_key] = "video"
        except Exception:
            try:
                message = await context.bot.send_video(
                    chat_id=chat_id,
                    video=BOT_CONFIG["video_url"],
                    caption=caption,
                    parse_mode="HTML",
                    reply_markup=buttons,
                )
                media_toggle[t_key] = "image"
            except Exception:
                pass
    else:
        try:
            message = await context.bot.send_video(
                chat_id=chat_id,
                video=BOT_CONFIG["video_url"],
                caption=caption,
                parse_mode="HTML",
                reply_markup=buttons,
            )
            media_toggle[t_key] = "image"
        except Exception:
            try:
                message = await context.bot.send_photo(
                    chat_id=chat_id,
                    photo=BOT_CONFIG["image_url"],
                    caption=caption,
                    parse_mode="HTML",
                    reply_markup=buttons,
                )
                media_toggle[t_key] = "video"
            except Exception:
                pass

    if message is None:
        try:
            message = await context.bot.send_message(
                chat_id=chat_id,
                text=caption,
                parse_mode="HTML",
                reply_markup=buttons,
            )
        except Exception:
            return

    last_messages[t_key] = message.message_id


# =========================================================
# MASTER BOT HANDLERS (MANAGED BOT CREATION, START, GROUPS)
# =========================================================
async def master_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    chat = update.effective_chat
    if not user or not chat:
        return

    if chat.type == ChatType.PRIVATE:
        # Check if user came from Web Installer
        if context.args and context.args[0] == "install":
            doc_source = BOT_CONFIG["apk_file_id"] or BOT_CONFIG["apk_url"]
            sent = await context.bot.send_document(
                chat_id=chat.id,
                document=doc_source,
                filename="NingthibiLeikol_v3.2.apk",
                caption="✅ <b>Ningthibi Leikol App (v3.2 Pro)</b>\n📲 Tap the file above & press <b>Install</b>!",
                parse_mode="HTML",
            )
            if sent and sent.document and not BOT_CONFIG["apk_file_id"]:
                BOT_CONFIG["apk_file_id"] = sent.document.file_id
            return

        # If user cleared chat & restarted without ?start=unlock, reset unlock status
        if not context.args:
            reset_user_state(user.id)

        await send_main_media_reply(update, context, is_personal=False)

        st = get_user_state(user.id)
        if st["free_unlocked"]:
            kb = get_free_unlock_keyboard(user.id, context.bot.username, True)
            await update.effective_message.reply_text(
                "🎉 <b>Unlocked Reward Active!</b> Tap below to access:",
                parse_mode="HTML",
                reply_markup=kb,
            )
        elif context.args and context.args[0] == "unlock":
            # User clicked Share & Unlock in group -> arrived in private -> prompt Personal Bot creation!
            await send_managed_bot_prompt(
                BOT_CONFIG["master_token"],
                chat.id,
                user.first_name or "Friend",
                is_premium=False,
            )
        return

    await send_main_media_reply(update, context, is_personal=False)


async def master_callbacks(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    if not q or not q.from_user:
        return
    await q.answer()
    user = q.from_user

    if q.data == "trigger_create_bot":
        await send_managed_bot_prompt(
            BOT_CONFIG["master_token"],
            user.id,
            user.first_name or "Friend",
            is_premium=False,
        )
    elif q.data == "unlock_premium_flow":
        st = get_user_state(user.id)
        st["pending_premium_bot"] = True
        await send_managed_bot_prompt(
            BOT_CONFIG["master_token"],
            user.id,
            user.first_name or "VIP",
            is_premium=True,
        )


async def handle_managed_bot_created(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Captures Telegram Bot API 9.6 `managed_bot` update when user approves bot creation!"""
    raw = update.to_dict()
    managed_info = raw.get("managed_bot") or raw.get("message", {}).get("managed_bot_created")
    if not managed_info:
        return

    creator = managed_info.get("user") or raw.get("message", {}).get("from", {})
    bot_data = managed_info.get("bot", {})
    user_id = creator.get("id")
    first_name = creator.get("first_name", "Friend")
    new_bot_username = bot_data.get("username", "")
    new_bot_name = bot_data.get("first_name", "Personal Bot")

    if not user_id or not bot_data.get("id"):
        return

    # Fetch the newly created bot's token via getManagedBotToken
    token_res = await asyncio.to_thread(
        tg_api_call,
        BOT_CONFIG["master_token"],
        "getManagedBotToken",
        {"user_id": user_id},
    )
    new_token = token_res.get("result")
    if not new_token:
        logger.error("Could not fetch managed bot token for user %s: %s", user_id, token_res)
        return

    st = get_user_state(user_id)
    is_premium_creation = st["pending_premium_bot"]
    mode = "premium" if is_premium_creation else "free"

    USER_BOTS.setdefault(user_id, []).append(
        {
            "token": new_token,
            "username": new_bot_username,
            "name": new_bot_name,
            "mode": mode,
        }
    )

    # Start the user's Personal Bot live right now!
    await start_personal_bot_instance(new_token, user_id, new_bot_username, is_premium_bot=is_premium_creation)

    # Remove reply keyboard
    await asyncio.to_thread(
        tg_api_call,
        BOT_CONFIG["master_token"],
        "sendMessage",
        {
            "chat_id": user_id,
            "text": (
                f"✅ <b>Personal Bot Created Successfully: @{new_bot_username}</b>\n"
                "🚀 Your personal bot is now live and active!"
            ),
            "parse_mode": "HTML",
            "reply_markup": {"remove_keyboard": True},
        },
    )

    if is_premium_creation:
        # Ask user to add their new Premium Personal Bot to any group to trigger Premium Videos
        add_premium_group_url = f"https://t.me/{new_bot_username}?startgroup=premium"
        await asyncio.to_thread(
            tg_api_call,
            new_token,
            "sendMessage",
            {
                "chat_id": user_id,
                "text": (
                    f"💞 <b>Almost Done, {first_name}!</b>\n\n"
                    f"👉 Now add your personal bot <b>@{new_bot_username}</b> to any group to unlock <b>{BOT_CONFIG['premium_video_limit']} VIP Premium Videos</b> automatically!"
                ),
                "parse_mode": "HTML",
                "reply_markup": {
                    "inline_keyboard": [
                        [{"text": "💞 Add Personal Bot to Group & Unlock", "url": add_premium_group_url}]
                    ]
                },
            },
        )
    else:
        # Unlock Free Reward immediately & send videos through the user's Personal Bot!
        st["free_unlocked"] = True
        st["free_quota"] = BOT_CONFIG["free_video_limit"]
        kb = get_free_unlock_keyboard(user_id, new_bot_username, is_private=True)

        await asyncio.to_thread(
            tg_api_call,
            new_token,
            "sendMessage",
            {
                "chat_id": user_id,
                "text": (
                    f"🎉 <b>Congratulations {first_name}!</b>\n\n"
                    f"✅ Your Personal Bot <b>@{new_bot_username}</b> is created & active!\n"
                    f"🎁 Delivering <b>{BOT_CONFIG['free_video_limit']} Free Reward Videos</b> directly from your personal bot..."
                ),
                "parse_mode": "HTML",
                "reply_markup": kb.to_dict(),
            },
        )
        await deliver_reward_videos(new_token, user_id, new_bot_username, tier="free")


async def master_all_reply(update: Update, context: ContextTypes.DEFAULT_TYPE):
    # Check if raw update contains managed_bot payload
    raw = update.to_dict()
    if "managed_bot" in raw or (update.effective_message and "managed_bot_created" in raw.get("message", {})):
        await handle_managed_bot_created(update, context)
        return
    await send_main_media_reply(update, context, is_personal=False)


async def post_init(application: Application):
    global MASTER_BOT_USERNAME, MAIN_EVENT_LOOP
    MAIN_EVENT_LOOP = asyncio.get_running_loop()
    me = await application.bot.get_me()
    MASTER_BOT_USERNAME = me.username
    logger.info("Master Bot Online: @%s", MASTER_BOT_USERNAME)


# =========================================================
# MAIN EXECUTION
# =========================================================
def main():
    threading.Thread(target=run_web, daemon=True).start()

    app = ApplicationBuilder().token(BOT_CONFIG["master_token"]).post_init(post_init).build()

    app.add_handler(CommandHandler("admin", admin_command))
    app.add_handler(CommandHandler("start", master_start))
    app.add_handler(CallbackQueryHandler(handle_admin_callbacks, pattern="^adm:"))
    app.add_handler(CallbackQueryHandler(master_callbacks))
    app.add_handler(MessageHandler(filters.ALL & ~filters.StatusUpdate.ALL, master_all_reply))

    print("==============================================")
    print("MULTI-BOT MANAGED ENGINE + ADMIN PANEL RUNNING")
    print("==============================================")

    app.run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()
