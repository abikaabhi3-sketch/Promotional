import logging
import os
import threading
import time
from flask import Flask
from telegram import (
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Update,
    WebAppInfo,
)
from telegram.constants import ChatType
from telegram.ext import (
    ApplicationBuilder,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)

# =========================================================
# DUMMY WEB SERVER FOR RENDER (FREE TIER)
# =========================================================
web_app = Flask(__name__)

@web_app.route("/")
def home():
    return "Bot is alive and running smoothly!"

def run_web():
    port = int(os.environ.get("PORT", 8080))
    web_app.run(host="0.0.0.0", port=port)

# =========================================================
# CONFIGURATION & LINKS
# =========================================================
TOKEN = os.environ.get("BOT_TOKEN", "9139653672:AAE8LJZhzQ-G-LfD6BGe3HM9Ae1ubJRImEA")

IMAGE_URL = "https://i.ibb.co/j9p0TG0Z/IMG-20260616-200109-211.jpg"
VIDEO_URL = "https://collectionstorage-collection-streamer.hf.space/153/video-2026-04-04_08-34-57.mp4?hash=bd3beb"

WEBAPP_URL = "https://manipurikhudolcom.blogspot.com"
APK_DOWNLOAD_URL = "https://github.com/abikaabhi3-sketch/NingthibiLeikol.App/releases/download/V3.2/NingthibiLeikol.apk"
SHARE_LINK = "https://t.me/+4ZhQCMSJ2jNlOTg1"

# =========================================================
# LOGGING
# =========================================================
logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO,
)
logger = logging.getLogger(__name__)

# =========================================================
# MEMORY & ANTI-SPAM COOLDOWN
# =========================================================
last_messages = {}
media_toggle = {}
user_cooldown = {}
COOLDOWN_SECONDS = 2

CAPTION_TEXT = """Hello {mention} 👋

Manipur New Local Special Free Loi yengba yarabne apmba khudingmk ywrabne ✅ 🎉

👇 <b>Niche diye gaye buttons ka use karein:</b>"""

# =========================================================
# GROUP & PRIVATE CHAT COMPATIBLE BUTTONS
# =========================================================
def main_buttons(is_private: bool = True):
    share_text = "Manipur New Local Special Free Loi yengba yarabne! Join now 👇"
    encoded_share_url = f"https://t.me/share/url?url={SHARE_LINK}&text={share_text}"

    # Private chat mein Mini App (WebAppInfo), Group mein standard URL button
    if is_private:
        webapp_button = InlineKeyboardButton(
            "🌐 WebApp",
            web_app=WebAppInfo(url=WEBAPP_URL),
        )
    else:
        webapp_button = InlineKeyboardButton(
            "🌐 WebApp",
            url=WEBAPP_URL,
        )

    keyboard = [
        [
            webapp_button,
            InlineKeyboardButton(
                "📲 Install App",
                callback_data="install_apk",
            ),
        ],
        [
            InlineKeyboardButton(
                "🔓 Share & Unlock",
                url=encoded_share_url,
            )
        ],
    ]
    return InlineKeyboardMarkup(keyboard)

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
# SEND IMAGE / VIDEO WITH FALLBACKS
# =========================================================
async def send_media(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user and update.effective_user.is_bot:
        return
    if not update.effective_chat:
        return

    chat_id = update.effective_chat.id
    is_private = update.effective_chat.type == ChatType.PRIVATE
    user = update.effective_user

    # Anti-spam cooldown check
    now = time.time()
    if now - user_cooldown.get(chat_id, 0) < COOLDOWN_SECONDS:
        return
    user_cooldown[chat_id] = now

    name = user.first_name or "Friend" if user else "Friend"
    mention = f'<a href="tg://user?id={user.id}">{name}</a>' if user else "Friend"
    caption = CAPTION_TEXT.format(mention=mention)

    await delete_old(chat_id, context)

    current_media = media_toggle.get(chat_id, "image")
    buttons = main_buttons(is_private=is_private)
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
# DIRECT IN-CHAT APK INSTALLER HANDLER
# =========================================================
async def handle_apk_install(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    if not query or not query.message:
        return

    chat_id = query.message.chat_id
    await query.answer("📲 App file Telegram mein bheja ja raha hai...", show_alert=False)

    status_msg = await context.bot.send_message(
        chat_id=chat_id,
        text="⏳ <b>NingthibiLeikol v3.2 APK</b> taiyar ho raha hai... Kripya intezar karein.",
        parse_mode="HTML",
    )

    try:
        await context.bot.send_document(
            chat_id=chat_id,
            document=APK_DOWNLOAD_URL,
            filename="NingthibiLeikol_v3.2.apk",
            caption=(
                "✅ <b>NingthibiLeikol App (v3.2)</b>\n\n"
                "📥 Is file par tap karke direct apne phone mein <b>Install</b> karein!"
            ),
            parse_mode="HTML",
        )
        await status_msg.delete()

    except Exception as error:
        logger.error("Direct APK send failed: %s", error)
        fallback_btn = InlineKeyboardMarkup(
            [[InlineKeyboardButton("⬇️ Direct Download APK", url=APK_DOWNLOAD_URL)]]
        )
        await status_msg.edit_text(
            "⚠️ Direct chat transfer mein samay lag raha hai. Niche button se download karein:",
            reply_markup=fallback_btn,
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
    # Start Render dummy web server
    threading.Thread(target=run_web, daemon=True).start()

    app = ApplicationBuilder().token(TOKEN).build()

    app.add_handler(CommandHandler("start", start))
    app.add_handler(CallbackQueryHandler(handle_apk_install, pattern="^install_apk$"))
    app.add_handler(MessageHandler(filters.ALL & ~filters.StatusUpdate.ALL, all_reply))

    print("================================")
    print("ENHANCED BOT IS RUNNING")
    print("================================")

    app.run_polling(allowed_updates=Update.ALL_TYPES)

if __name__ == "__main__":
    main()
