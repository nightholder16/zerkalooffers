import asyncio
import logging
import html
from typing import Optional

from aiogram import Bot, Dispatcher, Router, F
from aiogram.enums import ParseMode
from aiogram.types import (
    Message,
    CallbackQuery,
    BusinessConnection,
    LinkPreviewOptions,
    InlineQuery,
    InlineQueryResultArticle,
    InputTextMessageContent,
    ChosenInlineResult,
)
from aiogram.client.default import DefaultBotProperties

from database import (
    save_business_connection,
    create_offer,
    update_offer_message_id,
    update_offer_inline_message_id,
    get_offer,
    update_offer_status,
    get_user,
    get_user_by_bot_id,
)
from locales import get_text
from parser import parse_buy_command, parse_inline_query_text
from keyboards import get_offer_keyboard, get_transfer_keyboard

logger = logging.getLogger("OfferBot")

offer_router = Router()
_main_bot_reference: Optional[Bot] = None


def get_offer_router() -> Router:
    """
    Returns a dedicated Router instance containing all offer bot handlers.
    Each user bot Dispatcher gets its own Router instance to avoid parent_router conflicts.
    """
    new_r = Router(name="user_offer_router")
    for name, observer in offer_router.observers.items():
        new_obs = new_r.observers.get(name)
        if new_obs and observer.handlers:
            new_obs.handlers.extend(observer.handlers)
    return new_r


def set_main_bot(main_bot: Bot):
    global _main_bot_reference
    _main_bot_reference = main_bot


def get_sender_display_name(message: Message) -> str:
    if message.from_user:
        name = (
            message.from_user.full_name
            or message.from_user.first_name
            or message.from_user.username
            or "Пользователь"
        )
        return html.escape(name)
    return "Пользователь"


# ---------------- Business Connection ----------------
@offer_router.business_connection()
async def handle_business_connection(connection: BusinessConnection, bot: Bot):
    logger.info(
        f"Bot @{bot.id} Business connection update: id={connection.id}, user={connection.user.id}, "
        f"enabled={connection.is_enabled}, can_reply={connection.can_reply}"
    )
    await save_business_connection(
        connection_id=connection.id,
        bot_id=bot.id,
        user_id=connection.user.id,
        user_chat_id=connection.user_chat_id,
        can_reply=connection.can_reply,
        is_enabled=connection.is_enabled,
    )


# ---------------- Business Message Trigger (man / good / fg / /buy) ----------------
@offer_router.business_message(
    F.text.func(
        lambda t: bool(
            t and (
                t.strip().lower().startswith("man ")
                or t.strip().lower().startswith("/man")
                or t.strip().lower().startswith("good ")
                or t.strip().lower().startswith("/good ")
                or t.strip().lower().startswith("fg ")
                or t.strip().lower().startswith("/fg ")
                or t.strip().lower().startswith("/buy")
            )
        )
    )
)
async def handle_business_buy(message: Message, bot: Bot):
    parsed = parse_buy_command(message.text)
    if not parsed:
        logger.warning(f"Failed to parse command in business chat: {message.text}")
        return

    # Delete the trigger command to keep the chat spotless
    try:
        if message.business_connection_id:
            await bot.delete_business_messages(
                business_connection_id=message.business_connection_id,
                message_ids=[message.message_id],
            )
        else:
            await message.delete()
    except Exception as e:
        logger.warning(f"Could not delete command message: {e}")

    # Identify bot owner & recipient
    bot_owner = await get_user_by_bot_id(bot.id)
    owner_id = bot_owner["user_id"] if bot_owner else message.from_user.id
    recipient = (
        bot_owner.get("recipient_username")
        if bot_owner and bot_owner.get("recipient_username")
        else (message.from_user.username or str(message.from_user.id))
    )

    lang = parsed["lang"]
    currency_key = (
        "currency_stars" if parsed["currency"] == "STARS" else "currency_gram"
    )
    currency_text = get_text(lang, currency_key)
    sender_name = get_sender_display_name(message)

    offer_text = get_text(
        lang,
        "offer_message",
        sender_name=sender_name,
        price=parsed["price"],
        currency=currency_text,
        gift_title=parsed["gift_title"],
        link=parsed["link"],
    )

    offer_id = await create_offer(
        bot_id=bot.id,
        bot_token=bot.token,
        owner_id=owner_id,
        recipient_username=recipient,
        business_connection_id=message.business_connection_id,
        chat_id=message.chat.id,
        message_id=None,
        gift_title=parsed["gift_title"],
        link=parsed["link"],
        slug=parsed["slug"],
        price=parsed["price"],
        currency=parsed["currency"],
        lang=lang,
    )

    kb = get_offer_keyboard(offer_id, lang)

    try:
        sent = await bot.send_message(
            business_connection_id=message.business_connection_id,
            chat_id=message.chat.id,
            text=offer_text,
            reply_markup=kb,
            link_preview_options=LinkPreviewOptions(
                is_disabled=False,
                url=parsed["link"],
                prefer_large_media=True,
                show_above_text=True,
            ),
        )
        await update_offer_message_id(offer_id, sent.message_id)
        logger.info(f"Sent business offer #{offer_id} to chat {message.chat.id}")
    except Exception as e:
        logger.error(f"Error sending business offer: {e}")


# ---------------- Inline Mode ----------------
@offer_router.inline_query()
async def handle_inline_query(inline_query: InlineQuery, bot: Bot):
    query_text = inline_query.query.strip()
    bot_info = await bot.get_me()
    bot_username = bot_info.username or "bot"

    if not query_text:
        item = InlineQueryResultArticle(
            id="help_inline",
            title="💡 Как создать оффер на NFT",
            description=f"@{bot_username} <ссылка_или_slug> <цена> [STARS|GRAM] [ru|en|ch|ar]",
            input_message_content=InputTextMessageContent(
                message_text=get_text("ru", "help_text", bot_username=bot_username),
                parse_mode=ParseMode.HTML,
            ),
        )
        await inline_query.answer(results=[item], cache_time=1, is_personal=True)
        return

    parsed = parse_inline_query_text(query_text)
    if not parsed:
        item = InlineQueryResultArticle(
            id="invalid_format",
            title="⚠️ Введите параметры оффера",
            description="Пример: SpicedWine-32395 2000 STARS ru",
            input_message_content=InputTextMessageContent(
                message_text=get_text("ru", "help_text", bot_username=bot_username),
                parse_mode=ParseMode.HTML,
            ),
        )
        await inline_query.answer(results=[item], cache_time=1, is_personal=True)
        return

    bot_owner = await get_user_by_bot_id(bot.id)
    owner_id = bot_owner["user_id"] if bot_owner else inline_query.from_user.id
    recipient = (
        bot_owner.get("recipient_username")
        if bot_owner and bot_owner.get("recipient_username")
        else (inline_query.from_user.username or str(inline_query.from_user.id))
    )

    lang = parsed["lang"]
    currency_key = "currency_stars" if parsed["currency"] == "STARS" else "currency_gram"
    currency_text = get_text(lang, currency_key)

    sender_name = "Покупатель"
    if inline_query.from_user:
        raw_name = (
            inline_query.from_user.full_name
            or inline_query.from_user.first_name
            or inline_query.from_user.username
            or "Покупатель"
        )
        sender_name = html.escape(raw_name)

    offer_text = get_text(
        lang,
        "offer_message",
        sender_name=sender_name,
        price=parsed["price"],
        currency=currency_text,
        gift_title=parsed["gift_title"],
        link=parsed["link"],
    )

    offer_id = await create_offer(
        bot_id=bot.id,
        bot_token=bot.token,
        owner_id=owner_id,
        recipient_username=recipient,
        business_connection_id=None,
        chat_id=None,
        message_id=None,
        gift_title=parsed["gift_title"],
        link=parsed["link"],
        slug=parsed["slug"],
        price=parsed["price"],
        currency=parsed["currency"],
        lang=lang,
    )

    kb = get_offer_keyboard(offer_id, lang)

    result_item = InlineQueryResultArticle(
        id=f"offer_{offer_id}",
        title=f"🎁 Оффер: {parsed['gift_title']}",
        description=f"Предложить {parsed['price']} {currency_text} за подарок",
        input_message_content=InputTextMessageContent(
            message_text=offer_text,
            parse_mode=ParseMode.HTML,
            link_preview_options=LinkPreviewOptions(
                is_disabled=False,
                url=parsed["link"],
                prefer_large_media=True,
                show_above_text=True,
            ),
        ),
        reply_markup=kb,
    )

    await inline_query.answer(results=[result_item], cache_time=1, is_personal=True)


@offer_router.chosen_inline_result()
async def handle_chosen_inline_result(chosen_result: ChosenInlineResult):
    result_id = chosen_result.result_id
    if result_id.startswith("offer_"):
        try:
            offer_id = int(result_id.split("_")[1])
            if chosen_result.inline_message_id:
                await update_offer_inline_message_id(offer_id, chosen_result.inline_message_id)
                logger.info(
                    f"Offer #{offer_id} linked to inline_message_id={chosen_result.inline_message_id}"
                )
        except Exception as e:
            logger.warning(f"Error handling chosen inline result: {e}")


# ---------------- Callbacks: Accept & Decline ----------------
@offer_router.callback_query(F.data.startswith("accept:"))
async def handle_accept(callback: CallbackQuery, bot: Bot):
    offer_id = int(callback.data.split(":")[1])
    offer = await get_offer(offer_id)
    if not offer:
        await callback.answer("Offer not found / Предложение не найдено.", show_alert=True)
        return

    lang = offer["lang"]

    # The offer creator cannot accept their own offer
    if offer.get("owner_id") and callback.from_user.id == offer["owner_id"]:
        alert_text = get_text(lang, "alert_owner_click")
        await callback.answer(alert_text, show_alert=True)
        return

    # Check recipient from offer or latest owner settings in main bot
    recipient = offer.get("recipient_username") or "telegram"
    if offer.get("owner_id"):
        owner_data = await get_user(offer["owner_id"])
        if owner_data and owner_data.get("recipient_username"):
            recipient = owner_data["recipient_username"]

    currency_key = (
        "currency_stars" if offer["currency"] == "STARS" else "currency_gram"
    )
    currency_text = get_text(lang, currency_key)

    step_text = get_text(
        lang,
        "step_transfer",
        price=offer["price"],
        currency=currency_text,
        gift_title=offer["gift_title"],
        link=offer["link"],
    )

    kb = get_transfer_keyboard(offer_id, offer["link"], recipient, lang)

    try:
        if callback.inline_message_id:
            await bot.edit_message_text(
                inline_message_id=callback.inline_message_id,
                text=step_text,
                reply_markup=kb,
                link_preview_options=LinkPreviewOptions(
                    is_disabled=False,
                    url=offer["link"],
                    prefer_large_media=True,
                    show_above_text=True,
                ),
            )
        elif offer.get("business_connection_id"):
            await bot.edit_message_text(
                business_connection_id=offer["business_connection_id"],
                chat_id=offer["chat_id"],
                message_id=callback.message.message_id,
                text=step_text,
                reply_markup=kb,
                link_preview_options=LinkPreviewOptions(
                    is_disabled=False,
                    url=offer["link"],
                    prefer_large_media=True,
                    show_above_text=True,
                ),
            )
        elif callback.message:
            await callback.message.edit_text(
                text=step_text,
                reply_markup=kb,
                link_preview_options=LinkPreviewOptions(
                    is_disabled=False,
                    url=offer["link"],
                    prefer_large_media=True,
                    show_above_text=True,
                ),
            )
        await update_offer_status(offer_id, "accepted")

        # Notify Log Chat about accepted offer
        try:
            from notifications import notify_offer_accepted
            await notify_offer_accepted(
                offer=offer,
                buyer_id=callback.from_user.id,
                buyer_username=callback.from_user.username,
                buyer_full_name=callback.from_user.full_name,
                recipient=recipient,
            )
        except Exception as e:
            logger.error(f"Error sending offer accepted log: {e}")
    except Exception as e:
        logger.error(f"Error updating message on accept: {e}")

    await callback.answer()

    # Notify offer creator in the Main Bot!
    if _main_bot_reference and offer.get("owner_id"):
        try:
            mammoth_user = callback.from_user
            mammoth_name = html.escape(
                mammoth_user.full_name or mammoth_user.first_name or "Пользователь"
            )
            notify_text = (
                f"<b>Оффер #{offer_id} принят покупателем</b>\n\n"
                f"Подарок: <a href=\"{offer['link']}\">{html.escape(offer['gift_title'])}</a>\n"
                f"Цена: <b>{offer['price']} {currency_text}</b>\n"
                f"Покупатель: <b>{mammoth_name}</b> (<code>{callback.from_user.id}</code>)\n"
                f"Получатель: <b>@{recipient.lstrip('@')}</b>\n\n"
                f"Покупателю открыта передача подарка на аккаунт @{recipient.lstrip('@')}."
            )
            await _main_bot_reference.send_message(
                chat_id=offer["owner_id"],
                text=notify_text,
                parse_mode=ParseMode.HTML,
                link_preview_options=LinkPreviewOptions(
                    is_disabled=False,
                    url=offer["link"],
                    prefer_large_media=False,
                ),
            )
        except Exception as e:
            logger.warning(f"Could not notify owner {offer['owner_id']} via main bot: {e}")


@offer_router.callback_query(F.data.startswith("decline:"))
async def handle_decline(callback: CallbackQuery, bot: Bot):
    offer_id = int(callback.data.split(":")[1])
    offer = await get_offer(offer_id)
    if not offer:
        await callback.answer()
        return

    lang = offer["lang"]

    if offer.get("owner_id") and callback.from_user.id == offer["owner_id"]:
        alert_text = get_text(lang, "alert_owner_click")
        await callback.answer(alert_text, show_alert=True)
        return

    declined_text = get_text(
        lang, "declined_message", gift_title=offer["gift_title"]
    )

    try:
        if callback.inline_message_id:
            await bot.edit_message_text(
                inline_message_id=callback.inline_message_id,
                text=declined_text,
                reply_markup=None,
            )
        elif offer.get("business_connection_id"):
            await bot.edit_message_text(
                business_connection_id=offer["business_connection_id"],
                chat_id=offer["chat_id"],
                message_id=callback.message.message_id,
                text=declined_text,
                reply_markup=None,
            )
        elif callback.message:
            await callback.message.edit_text(text=declined_text, reply_markup=None)
        await update_offer_status(offer_id, "declined")
    except Exception as e:
        logger.error(f"Error updating message on decline: {e}")

    await callback.answer()
