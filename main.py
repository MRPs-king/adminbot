
import inspect
import logging
import time

import telebot as tb
from config import bot_token, admin_password, chanell_id
from telebot.types import InlineKeyboardButton, InlineKeyboardMarkup

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s",
)
logger = logging.getLogger("adminbot")

tb.apihelper.proxy = {
    "http": "http://127.0.0.1:10808",
    "https": "http://127.0.0.1:10808",
}

bot = tb.TeleBot(bot_token)

try:
    CHANNEL_ID = int(str(chanell_id).strip())
except (TypeError, ValueError):
    CHANNEL_ID = None
    logger.error("chanell_id نامعتبر است: %r", chanell_id)

ADMIN_STATUSES = ("administrator", "creator")
GROUP_ONLY = "این دستور را فقط در گروه ادمین استفاده کن."
PROMOTE_RIGHTS = tuple(
    name
    for name in inspect.signature(tb.TeleBot.promote_chat_member).parameters
    if name.startswith("can_")
)

panel_admins = set()


def make_admin_keyboard():
    keyboard = InlineKeyboardMarkup(row_width=1)
    keyboard.add(
        InlineKeyboardButton(
            text="Admin Panel",
            callback_data="admin"
        )
    )
    return keyboard


def is_group(message):
    return message.chat.type in ("group", "supergroup")


def member_status(chat_id, user_id):
    try:
        return bot.get_chat_member(chat_id, user_id).status
    except Exception as error:
        logger.warning("get_chat_member failed chat=%s user=%s: %s", chat_id, user_id, error)
        return None


def is_group_admin(message):
    if message.from_user is None:
        return False
    return member_status(message.chat.id, message.from_user.id) in ADMIN_STATUSES


def has_panel_access(message):
    if message.from_user is None:
        return False
    return (message.chat.id, message.from_user.id) in panel_admins


def can_manage_users(message):
    return is_group_admin(message) or has_panel_access(message)


def resolve_target_user(message):
    reply = message.reply_to_message
    if reply is not None:
        if reply.sender_chat is not None:
            return None, (
                "پیام ریپلای‌شده از طرف کانال یا ادمین ناشناس است و شناسه‌ی کاربر ندارد. "
                "روی پیام خودِ کاربر ریپلای کن یا شناسه را بفرست."
            )
        if reply.from_user is not None:
            return reply.from_user.id, None
        return None, "شناسه‌ی کاربر در پیام ریپلای‌شده پیدا نشد."

    parts = (message.text or "").split(maxsplit=1)
    if len(parts) == 2:
        raw = parts[1].strip()
        if raw.lstrip("-").isdigit():
            return int(raw), None
        if raw.startswith("@"):
            return None, "تلگرام شناسه‌ی کاربر را از روی @username در این دستور نمی‌دهد؛ روی پیامش ریپلای کن یا شناسه‌ی عددی بفرست."
        return None, "شناسه باید عددی باشد."

    return None, (
        "روی پیام کاربر ریپلای کن یا شناسه‌ی عددی بده. "
        "مثال: /promote 123456789"
    )


@bot.message_handler(commands=['start'])
def send_welcome(message):
    bot.reply_to(
        message,
        "Welcome! Choose an option:",
        reply_markup=make_admin_keyboard()
    )


@bot.message_handler(commands=['admin'])
def admin_button(message):
    logger.info("admin panel requested by %s", getattr(message.from_user, "id", None))
    bot.send_message(
        message.chat.id,
        "Choose an option:",
        reply_markup=make_admin_keyboard()
    )


@bot.callback_query_handler(func=lambda call: call.data == "admin")
def admin_callback(call):
    bot.answer_callback_query(call.id)
    msg = bot.send_message(
        call.message.chat.id,
        "Enter admin password:"
    )
    bot.register_next_step_handler(msg, check_password)


def check_password(message):
    text = (message.text or "").strip()

    if text == "/cancel":
        bot.reply_to(message, "لغو شد.")
        return

    if not text:
        msg = bot.reply_to(message, "فقط متن رمز را بفرست.")
        bot.register_next_step_handler(msg, check_password)
        return

    if text == admin_password:
        if message.from_user is None:
            bot.reply_to(message, "فرستنده‌ی پیام مشخص نیست.")
            return
        panel_admins.add((message.chat.id, message.from_user.id))
        bot.reply_to(message, "رمز درست است. دسترسی پنل برای این گفتگو فعال شد.")
        return

    msg = bot.reply_to(message, "رمز اشتباه است. دوباره بفرست یا /cancel بزن.")
    bot.register_next_step_handler(msg, check_password)


@bot.message_handler(func=lambda message: (message.text or "").strip() == 'boti')
def boti(message):
    bot.reply_to(message, "Bot is here")


def handle_promote(message):
    if not is_group(message):
        bot.reply_to(message, GROUP_ONLY)
        return

    if not is_group_admin(message):
        bot.reply_to(message, "فقط ادمین‌های گروه می‌توانند نقش ادمین بدهند.")
        return

    user_id, error = resolve_target_user(message)
    if error:
        bot.reply_to(message, error)
        return

    try:
        promoted = bot.promote_chat_member(
            chat_id=message.chat.id,
            user_id=user_id,
            can_delete_messages=True,
            can_restrict_members=True,
            can_invite_users=True
        )
    except Exception as error:
        logger.exception("promote failed for %s", user_id)
        bot.reply_to(message, f"ادمین‌کردن انجام نشد: {error}")
        return

    if promoted:
        bot.reply_to(message, f"کاربر {user_id} ادمین این گروه شد.")
    else:
        bot.reply_to(message, f"تلگرام ادمین‌کردن {user_id} را نپذیرفت.")


def handle_demote(message):
    if not is_group(message):
        bot.reply_to(message, GROUP_ONLY)
        return

    if not is_group_admin(message):
        bot.reply_to(message, "فقط ادمین‌های گروه می‌توانند نقش ادمین را بگیرند.")
        return

    user_id, error = resolve_target_user(message)
    if error:
        bot.reply_to(message, error)
        return

    rights = {name: False for name in PROMOTE_RIGHTS}
    try:
        demoted = bot.promote_chat_member(
            chat_id=message.chat.id,
            user_id=user_id,
            **rights
        )
    except Exception as error:
        logger.exception("demote failed for %s", user_id)
        bot.reply_to(message, f"لغو ادمینی انجام نشد: {error}")
        return

    if demoted:
        bot.reply_to(message, f"دسترسی ادمین کاربر {user_id} لغو شد.")
    else:
        bot.reply_to(message, f"تلگرام لغو دسترسی {user_id} را نپذیرفت.")


@bot.message_handler(commands=['promote'])
@bot.message_handler(func=lambda message: (message.text or "").strip().lower() == 'admin')
def promote_user(message):
    handle_promote(message)


@bot.message_handler(commands=['demote'])
@bot.message_handler(func=lambda message: (message.text or "").strip().lower() in ('disable', 'dissable'))
def demote_user(message):
    handle_demote(message)

# Remove a user from the channel. Removing this way also bans them until /back.
@bot.message_handler(commands=['remove'])
@bot.message_handler(func=lambda message: (message.text or "").strip().lower() == 'remove')
def remove_user(message):
    handle_channel_user_action(message, restore=False)


# Lift a previous channel ban; this does not automatically rejoin the user.
@bot.message_handler(commands=['back'])
@bot.message_handler(func=lambda message: (message.text or "").strip().lower() == 'back')
def back_user(message):
    handle_channel_user_action(message, restore=True)


def handle_channel_user_action(message, restore):
    if not is_group(message):
        bot.reply_to(message, GROUP_ONLY)
        return

    if not can_manage_users(message):
        bot.reply_to(message, "شما دسترسی لازم برای این دستور را ندارید.")
        return

    if CHANNEL_ID is None:
        bot.reply_to(message, "شناسه‌ی کانال در config.py نامعتبر است.")
        return

    user_id, error = resolve_target_user(message)
    if error:
        bot.reply_to(message, error)
        return

    try:
        if restore:
            changed = bot.unban_chat_member(
                chat_id=CHANNEL_ID,
                user_id=user_id,
                only_if_banned=True,
            )
            if changed:
                try:
                    invite = bot.create_chat_invite_link(
                        chat_id=CHANNEL_ID,
                        member_limit=1,
                        expire_date=int(time.time()) + 3600,
                    )
                except Exception as error:
                    logger.exception("invite link creation failed for %s", user_id)
                    bot.reply_to(
                        message,
                        f"مسدودیت کاربر {user_id} برداشته شد، اما ساخت لینک عضویت ناموفق بود: {error}"
                    )
                    return

                invite_message = (
                    "مسدودیتت برداشته شد. برای عضویت دوباره در کانال از این لینک استفاده کن "
                    "(یک‌بارمصرف و تا یک ساعت معتبر):\n"
                    f"{invite.invite_link}"
                )
                try:
                    bot.send_message(user_id, invite_message)
                    bot.reply_to(message, f"مسدودیت کاربر {user_id} برداشته شد و لینک عضویت خصوصی برایش ارسال شد.")
                except Exception as error:
                    logger.info("could not DM invite link to %s: %s", user_id, error)
                    bot.reply_to(
                        message,
                        f"مسدودیت برداشته شد، اما ارسال خصوصی ممکن نشد. کاربر باید اول بات را /start کند. "
                        f"لینک یک‌بارمصرف عضویت: {invite.invite_link}"
                    )
            else:
                bot.reply_to(message, f"کاربر {user_id} در کانال مسدود نیست.")
        else:
            changed = bot.ban_chat_member(
                chat_id=CHANNEL_ID,
                user_id=user_id,
            )
            if changed:
                bot.reply_to(message, f"کاربر {user_id} از کانال حذف و مسدود شد.")
            else:
                bot.reply_to(message, f"تلگرام حذف کاربر {user_id} را تأیید نکرد.")
    except Exception as error:
        action = "unban" if restore else "remove"
        logger.exception("%s failed for %s", action, user_id)
        result = "رفع مسدودیت" if restore else "حذف کاربر"
        bot.reply_to(message, f"{result} انجام نشد: {error}")


@bot.message_handler(commands=['debug'])
def debug_info(message):
    reply = message.reply_to_message
    lines = [
        f"chat_id: {message.chat.id}",
        f"chat_type: {message.chat.type}",
        f"from_user: {getattr(message.from_user, 'id', None)}",
        f"has_reply: {reply is not None}",
        f"reply_from_user: {getattr(getattr(reply, 'from_user', None), 'id', None)}",
    ]

    if is_group(message):
        lines.append(f"your_status: {member_status(message.chat.id, message.from_user.id)}")
        try:
            me = bot.get_me()
            bot_member = bot.get_chat_member(message.chat.id, me.id)
            lines.append(f"bot_id: {me.id}")
            lines.append(f"bot_status: {bot_member.status}")
            lines.append(f"bot_can_promote: {getattr(bot_member, 'can_promote_members', None)}")
        except Exception as error:
            lines.append(f"bot_check_error: {error}")

    bot.reply_to(message, "\n".join(lines))


def log_updates(updates):
    for update in updates:
        try:
            # Handle both Update objects and direct Message objects
            if hasattr(update, 'message'):
                message = update.message or update.channel_post or update.edited_message
            else:
                message = update  # Direct Message object

            if message is None:
                continue
            reply = message.reply_to_message
            logger.info(
                "msg chat=%s type=%s text=%r reply=%s reply_user=%s",
                message.chat.id,
                message.chat.type,
                message.text,
                reply is not None,
                getattr(getattr(reply, "from_user", None), "id", None),
            )
        except Exception as e:
            logger.warning("log_updates error: %s", e)


bot.set_update_listener(log_updates)


if __name__ == "__main__":
    logger.info("Bot is running...")
    bot.infinity_polling(timeout=30, long_polling_timeout=25)
