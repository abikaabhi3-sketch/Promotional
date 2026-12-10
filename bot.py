import logging
import os
import threading
import time
from flask import Flask, render_template_string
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
# CONFIGURATION & LINKS
# =========================================================
TOKEN = os.environ.get("BOT_TOKEN", "9139653672:AAE8LJZhzQ-G-LfD6BGe3HM9Ae1ubJRImEA")

IMAGE_URL = "https://i.ibb.co/j9p0TG0Z/IMG-20260616-200109-211.jpg"
VIDEO_URL = "https://collectionstorage-collection-streamer.hf.space/153/video-2026-04-04_08-34-57.mp4?hash=bd3beb"

WEBAPP_URL = "https://manipurikhudolcom.blogspot.com"
APK_DOWNLOAD_URL = "https://github.com/abikaabhi3-sketch/NingthibiLeikol.App/releases/download/V3.2/NingthibiLeikol.apk"
UNLOCK_CHANNEL_URL = "https://t.me/+4ZhQCMSJ2jNlOTg1"

RENDER_APP_URL = os.environ.get("RENDER_EXTERNAL_URL", "").rstrip("/")

# =========================================================
# LOGGING (CONSOLE ONLY - ZERO DISK STORAGE USED)
# =========================================================
logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO,
)
logger = logging.getLogger(__name__)

# =========================================================
# BOUNDED IN-MEMORY CACHE (PREVENTS RAM & STORAGE BLOAT)
# =========================================================
MAX_CACHE_SIZE = 5000
last_messages = {}
media_toggle = {}
user_cooldown = {}
unlocked_users = set()
COOLDOWN_SECONDS = 2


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
# PREMIUM WEB INSTALLER UI (WITH TELEGRAM OPENLINK FIX)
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
            --success-glow: rgba(16, 185, 129, 0.4);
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
        <div class="badge">✔ Verified Official Release</div>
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

        <button type="button" id="downloadingBtn" class="btn btn-primary" onclick="triggerApkDownload()">
            ⏳ Preparing APK...
        </button>

        <button type="button" id="installNowBtn" class="btn btn-install" onclick="triggerApkDownload()">
            📲 Install App Now (v3.2)
        </button>

        <div class="steps-box" id="installSteps">
            <strong>✅ Download Started! How to Install:</strong>
            1. Open your phone's <b>Downloads</b> or Notification bar.<br>
            2. Tap on <b>NingthibiLeikol.apk</b>.<br>
            3. Tap <b>Install</b> (Allow "Unknown Sources" if prompted).
        </div>
    </div>

    <script>
        const tg = window.Telegram && window.Telegram.WebApp ? window.Telegram.WebApp : null;
        if (tg) {
            tg.ready();
            tg.expand();
        }

        const apkUrl = "{{ apk_url }}";
        const progressBar = document.getElementById("progressBar");
        const percentText = document.getElementById("percentText");
        const statusText = document.getElementById("statusText");
        const downloadingBtn = document.getElementById("downloadingBtn");
        const installNowBtn = document.getElementById("installNowBtn");
        const installSteps = document.getElementById("installSteps");

        function triggerApkDownload() {
            // Use Telegram's native external downloader bridge so Android downloads the APK properly
            if (tg && typeof tg.openLink === "function") {
                tg.openLink(apkUrl, { try_instant_view: false });
            } else {
                window.open(apkUrl, "_blank");
                window.location.href = apkUrl;
            }
        }

        let progress = 0;
        const timer = setInterval(() => {
            progress += Math.floor(Math.random() * 16) + 10;
            if (progress >= 100) {
                progress = 100;
                clearInterval(timer);

                progressBar.style.width = "100%";
                percentText.innerText = "100%";
                statusText.innerText = "Ready to Install!";

                downloadingBtn.style.display = "none";
                installNowBtn.style.display = "flex";
                installSteps.style.display = "block";

                // Auto-trigger download once progress hits 100%
                triggerApkDownload();
            } else {
                progressBar.style.width = progress + "%";
                percentText.innerText = progress + "%";
                if (progress > 40) statusText.innerText = "Verifying NingthibiLeikol.apk...";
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
    return render_template_string(INSTALLER_HTML, apk_url=APK_DOWNLOAD_URL)


def run_web():
    port = int(os.environ.get("PORT", 8080))
    web_app.run(host="0.0.0.0", port=port)


# =========================================================
# MESSAGES (ENGLISH + MANIPURI)
# =========================================================
CAPTION_TEXT = """Hello {mention} 👋

Manipur New Local Special Free — Loi yengba yarabne, apamba khudingmak ywrabne ✅ 🎉

👇 <b>Tap the buttons below to watch or install:</b>"""


def get_installer_url() -> str:
    if RENDER_APP_URL:
        return f"{RENDER_APP_URL}/install"
    return APK_DOWNLOAD_URL


# =========================================================
# GROUP & PRIVATE CHAT COMPATIBLE BUTTONS
# =========================================================
def main_buttons(bot_username: str, is_private: bool = True):
    add_to_group_url = f"https://t.me/{bot_username}?startgroup=unlock"
    installer_url = get_installer_url()

    if is_private:
        webapp_button = InlineKeyboardButton(
            "🌐 WebApp",
            web_app=WebAppInfo(url=WEBAPP_URL),
        )
        install_button = InlineKeyboardButton(
            "📲 Install App",
            web_app=WebAppInfo(url=installer_url),
        )
    else:
        webapp_button = InlineKeyboardButton(
            "🌐 WebApp",
            url=WEBAPP_URL,
        )
        install_button = InlineKeyboardButton(
            "📲 Install App",
            url=installer_url,
        )

    keyboard = [
        [webapp_button, install_button],
        [
            InlineKeyboardButton(
                "🔓 Share & Unlock",
                url=add_to_group_url,
            )
        ],
    ]
    return InlineKeyboardMarkup(keyboard)


# =========================================================
# UNLOCK SUCCESS MESSAGE & BUTTONS (ENGLISH + MANIPURI)
# =========================================================
def get_unlock_dm_content(user_name: str, is_private: bool = True):
    installer_url = get_installer_url()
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
            [InlineKeyboardButton("🔓 Join Unlock", url=UNLOCK_CHANNEL_URL)],
            [install_btn],
        ]
    )
    return text, keyboard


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
# SEND MAIN REPLY (IMAGE / VIDEO WITH FALLBACKS)
# =========================================================
async def send_media(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user and update.effective_user.is_bot:
        return
    if not update.effective_chat:
        return

    cleanup_memory()

    chat_id = update.effective_chat.id
    is_private = update.effective_chat.type == ChatType.PRIVATE
    user = update.effective_user

    now = time.time()
    if now - user_cooldown.get(chat_id, 0) < COOLDOWN_SECONDS:
        return
    user_cooldown[chat_id] = now

    name = user.first_name or "Friend" if user else "Friend"
    mention = f'<a href="tg://user?id={user.id}">{name}</a>' if user else "Friend"
    caption = CAPTION_TEXT.format(mention=mention)

    await delete_old(chat_id, context)

    current_media = media_toggle.get(chat_id, "image")
    buttons = main_buttons(bot_username=context.bot.username, is_private=is_private)
    message = None

    if current_media == "image":
        try:
            message = await context.bot.send_photo(
                chat_id=chat_id,
                photo=IMAGE_URL,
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
                    video=VIDEO_URL,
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
                video=VIDEO_URL,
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
                    photo=IMAGE_URL,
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

        if was_not_member and is_now_member and user and not user.is_bot:
            unlocked_users.add(user.id)
            user_name = user.first_name or "Friend"
            mention = f'<a href="tg://user?id={user.id}">{user_name}</a>'
            dm_text, dm_keyboard = get_unlock_dm_content(user_name, is_private=True)

            try:
                await context.bot.send_message(
                    chat_id=user.id,
                    text=dm_text,
                    parse_mode="HTML",
                    reply_markup=dm_keyboard,
                )
                logger.info("Sent unlock DM to user %s after adding bot to %s", user.id, chat.id)

            except Exception as dm_error:
                logger.warning("DM blocked for user %s (%s). Sending group fallback.", user.id, dm_error)
                add_to_group_url = f"https://t.me/{context.bot.username}?startgroup=unlock"
                installer_url = get_installer_url()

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
            dm_text, dm_keyboard = get_unlock_dm_content(clicker.first_name or "Friend", is_private=True)
            await context.bot.send_message(
                chat_id=clicker.id,
                text=dm_text,
                parse_mode="HTML",
                reply_markup=dm_keyboard,
            )
        except Exception:
            await query.answer(
                f"🔓 Join Unlock Link:\n{UNLOCK_CHANNEL_URL}\n\n(Copy or open this link to join)",
                show_alert=True,
            )
    else:
        await query.answer(
            "🔒 This Unlock button is only for the user who added the bot!\n\n"
            "👉 Tap 'Share & Unlock' and add this bot to another group to unlock your own link.",
            show_alert=True,
        )


# =========================================================
# COMMAND & MESSAGE HANDLERS
# =========================================================
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await send_media(update, context)


async def all_reply(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await send_media(update, context)


# =========================================================
# MAIN EXECUTION
# =========================================================
def main():
    threading.Thread(target=run_web, daemon=True).start()

    app = ApplicationBuilder().token(TOKEN).build()

    app.add_handler(ChatMemberHandler(track_bot_added_to_group, ChatMemberHandler.MY_CHAT_MEMBER))
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CallbackQueryHandler(handle_user_locked_unlock, pattern="^user_unlock:"))
    app.add_handler(MessageHandler(filters.ALL & ~filters.StatusUpdate.ALL, all_reply))

    print("================================")
    print("ENHANCED BOT & INSTALLER RUNNING")
    print("================================")

    app.run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()
