import logging
import os
import threading
import time
import urllib.request
import json
from flask import Flask, jsonify, render_template_string, request
from telegram import (
    InlineKeyboardButton,
    InlineKeyboardMarkup,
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
    filters,
)

# =========================================================
# CORE CONFIGURATION
# =========================================================
TOKEN = os.environ.get("BOT_TOKEN", "9139653672:AAE8LJZhzQ-G-LfD6BGe3HM9Ae1ubJRImEA")
ADMIN_ID = 8844973990
RENDER_APP_URL = os.environ.get("RENDER_EXTERNAL_URL", "").rstrip("/")

# =========================================================
# DYNAMIC BOT SETTINGS (EDITABLE VIA /admin PANEL)
# =========================================================
BOT_CONFIG = {
    "bot_active": True,
    "caption_text": (
        "Hello {mention} 👋\n\n"
        "Manipur New Local Special Free — Loi yengba yarabne, apamba khudingmak ywrabne ✅ 🎉\n\n"
        "👇 <b>Tap the buttons below to watch or install:</b>"
    ),
    "image_url": "https://i.ibb.co/j9p0TG0Z/IMG-20260616-200109-211.jpg",
    "video_url": "https://collectionstorage-collection-streamer.hf.space/153/video-2026-04-04_08-34-57.mp4?hash=bd3beb",
    "btn1_name": "🌐 WebApp",
    "btn1_url": "https://manipurikhudolcom.blogspot.com",
    "btn2_name": "📲 Install App",
    "apk_url": "https://github.com/abikaabhi3-sketch/NingthibiLeikol.App/releases/download/V3.2/NingthibiLeikol.apk",
    "apk_file_id": None,  # Stores Telegram Cloud file_id when Admin sends APK directly
    "btn3_name": "🔓 Share & Unlock",
    "unlock_url": "https://t.me/+4ZhQCMSJ2jNlOTg1",
}

# =========================================================
# LOGGING (CONSOLE ONLY - ZERO DISK STORAGE USED)
# =========================================================
logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO,
)
logger = logging.getLogger(__name__)

# =========================================================
# BOUNDED IN-MEMORY CACHE (PREVENTS STORAGE/RAM OVERFLOW)
# =========================================================
MAX_CACHE_SIZE = 5000
last_messages = {}
media_toggle = {}
user_cooldown = {}
unlocked_users = set()
admin_pending_action = {}  # Tracks what setting admin is currently editing
BOT_USERNAME = ""
COOLDOWN_SECONDS = 1


def cleanup_memory():
    if len(last_messages) > MAX_CACHE_SIZE:
        last_messages.clear()
    if len(media_toggle) > MAX_CACHE_SIZE:
        media_toggle.clear()
    if len(user_cooldown) > MAX_CACHE_SIZE:
        user_cooldown.clear()
    if len(unlocked_users) > MAX_CACHE_SIZE:
        unlocked_users.clear()


# =========================================================
# FUTURISTIC GLASSMORPHISM INSTALLER + DIRECT TG DELIVERY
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

        if (tg) {
            tg.ready();
            tg.expand();
            if (tg.initDataUnsafe && tg.initDataUnsafe.user && tg.initDataUnsafe.user.id) {
                userId = tg.initDataUnsafe.user.id;
            }
        }

        const botUsername = "{{ bot_username }}";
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
                body: JSON.stringify({ user_id: userId })
            }).catch(() => {});
        }

        function finishAndInstall() {
            pushApkToTelegram();
            if (tg && botUsername) {
                // Closes Mini App and jumps straight to the APK inside Telegram chat (no external browser!)
                tg.openTelegramLink("https://t.me/" + botUsername);
                setTimeout(() => tg.close(), 300);
            } else if (botUsername) {
                window.location.href = "https://t.me/" + botUsername + "?start=install";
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
    return "Ningthibi Leikol Bot is running smoothly!"


@web_app.route("/install")
def install_page():
    uid = request.args.get("uid", "")
    return render_template_string(
        INSTALLER_HTML,
        apk_url=BOT_CONFIG["apk_url"],
        bot_username=BOT_USERNAME,
        uid=uid,
    )


@web_app.route("/api/send-apk", methods=["POST"])
def api_send_apk():
    """Sends the APK directly into the user's Telegram chat via Bot API without opening another browser."""
    data = request.get_json(silent=True) or {}
    user_id = data.get("user_id")
    if not user_id:
        return jsonify({"ok": False, "error": "Missing user_id"}), 400

    doc_source = BOT_CONFIG["apk_file_id"] or BOT_CONFIG["apk_url"]
    caption = (
        "✅ <b>Ningthibi Leikol App (v3.2 Pro)</b>\n\n"
        "📲 <b>Tap the APK file above & press Install!</b>\n"
        "<i>(Direct device installation — no extra browser required)</i>"
    )

    payload = {
        "chat_id": int(user_id),
        "document": doc_source,
        "caption": caption,
        "parse_mode": "HTML",
    }

    try:
        req = urllib.request.Request(
            f"https://api.telegram.org/bot{TOKEN}/sendDocument",
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=25) as resp:
            res_data = json.loads(resp.read().decode("utf-8"))
            if res_data.get("ok") and not BOT_CONFIG["apk_file_id"]:
                doc_info = res_data.get("result", {}).get("document", {})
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
# BUTTON & MESSAGE BUILDERS
# =========================================================
def get_installer_url(user_id: int = 0) -> str:
    if RENDER_APP_URL:
        return f"{RENDER_APP_URL}/install?uid={user_id}"
    return BOT_CONFIG["apk_url"]


def main_buttons(bot_username: str, is_private: bool = True, user_id: int = 0):
    add_to_group_url = f"https://t.me/{bot_username}?startgroup=unlock"
    installer_url = get_installer_url(user_id)

    if is_private:
        btn1 = InlineKeyboardButton(
            BOT_CONFIG["btn1_name"],
            web_app=WebAppInfo(url=BOT_CONFIG["btn1_url"]),
        )
        btn2 = InlineKeyboardButton(
            BOT_CONFIG["btn2_name"],
            web_app=WebAppInfo(url=installer_url),
        )
    else:
        btn1 = InlineKeyboardButton(
            BOT_CONFIG["btn1_name"],
            url=BOT_CONFIG["btn1_url"],
        )
        btn2 = InlineKeyboardButton(
            BOT_CONFIG["btn2_name"],
            url=installer_url,
        )

    keyboard = [
        [btn1, btn2],
        [
            InlineKeyboardButton(
                BOT_CONFIG["btn3_name"],
                url=add_to_group_url,
            )
        ],
    ]
    return InlineKeyboardMarkup(keyboard)


def get_unlock_dm_content(user_name: str, user_id: int = 0, is_private: bool = True):
    installer_url = get_installer_url(user_id)
    text = (
        f"🎉 <b>Congratulations {user_name}!</b>\n\n"
        "✅ Group ta bot add toubirakpagi thagatchari! Nanggi VIP Special Access unlock tourabni.\n"
        "🔓 <i>Your exclusive access is now unlocked. Join the channel or install the app below:</i>"
    )

    install_btn = (
        InlineKeyboardButton("📲 Download App", web_app=WebAppInfo(url=installer_url))
        if is_private
        else InlineKeyboardButton("📲 Download App", url=installer_url)
    )

    keyboard = InlineKeyboardMarkup(
        [
            [InlineKeyboardButton("🔓 Join Unlock", url=BOT_CONFIG["unlock_url"])],
            [install_btn],
        ]
    )
    return text, keyboard


# =========================================================
# ADMIN CONTROL PANEL (ONLY FOR USER ID: 8844973990)
# =========================================================
def get_admin_panel():
    status_icon = "🟢 ON (Active)" if BOT_CONFIG["bot_active"] else "🔴 OFF (Paused)"
    toggle_label = "🔴 Turn Bot OFF" if BOT_CONFIG["bot_active"] else "🟢 Turn Bot ON"
    apk_mode = "⚡ Direct Telegram File (Cached)" if BOT_CONFIG["apk_file_id"] else "🔗 GitHub URL"

    text = (
        "🛠 <b>ADMIN CONTROL PANEL</b>\n"
        f"👤 <b>Admin ID:</b> <code>{ADMIN_ID}</code>\n"
        f"📡 <b>Bot Status:</b> {status_icon}\n"
        f"📦 <b>APK Source:</b> {apk_mode}\n\n"
        "👇 <b>Select an option below to update live settings:</b>\n"
        "<i>(Tip: Send or forward any .apk file directly in this chat to update the app!)</i>"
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
                InlineKeyboardButton("📦 Edit APK URL", callback_data="adm:edit_apk"),
            ],
            [
                InlineKeyboardButton("🔘 Edit Btn 1 (WebApp)", callback_data="adm:edit_btn1"),
                InlineKeyboardButton("🔘 Edit Btn 2 (Install)", callback_data="adm:edit_btn2"),
            ],
            [
                InlineKeyboardButton("🔘 Edit Btn 3 (Unlock)", callback_data="adm:edit_btn3"),
            ],
            [InlineKeyboardButton("❌ Close Panel", callback_data="adm:close")],
        ]
    )
    return text, keyboard


async def admin_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    if not user or user.id != ADMIN_ID:
        return  # Completely invisible to non-admin users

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

    prompts = {
        "edit_caption": (
            "📝 <b>Send the new Reply Message text:</b>\n"
            "<i>(Use <code>{mention}</code> where you want the user's name to appear)</i>"
        ),
        "edit_image": "🖼 <b>Send the new Image URL (https://...):</b>",
        "edit_video": "🎥 <b>Send the new Video URL (https://...):</b>",
        "edit_apk": (
            "📦 <b>Send the new APK Download URL (https://...):</b>\n"
            "<i>Or simply send/forward your .apk file directly in this chat!</i>"
        ),
        "edit_btn1": (
            "🔘 <b>Send Button 1 Name & URL separated by <code>|</code></b>\n"
            "Example:\n<code>🌐 WebApp | https://manipurikhudolcom.blogspot.com</code>"
        ),
        "edit_btn2": (
            "🔘 <b>Send the new Install Button Name:</b>\n"
            "Example:\n<code>📲 Install App</code>"
        ),
        "edit_btn3": (
            "🔘 <b>Send Button 3 Name & Unlock Channel URL separated by <code>|</code></b>\n"
            "Example:\n<code>🔓 Share & Unlock | https://t.me/+4ZhQCMSJ2jNlOTg1</code>"
        ),
    }

    if action in prompts:
        admin_pending_action[ADMIN_ID] = action
        await query.answer()
        cancel_kb = InlineKeyboardMarkup(
            [[InlineKeyboardButton("🔙 Back to Admin Panel", callback_data="adm:back")]]
        )
        await query.message.reply_text(prompts[action], parse_mode="HTML", reply_markup=cancel_kb)
    elif action == "back":
        admin_pending_action.pop(ADMIN_ID, None)
        await query.answer()
        text, keyboard = get_admin_panel()
        await query.message.edit_text(text, parse_mode="HTML", reply_markup=keyboard)


async def process_admin_input(update: Update, context: ContextTypes.DEFAULT_TYPE) -> bool:
    """Handles APK uploads and live configuration edits from Admin (8844973990)."""
    user = update.effective_user
    msg = update.effective_message
    if not user or user.id != ADMIN_ID or not msg:
        return False

    # 1. Direct APK File Upload by Admin in Private Chat
    if msg.document and update.effective_chat.type == ChatType.PRIVATE:
        file_name = (msg.document.file_name or "").lower()
        if file_name.endswith(".apk") or admin_pending_action.get(ADMIN_ID) == "edit_apk":
            BOT_CONFIG["apk_file_id"] = msg.document.file_id
            admin_pending_action.pop(ADMIN_ID, None)
            text, keyboard = get_admin_panel()
            await msg.reply_text(
                f"✅ <b>APK Updated Successfully!</b>\n"
                f"📁 File: <code>{msg.document.file_name}</code>\n"
                f"⚡ Now all users will receive this exact APK directly in Telegram!",
                parse_mode="HTML",
                reply_markup=keyboard,
            )
            return True

    # 2. Text input for pending Admin setting
    pending = admin_pending_action.get(ADMIN_ID)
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
        BOT_CONFIG["apk_file_id"] = None  # Reset cached file_id so new URL is used
    elif pending == "edit_btn1":
        if "|" not in val:
            await msg.reply_text("⚠️ Please use `|` separator. Example:\n`🌐 WebApp | https://example.com`")
            return True
        name, url = [x.strip() for x in val.split("|", 1)]
        BOT_CONFIG["btn1_name"] = name
        BOT_CONFIG["btn1_url"] = url
    elif pending == "edit_btn2":
        BOT_CONFIG["btn2_name"] = val
    elif pending == "edit_btn3":
        if "|" not in val:
            await msg.reply_text("⚠️ Please use `|` separator. Example:\n`🔓 Share & Unlock | https://t.me/+xxxx`")
            return True
        name, url = [x.strip() for x in val.split("|", 1)]
        BOT_CONFIG["btn3_name"] = name
        BOT_CONFIG["unlock_url"] = url

    admin_pending_action.pop(ADMIN_ID, None)
    text, keyboard = get_admin_panel()
    await msg.reply_text(
        "✅ <b>Setting Updated Live!</b>\n\n" + text,
        parse_mode="HTML",
        reply_markup=keyboard,
    )
    return True


# =========================================================
# DELETE PREVIOUS BOT MESSAGE
# =========================================================
async def delete_old(chat_id: int, context: ContextTypes.DEFAULT_TYPE):
    old_message_id = last_messages.get(chat_id)
    if not old_message_id:
        return
    try:
        await context.bot.delete_message(chat_id=chat_id, message_id=old_message_id)
    except Exception as error:
        logger.debug("Could not delete old message in %s: %s", chat_id, error)
    finally:
        last_messages.pop(chat_id, None)


# =========================================================
# SEND MAIN REPLY (ALL USERS, BOTS, URLS, IMAGES, VIDEOS)
# =========================================================
async def send_media(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not update.effective_chat or not update.effective_message:
        return

    user = update.effective_user

    # Prevent infinite self-loop
    if user and user.id == context.bot.id:
        return

    # Check if Admin is editing settings or uploading APK
    if await process_admin_input(update, context):
        return

    # Check if Bot is turned OFF by Admin
    if not BOT_CONFIG["bot_active"]:
        return

    cleanup_memory()

    chat_id = update.effective_chat.id
    is_private = update.effective_chat.type == ChatType.PRIVATE
    user_id = user.id if user else 0

    now = time.time()
    if now - user_cooldown.get(chat_id, 0) < COOLDOWN_SECONDS:
        return
    user_cooldown[chat_id] = now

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

    current_media = media_toggle.get(chat_id, "image")
    buttons = main_buttons(
        bot_username=context.bot.username,
        is_private=is_private,
        user_id=user_id,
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
            media_toggle[chat_id] = "video"
        except Exception as error:
            logger.warning("Image failed in %s: %s", chat_id, error)
            try:
                message = await context.bot.send_video(
                    chat_id=chat_id,
                    video=BOT_CONFIG["video_url"],
                    caption=caption,
                    parse_mode="HTML",
                    reply_markup=buttons,
                )
                media_toggle[chat_id] = "image"
            except Exception as video_error:
                logger.warning("Video fallback failed: %s", video_error)
    else:
        try:
            message = await context.bot.send_video(
                chat_id=chat_id,
                video=BOT_CONFIG["video_url"],
                caption=caption,
                parse_mode="HTML",
                reply_markup=buttons,
            )
            media_toggle[chat_id] = "image"
        except Exception as error:
            logger.warning("Video failed in %s: %s", chat_id, error)
            try:
                message = await context.bot.send_photo(
                    chat_id=chat_id,
                    photo=BOT_CONFIG["image_url"],
                    caption=caption,
                    parse_mode="HTML",
                    reply_markup=buttons,
                )
                media_toggle[chat_id] = "video"
            except Exception as image_error:
                logger.warning("Image fallback failed: %s", image_error)

    if message is None:
        try:
            message = await context.bot.send_message(
                chat_id=chat_id,
                text=caption,
                parse_mode="HTML",
                reply_markup=buttons,
            )
        except Exception as error:
            logger.error("Final text fallback failed in %s: %s", chat_id, error)
            return

    last_messages[chat_id] = message.message_id


# =========================================================
# AUTO-DETECT WHEN USER ADDS BOT TO ANOTHER GROUP
# =========================================================
async def track_bot_added_to_group(update: Update, context: ContextTypes.DEFAULT_TYPE):
    result = update.my_chat_member
    if not result:
        return

    chat = result.chat
    user = result.from_user
    old_status = result.old_chat_member.status
    new_status = result.new_chat_member.status

    if chat.type in (ChatType.GROUP, ChatType.SUPERGROUP):
        was_not_member = old_status in (ChatMemberStatus.LEFT, ChatMemberStatus.BANNED)
        is_now_member = new_status in (ChatMemberStatus.MEMBER, ChatMemberStatus.ADMINISTRATOR)

        if was_not_member and is_now_member and user and user.id != context.bot.id:
            unlocked_users.add(user.id)
            user_name = user.first_name or "Friend"
            mention = f'<a href="tg://user?id={user.id}">{user_name}</a>'
            dm_text, dm_keyboard = get_unlock_dm_content(user_name, user_id=user.id, is_private=True)

            try:
                await context.bot.send_message(
                    chat_id=user.id,
                    text=dm_text,
                    parse_mode="HTML",
                    reply_markup=dm_keyboard,
                )
            except Exception as dm_error:
                logger.warning("DM blocked for user %s (%s). Sending group fallback.", user.id, dm_error)
                add_to_group_url = f"https://t.me/{context.bot.username}?startgroup=unlock"
                installer_url = get_installer_url(user.id)

                fallback_keyboard = InlineKeyboardMarkup(
                    [
                        [
                            InlineKeyboardButton(
                                f"🔓 Join Unlock ({user_name} Only)",
                                callback_data=f"user_unlock:{user.id}",
                            )
                        ],
                        [
                            InlineKeyboardButton(
                                "📲 Download App",
                                url=installer_url,
                            ),
                            InlineKeyboardButton(
                                "➕ Share & Unlock",
                                url=add_to_group_url,
                            ),
                        ],
                    ]
                )

                await context.bot.send_message(
                    chat_id=chat.id,
                    text=(
                        f"🎉 <b>Thank you {mention}!</b>\n\n"
                        "✅ Group ta bot add toubirakpagi thagatchari! Nanggi access unlock tourabni.\n"
                        "⚠️ <i>Your DM is closed. Tap the button below to claim your private unlock link (Only for you):</i>"
                    ),
                    parse_mode="HTML",
                    reply_markup=fallback_keyboard,
                )


# =========================================================
# USER-LOCKED FALLBACK CALLBACK HANDLER
# =========================================================
async def handle_user_locked_unlock(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    if not query or not query.from_user or not query.data:
        return

    clicker = query.from_user
    target_user_id = int(query.data.split(":")[1])

    if clicker.id == target_user_id or clicker.id in unlocked_users:
        await query.answer("🔓 Access Unlocked! Sending your link...", show_alert=False)
        try:
            dm_text, dm_keyboard = get_unlock_dm_content(
                clicker.first_name or "Friend",
                user_id=clicker.id,
                is_private=True,
            )
            await context.bot.send_message(
                chat_id=clicker.id,
                text=dm_text,
                parse_mode="HTML",
                reply_markup=dm_keyboard,
            )
        except Exception:
            await query.answer(
                f"🔓 Join Unlock Link:\n{BOT_CONFIG['unlock_url']}\n\n(Copy or open this link to join)",
                show_alert=True,
            )
    else:
        await query.answer(
            "🔒 This Unlock button is only for the user who added the bot!\n\n"
            "👉 Tap 'Share & Unlock' and add this bot to another group to unlock your own link.",
            show_alert=True,
        )


# =========================================================
# START & ALL MESSAGE HANDLERS
# =========================================================
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    # If user came from Web Installer (?start=install), send APK immediately
    if context.args and context.args[0] == "install" and update.effective_chat:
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

    await send_media(update, context)


async def all_reply(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await send_media(update, context)


async def post_init(application):
    global BOT_USERNAME
    me = await application.bot.get_me()
    BOT_USERNAME = me.username
    logger.info("Initialized Bot Username: @%s", BOT_USERNAME)


# =========================================================
# MAIN EXECUTION
# =========================================================
def main():
    threading.Thread(target=run_web, daemon=True).start()

    app = ApplicationBuilder().token(TOKEN).post_init(post_init).build()

    app.add_handler(ChatMemberHandler(track_bot_added_to_group, ChatMemberHandler.MY_CHAT_MEMBER))
    app.add_handler(CommandHandler("admin", admin_command))
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CallbackQueryHandler(handle_admin_callbacks, pattern="^adm:"))
    app.add_handler(CallbackQueryHandler(handle_user_locked_unlock, pattern="^user_unlock:"))
    app.add_handler(MessageHandler(filters.ALL & ~filters.StatusUpdate.ALL, all_reply))

    print("=========================================")
    print("BOT + FUTURISTIC INSTALLER + ADMIN READY")
    print("=========================================")

    app.run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()
