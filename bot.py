import asyncio
import json
import logging
import os
import re
import sys
import threading
import time
import urllib.request
from flask import Flask, jsonify, render_template_string, request
from telegram import (
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    KeyboardButton,
    KeyboardButtonRequestManagedBot,
    ReplyKeyboardMarkup,
    ReplyKeyboardRemove,
    Update,
    WebAppInfo,
)
from telegram.constants import ChatMemberStatus, ChatType
from telegram.ext import (
    ApplicationBuilder,
    CallbackQueryHandler,
    ChatMemberHandler,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    TypeHandler,
    filters,
)

# =========================================================
# CORE CONFIGURATION
# =========================================================
DEFAULT_TOKEN = "9139653672:AAE8LJZhzQ-G-LfD6BGe3HM9Ae1ubJRImEA"
ADMIN_ID = 8844973990
RENDER_APP_URL = os.environ.get("RENDER_EXTERNAL_URL", "").rstrip("/")

# =========================================================
# IN-MEMORY CONFIG & REGISTRY (ZERO RENDER DISK STORAGE)
# =========================================================
BOT_CONFIG = {
    "main_token": os.environ.get("BOT_TOKEN", DEFAULT_TOKEN),
    "bot_active": True,
    "caption_text": (
        "Hello {mention} 👋\n\n"
        "Manipur New Local Special Free — Loi yengba yarabne, apamba khudingmak ywrabne ✅ 🎉\n\n"
        "👇 <b>Tap the buttons below to watch, install, or unlock:</b>"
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
    "unlock_video_file_id": None,
    "premium_video_file_id": None,
}

MAX_CACHE_SIZE = 5000
user_managed_bots = {}   # {user_id: {"token": str, "username": str, "bot_id": int, "groups": set(), "stage": int}}
running_child_tokens = set()
last_messages = {}
media_toggle = {}
user_cooldown = {}
admin_pending_action = {}
MAIN_BOT_USERNAME = ""
COOLDOWN_SECONDS = 1

logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO,
)
logger = logging.getLogger(__name__)


def cleanup_memory():
    if len(last_messages) > MAX_CACHE_SIZE:
        last_messages.clear()
    if len(media_toggle) > MAX_CACHE_SIZE:
        media_toggle.clear()
    if len(user_cooldown) > MAX_CACHE_SIZE:
        user_cooldown.clear()


# =========================================================
# RAW TELEGRAM BOT API HELPER
# =========================================================
def tg_api_call(token: str, method: str, payload: dict = None) -> dict:
    url = f"https://api.telegram.org/bot{token}/{method}"
    data = json.dumps(payload or {}).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=data,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=25) as resp:
        return json.loads(resp.read().decode("utf-8"))


# =========================================================
# FUTURISTIC GLASSMORPHISM WEB INSTALLER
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
            2. The APK file is sent directly to your <b>Telegram Chat</b> (No extra browser needed).<br>
            3. Tap the APK file in chat & press <b>Install</b>!
        </div>
    </div>

    <script>
        const tg = window.Telegram && window.Telegram.WebApp ? window.Telegram.WebApp : null;
        let userId = "{{ uid }}";
        const targetBot = "{{ target_bot }}";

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
    return "Ningthibi Leikol Multi-Bot System is Running!"


@web_app.route("/install")
def install_page():
    uid = request.args.get("uid", "")
    bname = request.args.get("bot", "") or MAIN_BOT_USERNAME
    return render_template_string(
        INSTALLER_HTML,
        apk_url=BOT_CONFIG["apk_url"],
        target_bot=bname,
        uid=uid,
    )


@web_app.route("/api/send-apk", methods=["POST"])
def api_send_apk():
    data = request.get_json(silent=True) or {}
    user_id = data.get("user_id")
    if not user_id:
        return jsonify({"ok": False, "error": "Missing user_id"}), 400

    uid_int = int(user_id)
    # Use user's personal bot token if available, else Main Bot token
    active_token = BOT_CONFIG["main_token"]
    if uid_int in user_managed_bots and not BOT_CONFIG["apk_file_id"]:
        active_token = user_managed_bots[uid_int]["token"]

    doc_source = BOT_CONFIG["apk_file_id"] or BOT_CONFIG["apk_url"]
    caption = (
        "✅ <b>Ningthibi Leikol App (v3.2 Pro)</b>\n\n"
        "📲 <b>Tap the APK file above & press Install!</b>\n"
        "<i>(Direct device installation — no extra browser required)</i>"
    )

    try:
        res = tg_api_call(
            active_token,
            "sendDocument",
            {
                "chat_id": uid_int,
                "document": doc_source,
                "caption": caption,
                "parse_mode": "HTML",
            },
        )
        if res.get("ok") and not BOT_CONFIG["apk_file_id"] and active_token == BOT_CONFIG["main_token"]:
            doc_info = res.get("result", {}).get("document", {})
            if doc_info.get("file_id"):
                BOT_CONFIG["apk_file_id"] = doc_info["file_id"]
        return jsonify({"ok": True})
    except Exception as err:
        logger.error("API sendDocument failed for %s: %s", user_id, err)
        return jsonify({"ok": False, "error": str(err)}), 500


def run_web():
    port = int(os.environ.get("PORT", 8080))
    web_app.run(host="0.0.0.0", port=port)


# =========================================================
# BUTTON & KEYBOARD BUILDERS
# =========================================================
def get_installer_url(user_id: int = 0, bot_username: str = None) -> str:
    bname = bot_username or MAIN_BOT_USERNAME
    if RENDER_APP_URL:
        return f"{RENDER_APP_URL}/install?uid={user_id}&bot={bname}"
    return BOT_CONFIG["apk_url"]


def build_create_bot_deeplink(user) -> str:
    raw_name = (user.first_name or "ManipurSpecial").strip()
    clean_slug = re.sub(r"[^a-zA-Z0-9]", "", raw_name).lower()[:12] or "user"
    suggested_username = f"{clean_slug}{str(user.id)[-6:]}bot"
    suggested_name = f"{raw_name[:20]} VIP"
    encoded_name = urllib.request.quote(suggested_name)
    return f"https://t.me/newbot/{MAIN_BOT_USERNAME}/{suggested_username}?name={encoded_name}"


def main_buttons(bot_username: str, is_private: bool = True, user_id: int = 0, is_child_bot: bool = False):
    installer_url = get_installer_url(user_id, bot_username)

    if is_private:
        btn1 = InlineKeyboardButton(BOT_CONFIG["btn1_name"], web_app=WebAppInfo(url=BOT_CONFIG["btn1_url"]))
        btn2 = InlineKeyboardButton(BOT_CONFIG["btn2_name"], web_app=WebAppInfo(url=installer_url))
    else:
        btn1 = InlineKeyboardButton(BOT_CONFIG["btn1_name"], url=BOT_CONFIG["btn1_url"])
        btn2 = InlineKeyboardButton(BOT_CONFIG["btn2_name"], url=installer_url)

    if not is_private:
        # In Groups: Share & Unlock opens Main Bot in Private Chat
        btn3 = InlineKeyboardButton(
            BOT_CONFIG["btn3_name"],
            url=f"https://t.me/{MAIN_BOT_USERNAME}?start=unlock_flow",
        )
    elif is_child_bot:
        # In Personal Bot's Private Chat: Share & Unlock adds Personal Bot to any group
        btn3 = InlineKeyboardButton(
            BOT_CONFIG["btn3_name"],
            url=f"https://t.me/{bot_username}?startgroup=unlock",
        )
    else:
        # In Main Bot's Private Chat: Share & Unlock creates Personal Bot
        btn3 = InlineKeyboardButton(
            BOT_CONFIG["btn3_name"],
            callback_data="create_personal_bot",
        )

    return InlineKeyboardMarkup([[btn1, btn2], [btn3]])


def get_unlock_reward_content(user_name: str, user_id: int, child_username: str = None, is_premium: bool = False):
    target_bot = child_username or MAIN_BOT_USERNAME
    installer_url = get_installer_url(user_id, target_bot)

    if is_premium:
        text = (
            f"💎 <b>VIP PREMIUM UNLOCKED ({user_name})!</b>\n\n"
            f"🔥 Congratulations! Nanggi Personal Bot (@{target_bot}) group ama amuk add toubirakpagi "
            "<b>All Premium Videos</b> unlock tourabni!\n"
            "👇 <i>Enjoy your exclusive Premium reward below:</i>"
        )
        keyboard = InlineKeyboardMarkup(
            [
                [InlineKeyboardButton("🔓 Join Unlock", url=BOT_CONFIG["unlock_url"])],
                [InlineKeyboardButton("📲 Download App", url=installer_url)],
            ]
        )
    else:
        text = (
            f"🎉 <b>UNLOCK SUCCESSFUL ({user_name})!</b>\n\n"
            "✅ Group ta bot add toubirakpagi thagatchari! Nanggi <b>Special Reward</b> unlock tourabni.\n"
            "💎 <i>Want Ultra-VIP Premium Videos? Tap 'Unlock Premium 💞' and add your personal bot to one more group!</i>"
        )
        keyboard = InlineKeyboardMarkup(
            [
                [
                    InlineKeyboardButton("🔓 Join Unlock", url=BOT_CONFIG["unlock_url"]),
                    InlineKeyboardButton("📲 Download App", url=installer_url),
                ],
                [
                    InlineKeyboardButton(
                        "🔓 Unlock Premium 💞",
                        callback_data="unlock_premium_flow",
                    )
                ],
            ]
        )
    return text, keyboard


# =========================================================
# AUTO-SYNC USER'S PERSONAL BOT TOKEN VIA MANAGED BOT API
# =========================================================
def sync_user_managed_bot(user_id: int) -> dict | None:
    """Checks if Telegram already has a Managed Bot created by this user and starts it if not running."""
    if user_id in user_managed_bots:
        info = user_managed_bots[user_id]
        launch_child_bot_thread(info["token"], user_id, info["username"])
        return info

    try:
        res = tg_api_call(BOT_CONFIG["main_token"], "getManagedBotToken", {"user_id": user_id})
        child_token = res.get("result")
        if child_token and ":" in child_token:
            me_res = tg_api_call(child_token, "getMe", {})
            bot_data = me_res.get("result", {})
            child_username = bot_data.get("username", "")
            child_bot_id = bot_data.get("id", 0)
            if child_username:
                info = {
                    "token": child_token,
                    "username": child_username,
                    "bot_id": child_bot_id,
                    "groups": set(),
                    "stage": 0,
                }
                user_managed_bots[user_id] = info
                launch_child_bot_thread(child_token, user_id, child_username)
                logger.info("Auto-synced Personal Bot @%s for user %s", child_username, user_id)
                return info
    except Exception as err:
        logger.debug("No managed bot synced yet for user %s: %s", user_id, err)
    return None


# =========================================================
# SEND UNLOCK & PREMIUM VIDEOS VIA USER'S PERSONAL BOT
# =========================================================
async def deliver_stage_reward(user_id: int, user_name: str, is_premium: bool = False):
    bot_info = sync_user_managed_bot(user_id)
    child_token = bot_info["token"] if bot_info else BOT_CONFIG["main_token"]
    child_username = bot_info["username"] if bot_info else MAIN_BOT_USERNAME

    text, keyboard = get_unlock_reward_content(
        user_name=user_name,
        user_id=user_id,
        child_username=child_username,
        is_premium=is_premium,
    )

    video_file_id = (
        BOT_CONFIG["premium_video_file_id"] if is_premium else BOT_CONFIG["unlock_video_file_id"]
    )

    try:
        if video_file_id:
            try:
                tg_api_call(
                    child_token,
                    "sendVideo",
                    {
                        "chat_id": user_id,
                        "video": video_file_id,
                        "caption": text,
                        "parse_mode": "HTML",
                        "reply_markup": keyboard.to_dict(),
                    },
                )
                return
            except Exception:
                # Cross-bot file_id fallback: Main bot sends video, Personal bot sends unlock buttons
                tg_api_call(
                    BOT_CONFIG["main_token"],
                    "sendVideo",
                    {
                        "chat_id": user_id,
                        "video": video_file_id,
                        "caption": f"🎬 <b>{'Premium' if is_premium else 'Special'} Unlock Video</b>",
                        "parse_mode": "HTML",
                    },
                )

        tg_api_call(
            child_token,
            "sendMessage",
            {
                "chat_id": user_id,
                "text": text,
                "parse_mode": "HTML",
                "reply_markup": keyboard.to_dict(),
            },
        )
    except Exception as err:
        logger.warning("Personal bot DM failed for user %s (%s). Falling back to Main Bot.", user_id, err)
        try:
            tg_api_call(
                BOT_CONFIG["main_token"],
                "sendMessage",
                {
                    "chat_id": user_id,
                    "text": text,
                    "parse_mode": "HTML",
                    "reply_markup": keyboard.to_dict(),
                },
            )
        except Exception as main_err:
            logger.error("Main bot fallback DM failed for %s: %s", user_id, main_err)


# =========================================================
# BACKGROUND RUNNER FOR USER PERSONAL BOTS (CHILD BOTS)
# =========================================================
async def run_child_bot_instance(token: str, owner_id: int, child_username: str):
    """Runs each user's Personal Bot with the exact same display & functions as Main Bot."""
    try:
        child_app = ApplicationBuilder().token(token).build()

        async def child_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
            if not update.effective_chat:
                return
            user = update.effective_user

            # Reset user's unlock stage if they cleared chat & restarted (/start)
            if user and user.id in user_managed_bots and update.effective_chat.type == ChatType.PRIVATE:
                if not (context.args and context.args[0] == "install"):
                    user_managed_bots[user.id]["stage"] = 0
                    user_managed_bots[user.id]["groups"].clear()

            if context.args and context.args[0] == "install":
                doc_source = BOT_CONFIG["apk_file_id"] or BOT_CONFIG["apk_url"]
                await context.bot.send_document(
                    chat_id=update.effective_chat.id,
                    document=doc_source,
                    filename="NingthibiLeikol_v3.2.apk",
                    caption="✅ <b>Ningthibi Leikol App (v3.2 Pro)</b>\n📲 Tap the file above & press <b>Install</b>!",
                    parse_mode="HTML",
                )
                return

            await send_main_reply(update, context, is_child_bot=True, bot_uname=child_username)

        async def child_all_messages(update: Update, context: ContextTypes.DEFAULT_TYPE):
            await send_main_reply(update, context, is_child_bot=True, bot_uname=child_username)

        async def child_group_tracker(update: Update, context: ContextTypes.DEFAULT_TYPE):
            result = update.my_chat_member
            if not result:
                return
            chat = result.chat
            adder = result.from_user
            old_s = result.old_chat_member.status
            new_s = result.new_chat_member.status

            if chat.type in (ChatType.GROUP, ChatType.SUPERGROUP):
                was_out = old_s in (ChatMemberStatus.LEFT, ChatMemberStatus.BANNED)
                is_in = new_s in (ChatMemberStatus.MEMBER, ChatMemberStatus.ADMINISTRATOR)

                if was_out and is_in and adder and not adder.is_bot:
                    if adder.id not in user_managed_bots:
                        user_managed_bots[adder.id] = {
                            "token": token,
                            "username": child_username,
                            "bot_id": 0,
                            "groups": set(),
                            "stage": 0,
                        }

                    record = user_managed_bots[adder.id]
                    record["groups"].add(chat.id)
                    group_count = len(record["groups"])

                    if group_count == 1 and record["stage"] < 1:
                        record["stage"] = 1
                        await deliver_stage_reward(adder.id, adder.first_name or "Friend", is_premium=False)
                    elif group_count >= 2 and record["stage"] < 2:
                        record["stage"] = 2
                        await deliver_stage_reward(adder.id, adder.first_name or "Friend", is_premium=True)

        async def child_unlock_premium_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
            query = update.callback_query
            if not query:
                return
            await query.answer()
            add_link = f"https://t.me/{child_username}?startgroup=premium"
            kb = InlineKeyboardMarkup(
                [[InlineKeyboardButton(f"➕ Add @{child_username} to Another Group", url=add_link)]]
            )
            await query.message.reply_text(
                "💎 <b>Unlock Premium 💞</b>\n\n"
                f"👉 Tap the button below and add your Personal Bot (@{child_username}) to <b>1 more group</b> to unlock all Premium Videos automatically!",
                parse_mode="HTML",
                reply_markup=kb,
            )

        child_app.add_handler(ChatMemberHandler(child_group_tracker, ChatMemberHandler.MY_CHAT_MEMBER))
        child_app.add_handler(CommandHandler("start", child_start))
        child_app.add_handler(CallbackQueryHandler(child_unlock_premium_cb, pattern="^unlock_premium_flow$"))
        child_app.add_handler(MessageHandler(filters.ALL & ~filters.StatusUpdate.ALL, child_all_messages))

        await child_app.initialize()
        await child_app.start()
        # Drop pending updates so old queued messages don't spam, and start live polling immediately
        await child_app.updater.start_polling(allowed_updates=Update.ALL_TYPES, drop_pending_updates=False)
        logger.info("Personal Child Bot @%s is LIVE and polling for owner %s", child_username, owner_id)

        while True:
            await asyncio.sleep(10)

    except Exception as err:
        logger.error("Child bot @%s stopped with error: %s", child_username, err)
        running_child_tokens.discard(token)


def launch_child_bot_thread(token: str, owner_id: int, child_username: str):
    if token in running_child_tokens:
        return
    running_child_tokens.add(token)

    def _runner():
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        loop.run_until_complete(run_child_bot_instance(token, owner_id, child_username))

    threading.Thread(target=_runner, daemon=True).start()


# =========================================================
# SHARED MAIN MESSAGE REPLY ENGINE (MAIN BOT & CHILD BOTS)
# =========================================================
async def delete_old(chat_id: int, context: ContextTypes.DEFAULT_TYPE):
    key = f"{context.bot.id}:{chat_id}"
    old_message_id = last_messages.get(key)
    if not old_message_id:
        return
    try:
        await context.bot.delete_message(chat_id=chat_id, message_id=old_message_id)
    except Exception:
        pass
    finally:
        last_messages.pop(key, None)


async def send_main_reply(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
    is_child_bot: bool = False,
    bot_uname: str = None,
):
    if not update.effective_chat or not update.effective_message:
        return

    user = update.effective_user
    if user and user.id == context.bot.id:
        return

    if not BOT_CONFIG["bot_active"]:
        return

    cleanup_memory()

    chat_id = update.effective_chat.id
    is_private = update.effective_chat.type == ChatType.PRIVATE
    user_id = user.id if user else 0
    active_bot_username = bot_uname or context.bot.username or MAIN_BOT_USERNAME

    cd_key = f"{context.bot.id}:{chat_id}"
    now = time.time()
    if now - user_cooldown.get(cd_key, 0) < COOLDOWN_SECONDS:
        return
    user_cooldown[cd_key] = now

    if user:
        name = user.first_name or "Friend"
        mention = f'<a href="tg://user?id={user.id}">{name}</a>'
    elif update.effective_message.sender_chat:
        chat_title = update.effective_message.sender_chat.title or "Member"
        mention = f"<b>{chat_title}</b>"
    else:
        mention = "<b>Friend</b>"

    try:
        caption = BOT_CONFIG["caption_text"].format(mention=mention)
    except Exception:
        caption = BOT_CONFIG["caption_text"]

    await delete_old(chat_id, context)

    current_media = media_toggle.get(cd_key, "image")
    buttons = main_buttons(
        bot_username=active_bot_username,
        is_private=is_private,
        user_id=user_id,
        is_child_bot=is_child_bot,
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
            media_toggle[cd_key] = "video"
        except Exception:
            try:
                message = await context.bot.send_video(
                    chat_id=chat_id,
                    video=BOT_CONFIG["video_url"],
                    caption=caption,
                    parse_mode="HTML",
                    reply_markup=buttons,
                )
                media_toggle[cd_key] = "image"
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
            media_toggle[cd_key] = "image"
        except Exception:
            try:
                message = await context.bot.send_photo(
                    chat_id=chat_id,
                    photo=BOT_CONFIG["image_url"],
                    caption=caption,
                    parse_mode="HTML",
                    reply_markup=buttons,
                )
                media_toggle[cd_key] = "video"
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

    last_messages[cd_key] = message.message_id


# =========================================================
# PERSONAL BOT CREATION & RAW MANAGED BOT UPDATE CATCHER
# =========================================================
async def handle_create_personal_bot_prompt(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    if not query or not query.from_user:
        return

    user = query.from_user
    await query.answer()

    # Auto-sync if user already created a Managed Bot previously
    existing = sync_user_managed_bot(user.id)
    if existing:
        child_uname = existing["username"]
        add_url = f"https://t.me/{child_uname}?startgroup=unlock"
        kb = InlineKeyboardMarkup(
            [
                [InlineKeyboardButton(f"➕ Add @{child_uname} to Group", url=add_url)],
                [InlineKeyboardButton(f"💬 Open @{child_uname}", url=f"https://t.me/{child_uname}?start=welcome")],
            ]
        )
        await query.message.reply_text(
            f"🤖 <b>Your Personal Bot (@{child_uname}) is Ready & Active!</b>\n\n"
            "👉 Tap below to add your Personal Bot to any group and unlock your reward:",
            parse_mode="HTML",
            reply_markup=kb,
        )
        return

    create_url = build_create_bot_deeplink(user)
    clean_slug = re.sub(r"[^a-zA-Z0-9]", "", (user.first_name or "user")).lower()[:12] or "user"
    suggested_uname = f"{clean_slug}{str(user.id)[-6:]}bot"

    inline_kb = InlineKeyboardMarkup(
        [[InlineKeyboardButton("⚡ Create Personal Bot (1-Tap)", url=create_url)]]
    )

    native_reply_kb = ReplyKeyboardMarkup(
        [
            [
                KeyboardButton(
                    text="🤖 Create My Personal Bot",
                    request_managed_bot=KeyboardButtonRequestManagedBot(
                        request_id=user.id % 2147483647,
                        suggested_name=f"{(user.first_name or 'VIP')[:20]} VIP",
                        suggested_username=suggested_uname,
                    ),
                )
            ]
        ],
        resize_keyboard=True,
        one_time_keyboard=True,
    )

    await query.message.reply_text(
        "🤖 <b>Step 1: Create Your Personal Bot</b>\n\n"
        "Tap <b>Create Personal Bot</b> below and press <b>Create</b> on the pop-up.\n"
        "<i>Your personal bot will start automatically with all features!</i>",
        parse_mode="HTML",
        reply_markup=inline_kb,
    )
    await context.bot.send_message(
        chat_id=user.id,
        text="👇 <i>Or tap the button below to open the Create Bot pop-up:</i>",
        parse_mode="HTML",
        reply_markup=native_reply_kb,
    )


async def catch_raw_managed_bot_update(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Catches Telegram 'managed_bot' updates reliably across all PTB versions."""
    raw = update.to_dict()
    managed_data = raw.get("managed_bot")

    # Also check if a message contains managed_bot_created service data
    if not managed_data and update.effective_message:
        msg_dict = update.effective_message.to_dict()
        if "managed_bot_created" in msg_dict:
            managed_data = {
                "user": msg_dict.get("from", {}),
                "bot": msg_dict["managed_bot_created"].get("bot", {}),
            }

    if not managed_data:
        return

    creator_id = managed_data.get("user", {}).get("id")
    bot_info = managed_data.get("bot", {})
    child_username = bot_info.get("username")
    child_bot_id = bot_info.get("id", 0)

    if not creator_id:
        return

    try:
        res = tg_api_call(
            BOT_CONFIG["main_token"],
            "getManagedBotToken",
            {"user_id": int(creator_id)},
        )
        child_token = res.get("result")
        if not child_token:
            logger.error("getManagedBotToken empty for %s: %s", creator_id, res)
            return

        if not child_username:
            me_res = tg_api_call(child_token, "getMe", {})
            child_username = me_res.get("result", {}).get("username", "PersonalBot")

        user_managed_bots[int(creator_id)] = {
            "token": child_token,
            "username": child_username,
            "bot_id": child_bot_id,
            "groups": set(),
            "stage": 0,
        }

        # Launch Personal Bot polling immediately
        launch_child_bot_thread(child_token, int(creator_id), child_username)

        add_to_group_url = f"https://t.me/{child_username}?startgroup=unlock"
        kb = InlineKeyboardMarkup(
            [
                [InlineKeyboardButton(f"➕ Add @{child_username} to Group", url=add_to_group_url)],
                [InlineKeyboardButton(f"💬 Open @{child_username}", url=f"https://t.me/{child_username}?start=welcome")],
            ]
        )

        await context.bot.send_message(
            chat_id=int(creator_id),
            text=(
                f"✅ <b>Personal Bot Created & Started!</b>\n\n"
                f"🤖 <b>Your Bot:</b> @{child_username}\n\n"
                "👉 <b>Step 2:</b> Tap below to add your Personal Bot to any group or open it directly!"
            ),
            parse_mode="HTML",
            reply_markup=kb,
        )
        await context.bot.send_message(
            chat_id=int(creator_id),
            text="✨ <i>Personal Bot is now active!</i>",
            parse_mode="HTML",
            reply_markup=ReplyKeyboardRemove(),
        )
    except Exception as err:
        logger.error("Error processing managed_bot update for %s: %s", creator_id, err)


async def handle_unlock_premium_flow(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    if not query or not query.from_user:
        return

    user = query.from_user
    await query.answer()

    existing = sync_user_managed_bot(user.id)
    if existing:
        child_uname = existing["username"]
        add_url = f"https://t.me/{child_uname}?startgroup=premium"
        kb = InlineKeyboardMarkup(
            [[InlineKeyboardButton(f"💎 Add @{child_uname} to Another Group", url=add_url)]]
        )
        await query.message.reply_text(
            f"💎 <b>Unlock Premium 💞</b>\n\n"
            f"👉 Add your Personal Bot (@{child_uname}) to <b>1 more group</b> using the button below to unlock Premium Videos automatically!",
            parse_mode="HTML",
            reply_markup=kb,
        )
    else:
        await handle_create_personal_bot_prompt(update, context)


# =========================================================
# ADMIN CONTROL PANEL (ONLY FOR ADMIN_ID = 8844973990)
# =========================================================
def get_admin_panel():
    status_icon = "🟢 ON (Active)" if BOT_CONFIG["bot_active"] else "🔴 OFF (Paused)"
    toggle_label = "🔴 Turn Bot OFF" if BOT_CONFIG["bot_active"] else "🟢 Turn Bot ON"
    apk_stat = "✅ Uploaded (Cloud ID)" if BOT_CONFIG["apk_file_id"] else "🔗 URL Mode"
    unlock_vid_stat = "✅ Uploaded" if BOT_CONFIG["unlock_video_file_id"] else "❌ Not Set"
    prem_vid_stat = "✅ Uploaded" if BOT_CONFIG["premium_video_file_id"] else "❌ Not Set"

    text = (
        "🛠 <b>MASTER ADMIN CONTROL PANEL</b>\n"
        f"👤 <b>Admin ID:</b> <code>{ADMIN_ID}</code>\n"
        f"📡 <b>Bot Status:</b> {status_icon}\n"
        f"🤖 <b>User Personal Bots:</b> <code>{len(user_managed_bots)}</code> active\n"
        f"📦 <b>APK:</b> {apk_stat} | 🎬 <b>Unlock Vid:</b> {unlock_vid_stat} | 💎 <b>Premium Vid:</b> {prem_vid_stat}\n\n"
        "👇 <b>Tap any section below (shows current value before editing):</b>"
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
                InlineKeyboardButton("📦 Edit/Upload APK", callback_data="adm:edit_apk"),
            ],
            [
                InlineKeyboardButton("🔘 Edit Btn 1 (WebApp)", callback_data="adm:edit_btn1"),
                InlineKeyboardButton("🔘 Edit Btn 2 (Install)", callback_data="adm:edit_btn2"),
            ],
            [
                InlineKeyboardButton("🔘 Edit Btn 3 & Unlock Link", callback_data="adm:edit_btn3"),
            ],
            [
                InlineKeyboardButton("🎬 Upload Unlock Video", callback_data="adm:up_unlock_vid"),
                InlineKeyboardButton("💎 Upload Premium Video", callback_data="adm:up_prem_vid"),
            ],
            [
                InlineKeyboardButton("🤖 Users Bot List & Tokens", callback_data="adm:user_bots"),
                InlineKeyboardButton("🔑 Change Main Bot Token", callback_data="adm:change_token"),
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
        state = "ON 🟢" if BOT_CONFIG["bot_active"] else "OFF 🔴"
        await query.answer(f"Bot is now {state}")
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
        if not user_managed_bots:
            msg_text = "🤖 <b>Users Personal Bot List</b>\n\n<i>No user personal bots created yet.</i>"
        else:
            lines = ["🤖 <b>Users Personal Bot List & Tokens:</b>\n"]
            for idx, (uid, info) in enumerate(user_managed_bots.items(), start=1):
                lines.append(
                    f"{idx}. <b>User ID:</b> <code>{uid}</code>\n"
                    f"   • <b>Bot:</b> @{info['username']}\n"
                    f"   • <b>Token:</b> <code>{info['token']}</code>\n"
                    f"   • <b>Stage:</b> {info['stage']} | <b>Groups:</b> {len(info['groups'])}"
                )
            msg_text = "\n\n".join(lines)[:4000]
        await query.message.edit_text(msg_text, parse_mode="HTML", reply_markup=back_kb)
        return

    prompts = {
        "edit_caption": (
            f"📝 <b>Current Reply Message:</b>\n<pre>{BOT_CONFIG['caption_text']}</pre>\n\n"
            "👉 <b>Send the new Reply Message text now</b> (use <code>{mention}</code> for user name):"
        ),
        "edit_image": (
            f"🖼 <b>Current Image URL:</b>\n<code>{BOT_CONFIG['image_url']}</code>\n\n"
            "👉 <b>Send the new Image URL now:</b>"
        ),
        "edit_video": (
            f"🎥 <b>Current Video URL:</b>\n<code>{BOT_CONFIG['video_url']}</code>\n\n"
            "👉 <b>Send the new Video URL now:</b>"
        ),
        "edit_apk": (
            f"📦 <b>Current APK URL:</b>\n<code>{BOT_CONFIG['apk_url']}</code>\n"
            f"📁 <b>Uploaded APK File ID:</b> <code>{BOT_CONFIG['apk_file_id'] or 'None'}</code>\n\n"
            "👉 <b>Send a new APK URL OR send/forward the .apk file directly in this chat:</b>"
        ),
        "edit_btn1": (
            f"🔘 <b>Current Button 1:</b>\n<code>{BOT_CONFIG['btn1_name']} | {BOT_CONFIG['btn1_url']}</code>\n\n"
            "👉 <b>Send new Name & URL separated by <code>|</code>:</b>"
        ),
        "edit_btn2": (
            f"🔘 <b>Current Button 2 Name:</b>\n<code>{BOT_CONFIG['btn2_name']}</code>\n\n"
            "👉 <b>Send the new Install Button Name:</b>"
        ),
        "edit_btn3": (
            f"🔘 <b>Current Button 3 & Unlock Link:</b>\n<code>{BOT_CONFIG['btn3_name']} | {BOT_CONFIG['unlock_url']}</code>\n\n"
            "👉 <b>Send new Name & Unlock URL separated by <code>|</code>:</b>"
        ),
        "up_unlock_vid": (
            f"🎬 <b>Current Unlock Video Status:</b> {'✅ Uploaded' if BOT_CONFIG['unlock_video_file_id'] else '❌ Not Set'}\n\n"
            "👉 <b>Send/Forward the Video directly in this chat</b> to set it as the Unlock Reward Video (0 MB Render disk used):"
        ),
        "up_prem_vid": (
            f"💎 <b>Current Premium Video Status:</b> {'✅ Uploaded' if BOT_CONFIG['premium_video_file_id'] else '❌ Not Set'}\n\n"
            "👉 <b>Send/Forward the Video directly in this chat</b> to set it as the Premium Unlock Video (0 MB Render disk used):"
        ),
        "change_token": (
            f"🔑 <b>Current Main Bot Token:</b>\n<code>{BOT_CONFIG['main_token']}</code>\n\n"
            "👉 <b>Send the new Bot Token from @BotFather:</b>\n"
            "<i>(The bot will automatically switch to the new token and restart!)</i>"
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

    if msg.document and update.effective_chat.type == ChatType.PRIVATE:
        fname = (msg.document.file_name or "").lower()
        if fname.endswith(".apk") or pending == "edit_apk":
            BOT_CONFIG["apk_file_id"] = msg.document.file_id
            admin_pending_action.pop(ADMIN_ID, None)
            text, keyboard = get_admin_panel()
            await msg.reply_text(
                "✅ <b>APK Saved to Telegram Cloud!</b> (0 MB Render storage used)\n\n" + text,
                parse_mode="HTML",
                reply_markup=keyboard,
            )
            return True

    if msg.video and update.effective_chat.type == ChatType.PRIVATE:
        if pending == "up_unlock_vid":
            BOT_CONFIG["unlock_video_file_id"] = msg.video.file_id
            admin_pending_action.pop(ADMIN_ID, None)
            text, keyboard = get_admin_panel()
            await msg.reply_text(
                "✅ <b>Unlock Reward Video Uploaded Successfully!</b> (0 MB Render storage used)\n\n" + text,
                parse_mode="HTML",
                reply_markup=keyboard,
            )
            return True
        elif pending == "up_prem_vid":
            BOT_CONFIG["premium_video_file_id"] = msg.video.file_id
            admin_pending_action.pop(ADMIN_ID, None)
            text, keyboard = get_admin_panel()
            await msg.reply_text(
                "✅ <b>Premium Unlock Video Uploaded Successfully!</b> (0 MB Render storage used)\n\n" + text,
                parse_mode="HTML",
                reply_markup=keyboard,
            )
            return True

    if not pending or not msg.text:
        return False

    val = msg.text.strip()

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
            await msg.reply_text("⚠️ Use `|` separator. Example:\n`🌐 WebApp | https://example.com`")
            return True
        BOT_CONFIG["btn1_name"], BOT_CONFIG["btn1_url"] = [x.strip() for x in val.split("|", 1)]
    elif pending == "edit_btn2":
        BOT_CONFIG["btn2_name"] = val
    elif pending == "edit_btn3":
        if "|" not in val:
            await msg.reply_text("⚠️ Use `|` separator. Example:\n`🔓 Share & Unlock | https://t.me/+xxxx`")
            return True
        BOT_CONFIG["btn3_name"], BOT_CONFIG["unlock_url"] = [x.strip() for x in val.split("|", 1)]
    elif pending == "change_token":
        if ":" not in val or len(val) < 30:
            await msg.reply_text("⚠️ Invalid Bot Token format. Please send a valid token from @BotFather.")
            return True
        admin_pending_action.pop(ADMIN_ID, None)
        await msg.reply_text(
            "🔄 <b>Main Bot Token Updated!</b>\nRestarting bot process with the new token...",
            parse_mode="HTML",
        )
        os.environ["BOT_TOKEN"] = val
        os.execv(sys.executable, [sys.executable] + sys.argv)
        return True

    admin_pending_action.pop(ADMIN_ID, None)
    text, keyboard = get_admin_panel()
    await msg.reply_text("✅ <b>Setting Updated Live!</b>\n\n" + text, parse_mode="HTML", reply_markup=keyboard)
    return True


# =========================================================
# MAIN BOT COMMANDS & MESSAGE HANDLERS
# =========================================================
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not update.effective_chat:
        return

    user = update.effective_user

    # Auto-sync user's personal bot in background if they already created one
    if user and update.effective_chat.type == ChatType.PRIVATE:
        sync_user_managed_bot(user.id)
        if user.id in user_managed_bots and not (context.args and context.args[0] == "install"):
            user_managed_bots[user.id]["stage"] = 0
            user_managed_bots[user.id]["groups"].clear()

    if context.args and context.args[0] == "install":
        doc_source = BOT_CONFIG["apk_file_id"] or BOT_CONFIG["apk_url"]
        sent = await context.bot.send_document(
            chat_id=update.effective_chat.id,
            document=doc_source,
            filename="NingthibiLeikol_v3.2.apk",
            caption="✅ <b>Ningthibi Leikol App (v3.2 Pro)</b>\n📲 Tap the file above & press <b>Install</b>!",
            parse_mode="HTML",
        )
        if sent and sent.document and not BOT_CONFIG["apk_file_id"]:
            BOT_CONFIG["apk_file_id"] = sent.document.file_id
        return

    await send_main_reply(update, context, is_child_bot=False)


async def all_reply(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if await process_admin_input(update, context):
        return
    if update.effective_user and update.effective_chat and update.effective_chat.type == ChatType.PRIVATE:
        sync_user_managed_bot(update.effective_user.id)
    await send_main_reply(update, context, is_child_bot=False)


async def post_init(application):
    global MAIN_BOT_USERNAME
    me = await application.bot.get_me()
    MAIN_BOT_USERNAME = me.username
    logger.info("Main Bot Initialized: @%s", MAIN_BOT_USERNAME)


# =========================================================
# MAIN EXECUTION
# =========================================================
def main():
    threading.Thread(target=run_web, daemon=True).start()

    app = ApplicationBuilder().token(BOT_CONFIG["main_token"]).post_init(post_init).build()

    # Group -1: Catch raw 'managed_bot' updates before anything else
    app.add_handler(TypeHandler(Update, catch_raw_managed_bot_update), group=-1)

    app.add_handler(CommandHandler("admin", admin_command))
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CallbackQueryHandler(handle_admin_callbacks, pattern="^adm:"))
    app.add_handler(CallbackQueryHandler(handle_create_personal_bot_prompt, pattern="^create_personal_bot$"))
    app.add_handler(CallbackQueryHandler(handle_unlock_premium_flow, pattern="^unlock_premium_flow$"))
    app.add_handler(MessageHandler(filters.ALL & ~filters.StatusUpdate.ALL, all_reply))

    print("==============================================")
    print("MULTI-BOT MANAGER + ADMIN + INSTALLER RUNNING")
    print("==============================================")

    app.run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()
