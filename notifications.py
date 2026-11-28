import html
import logging
from typing import Optional

from aiogram import Bot
from aiogram.enums import ParseMode
from aiogram.types import LinkPreviewOptions

import config
from database import get_setting, get_user

logger = logging.getLogger("Notifications")

_main_bot_instance: Optional[Bot] = None


def set_main_bot(bot: Bot):
    global _main_bot_instance
    _main_bot_instance = bot


def get_main_bot() -> Optional[Bot]:
    return _main_bot_instance


async def get_active_log_chat_id() -> Optional[int]:
    db_chat = await get_setting("log_chat_id")
    if db_chat and db_chat.strip().lstrip("-").isdigit():
        return int(db_chat.strip())
    return config.LOG_CHAT_ID


async def get_active_log_topic_id() -> Optional[int]:
    db_topic = await get_setting("log_topic_id")
    if db_topic and db_topic.strip().isdigit():
        return int(db_topic.strip())
    return config.LOG_TOPIC_ID


async def send_log(text: str, link_preview_url: Optional[str] = None):
    chat_id = await get_active_log_chat_id()
    if not chat_id:
        return

    bot = get_main_bot()
    if not bot:
        logger.warning("send_log called but main_bot is not configured.")
        return

    topic_id = await get_active_log_topic_id()

    kwargs = {
        "chat_id": chat_id,
        "text": text,
        "parse_mode": ParseMode.HTML,
    }
    if topic_id:
        kwargs["message_thread_id"] = topic_id

    if link_preview_url:
        kwargs["link_preview_options"] = LinkPreviewOptions(
            is_disabled=False,
            url=link_preview_url,
            prefer_large_media=True,
            show_above_text=True,
        )
    else:
        kwargs["link_preview_options"] = LinkPreviewOptions(is_disabled=True)

    try:
        await bot.send_message(**kwargs)
        logger.info(f"Sent log message to chat {chat_id} (topic {topic_id})")
    except Exception as e:
        err_str = str(e).lower()
        # Fallback without topic if thread was deleted or chat is not a forum
        if topic_id and ("thread" in err_str or "forum" in err_str or "not found" in err_str):
            try:
                kwargs.pop("message_thread_id", None)
                await bot.send_message(**kwargs)
                logger.info(f"Sent log message to chat {chat_id} (without topic fallback)")
                return
            except Exception as e2:
                logger.error(f"Failed fallback sending log message: {e2}")
        logger.error(f"Failed to send log message to {chat_id}: {e}")


async def notify_new_user(user_id: int, username: Optional[str], full_name: Optional[str]):
    uname = f"@{username.lstrip('@')}" if username else "отсутствует"
    name = html.escape(full_name or "Пользователь")

    text = (
        f"<blockquote><b>Новый пользователь в боте</b>\n\n"
        f"<b>ID:</b> <code>{user_id}</code>\n"
        f"<b>Юзернейм:</b> {uname}\n"
        f"<b>Имя:</b> {name}</blockquote>"
    )
    await send_log(text)


async def notify_payment(user_id: int, amount_ton: float, days: int, tx_hash: str):
    user = await get_user(user_id)
    uname = (
        f"@{user['username'].lstrip('@')}"
        if (user and user.get("username"))
        else "отсутствует"
    )
    fname = (
        html.escape(user.get("full_name") or "Пользователь")
        if user
        else "Пользователь"
    )

    clean_hash = tx_hash.strip()
    tonscan_url = f"https://tonscan.org/tx/{clean_hash}"

    text = (
        f"<blockquote><b>Новая оплата подписки</b>\n\n"
        f"<b>Имя:</b> {fname}\n"
        f"<b>Юзернейм:</b> {uname}\n"
        f"<b>ID:</b> <code>{user_id}</code>\n"
        f"<b>Сумма:</b> <code>{amount_ton:g} TON</code> (+{days} дней)\n"
        f"<b>Транзакция:</b> <a href=\"{tonscan_url}\">tonscan.org</a></blockquote>"
    )
    await send_log(text)


async def notify_offer_accepted(
    offer: dict,
    buyer_id: int,
    buyer_username: Optional[str],
    buyer_full_name: Optional[str],
    recipient: str,
):
    buyer_uname = (
        f"@{buyer_username.lstrip('@')}"
        if buyer_username
        else "отсутствует"
    )
    buyer_name = html.escape(buyer_full_name or "Покупатель")

    owner_id = offer.get("owner_id")
    owner_uname = "отсутствует"
    if owner_id:
        owner_data = await get_user(owner_id)
        if owner_data and owner_data.get("username"):
            owner_uname = f"@{owner_data['username'].lstrip('@')}"

    gift_title = html.escape(offer.get("gift_title") or "NFT Gift")
    link = offer.get("link") or ""
    price = offer.get("price") or ""
    currency = offer.get("currency") or "STARS"
    rec = recipient.lstrip("@")

    text = (
        f"<blockquote><b>Оффер принят покупателем</b>\n\n"
        f"<b>Подарок:</b> <a href=\"{link}\">{gift_title}</a>\n"
        f"<b>Цена:</b> <code>{price} {currency}</code>\n\n"
        f"<b>Покупатель:</b> {buyer_name} ({buyer_uname}) | <code>{buyer_id}</code>\n"
        f"<b>Владелец бота:</b> {owner_uname} | <code>{owner_id}</code>\n"
        f"<b>Получатель подарка:</b> @{rec}</blockquote>"
    )
    await send_log(text, link_preview_url=link)
