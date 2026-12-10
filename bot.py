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

# =========================================================
# LOGGING (CONSOLE ONLY - ZERO DISK STORAGE USED)
# =========================================================
logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO,
)
logger = logging.getLogger(__name__)

# =========================================================
# BOUNDED IN-MEMORY CACHE (ZERO STORAGE LEAK)
# =========================================================
MAX_CACHE_SIZE = 5000
last_messages = {}
media_toggle = {}
user_cooldown = {}
unlocked_users = set()
cached_apk_file_id = None
COOLDOWN_SECONDS = 1  # Fast response for back-to-back messages/links/media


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
# DUMMY WEB SERVER FOR RENDER (FREE TIER)
# =========================================================
web_app = Flask(__name__)


@web_app.route("/")
def home():
    return "Ningthibi Leikol Bot is alive and running smoothly!"


def run_web():
    port = int(os.environ.get("PORT", 8080))
    web_app.run(host="0.0.0.0", port=port)


# =========================================================
# MESSAGES (ENGLISH + MANIPURI)
# =========================================================
CAPTION_TEXT = """Hello {mention} 👋

Manipur New Local Special Free — Loi yengba yarabne, apamba khudingmak ywrabne ✅ 🎉

👇 <b>Tap the buttons below to watch or install:</b>"""


# =========================================================
# GROUP & PRIVATE CHAT COMPATIBLE BUTTONS
# =========================================================
def main_buttons(bot_username: str, is_private: bool = True):
    add_to_group_url = f"https://t.me/{bot_username}?startgroup=unlock"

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
                url=add_to_group_url,
            )
        ],
    ]
    return InlineKeyboardMarkup(keyboard)


# =========================================================
# UNLOCK SUCCESS MESSAGE & BUTTONS (ENGLISH + MANIPURI)
# =========================================================
def get_unlock_dm_content(user_name: str):
    text = (
        f"🎉 <b>Congratulations {user_name}!</b>\n\n"
        "✅ Group ta bot add toubirakpagi thagatchari! Nanggi VIP Special Access unlock tourabni.\n"
        "🔓 <i>Your exclusive access is now unlocked. Join the channel or install the app directly below:</i>"
    )

    keyboard = InlineKeyboardMarkup(
        [
            [InlineKeyboardButton("🔓 Join Unlock", url=UNLOCK_CHANNEL_URL)],
            [InlineKeyboardButton("📲 Download App", callback_data="install_apk")],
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
# DIRECT IN-CHAT APK INSTALLER (NO BROWSER, INSTANT INSTALL)
# =========================================================
async def handle_apk_install(update: Update, context: ContextTypes.DEFAULT_TYPE):
    global cached_apk_file_id
    query = update.callback_query
    if not query or not query.message:
        return

    chat_id = query.message.chat_id
    await query.answer("📲 Sending Ningthibi Leikol App directly in chat...", show_alert=False)

    apk_caption = (
        "✅ <b>Ningthibi Leikol App (v3.2)</b>\n\n"
        "📲 <b>How to Install / Install toubagi mawong:</b>\n"
        "1️⃣ Tap on the <b>NingthibiLeikol_v3.2.apk</b> file above.\n"
        "2️⃣ Tap <b>Install</b> to install directly on your phone (No browser needed)!"
    )

    if cached_apk_file_id:
        try:
            await context.bot.send_document(
                chat_id=chat_id,
                document=cached_apk_file_id,
                caption=apk_caption,
                parse_mode="HTML",
            )
            return
        except Exception as cache_err:
            logger.warning("Cached file_id expired, re-fetching: %s", cache_err)
            cached_apk_file_id = None

    status_msg = await context.bot.send_message(
        chat_id=chat_id,
        text="⏳ <b>Preparing Ningthibi Leikol v3.2 APK (21.7 MB)...</b>\n<i>Ngaihak ngaijakho, chat ta direct tharaklagani...</i>",
        parse_mode="HTML",
    )

    try:
        sent_doc = await context.bot.send_document(
            chat_id=chat_id,
            document=APK_DOWNLOAD_URL,
            filename="NingthibiLeikol_v3.2.apk",
            caption=apk_caption,
            parse_mode="HTML",
        )
        if sent_doc and sent_doc.document:
            cached_apk_file_id = sent_doc.document.file_id
        await status_msg.delete()

    except Exception as error:
        logger.error("Direct APK send failed: %s", error)
        fallback_btn = InlineKeyboardMarkup(
            [[InlineKeyboardButton("⬇️ Direct Download APK", url=APK_DOWNLOAD_URL)]]
        )
        await status_msg.edit_text(
            "⚠️ <b>Server busy. Tap below to download directly:</b>",
            parse_mode="HTML",
            reply_markup=fallback_btn,
        )


# =========================================================
# SEND MAIN REPLY (ALL USERS, BOTS, URLS, IMAGES, VIDEOS)
# =========================================================
async def send_media(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not update.effective_chat or not update.effective_message:
        return

    user = update.effective_user

    # Ignore ONLY this bot's own messages to prevent an infinite loop
    if user and user.id == context.bot.id:
        return

    cleanup_memory()

    chat_id = update.effective_chat.id
    is_private = update.effective_chat.type == ChatType.PRIVATE

    # Anti-flood protection (1 second gap per chat)
    now = time.time()
    if now - user_cooldown.get(chat_id, 0) < COOLDOWN_SECONDS:
        return
    user_cooldown[chat_id] = now

    # Handle normal users, other bots, channel posts, or anonymous admins safely
    if user:
        name = user.first_name or "Friend"
        mention = f'<a href="tg://user?id={user.id}">{name}</a>'
    elif update.effective_message.sender_chat:
        chat_title = update.effective_message.sender_chat.title or "Member"
        mention = f"<b>{chat_title}</b>"
    else:
        mention = "<b>Friend</b>"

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

        if was_not_member and is_now_member and user and user.id != context.bot.id:
            unlocked_users.add(user.id)
            user_name = user.first_name or "Friend"
            mention = f'<a href="tg://user?id={user.id}">{user_name}</a>'
            dm_text, dm_keyboard = get_unlock_dm_content(user_name)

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
                                callback_data="install_apk",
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
            dm_text, dm_keyboard = get_unlock_dm_content(clicker.first_name or "Friend")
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
    app.add_handler(CallbackQueryHandler(handle_apk_install, pattern="^install_apk$"))
    app.add_handler(CallbackQueryHandler(handle_user_locked_unlock, pattern="^user_unlock:"))
    app.add_handler(MessageHandler(filters.ALL & ~filters.StatusUpdate.ALL, all_reply))

    print("================================")
    print("BOT IS RUNNING (ALL MESSAGES)")
    print("================================")

    app.run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()
            
