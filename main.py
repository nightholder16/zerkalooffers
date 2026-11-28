import asyncio
import logging
import html
import os
import re
from datetime import datetime, timezone
from typing import Optional

from aiogram import Bot, Dispatcher, F
from aiogram.enums import ParseMode
from aiogram.filters import Command, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import (
    Message,
    CallbackQuery,
    FSInputFile,
)
from aiogram.client.default import DefaultBotProperties

import config
from database import (
    init_db,
    get_or_create_user,
    get_user,
    update_recipient,
    set_bot_active,
    is_subscription_active,
    extend_subscription,
    revoke_subscription,
    get_admin_stats,
    get_all_users,
    set_setting,
    get_setting,
)
from keyboards import (
    main_menu_keyboard,
    subscription_keyboard,
    bot_management_keyboard,
    settings_keyboard,
    back_to_menu_keyboard,
    cancel_keyboard,
    admin_keyboard,
    admin_users_keyboard,
)
from offer_manager import bot_manager
from payments import verify_ton_payment, get_active_wallet, is_valid_ton_address
from notifications import (
    set_main_bot,
    notify_new_user,
    get_active_log_chat_id,
    get_active_log_topic_id,
)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("MainBot")

main_bot: Optional[Bot] = None
if config.BOT_TOKEN and ":" in config.BOT_TOKEN:
    try:
        main_bot = Bot(
            token=config.BOT_TOKEN,
            default=DefaultBotProperties(parse_mode=ParseMode.HTML),
        )
    except Exception as e:
        logger.warning(f"Invalid BOT_TOKEN: {e}")

dp = Dispatcher(storage=MemoryStorage())

RECIPIENT_PATTERN = re.compile(r"^[A-Za-z0-9_]{3,32}$")
TOKEN_PATTERN = re.compile(r"^\d{8,11}:[A-Za-z0-9_-]{30,50}$")


# ---------------- States ----------------
class BotTokenState(StatesGroup):
    waiting_for_token = State()


class RecipientState(StatesGroup):
    waiting_for_recipient = State()


class AdminState(StatesGroup):
    waiting_for_sub_target = State()
    waiting_for_sub_days = State()
    waiting_for_wallet = State()
    waiting_for_broadcast = State()


def is_admin(user_id: int) -> bool:
    return user_id in config.ADMIN_IDS


def format_sub_date(iso_str: Optional[str]) -> str:
    if not iso_str:
        return "Не активна"
    try:
        dt = datetime.fromisoformat(iso_str.replace("Z", "+00:00"))
        if dt < datetime.now(timezone.utc):
            return "Истекла"
        return f"до {dt.strftime('%d.%m.%Y %H:%M UTC')}"
    except Exception:
        return "Не активна"


async def edit_or_send(
    callback: CallbackQuery,
    text: str,
    reply_markup=None,
    parse_mode: str = ParseMode.HTML,
):
    try:
        await callback.message.edit_text(text=text, reply_markup=reply_markup, parse_mode=parse_mode)
    except Exception:
        try:
            await callback.message.delete()
        except Exception:
            pass
        target_bot = getattr(callback, "bot", None) or main_bot
        if target_bot:
            await target_bot.send_message(
                chat_id=callback.from_user.id,
                text=text,
                reply_markup=reply_markup,
                parse_mode=parse_mode,
            )


async def send_menu(
    target: Message | CallbackQuery,
    user_id: int,
    text: str,
    reply_markup,
):
    if isinstance(target, CallbackQuery):
        await edit_or_send(target, text=text, reply_markup=reply_markup)
    else:
        await target.answer(text=text, reply_markup=reply_markup)


# ---------------- /start and Home ----------------
@dp.message(CommandStart())
async def handle_start(message: Message, state: FSMContext):
    await state.clear()
    existing_user = await get_user(message.from_user.id)
    user = await get_or_create_user(
        user_id=message.from_user.id,
        username=message.from_user.username,
        full_name=message.from_user.full_name,
    )

    if not existing_user:
        try:
            await notify_new_user(
                user_id=message.from_user.id,
                username=message.from_user.username,
                full_name=message.from_user.full_name,
            )
        except Exception as e:
            logger.error(f"Error sending new user log: {e}")

    admin_flag = is_admin(user["user_id"])
    name = html.escape(message.from_user.first_name or message.from_user.username or "Пользователь")

    text = (
        f"<blockquote>Добро пожаловать, <b>{name}</b>!\n"
        f"Выберите действие ниже:</blockquote>"
    )

    kb = main_menu_keyboard(is_admin=admin_flag)
    await send_menu(
        target=message,
        user_id=user["user_id"],
        text=text,
        reply_markup=kb,
    )


@dp.callback_query(F.data == "menu:home")
async def handle_menu_home(callback: CallbackQuery, state: FSMContext):
    await state.clear()
    user = await get_user(callback.from_user.id)
    if not user:
        user = await get_or_create_user(
            user_id=callback.from_user.id,
            username=callback.from_user.username,
            full_name=callback.from_user.full_name,
        )

    admin_flag = is_admin(user["user_id"])
    name = html.escape(callback.from_user.first_name or user.get("full_name") or callback.from_user.username or "Пользователь")

    text = (
        f"<blockquote>Добро пожаловать, <b>{name}</b>!\n"
        f"Выберите действие ниже:</blockquote>"
    )

    kb = main_menu_keyboard(is_admin=admin_flag)
    await send_menu(
        target=callback,
        user_id=user["user_id"],
        text=text,
        reply_markup=kb,
    )
    await callback.answer()


# ---------------- Subscription Menu ----------------
@dp.callback_query(F.data == "menu:sub")
async def handle_subscription_menu(callback: CallbackQuery, state: FSMContext):
    await state.clear()
    user_id = callback.from_user.id
    user = await get_user(user_id)
    sub_date = format_sub_date(user.get("subscription_until") if user else None)

    wallet = await get_active_wallet()
    memo = f"sub_{user_id}"
    price = config.SUBSCRIPTION_PRICE_TON
    days = config.SUBSCRIPTION_DAYS

    text = (
        f"<blockquote><b>Продление подписки</b>\n\n"
        f"Стоимость: <code>{price:g} TON</code> на <code>{days} дней</code>\n"
        f"Текущий статус: <code>{sub_date}</code></blockquote>\n\n"
        f"Реквизиты для оплаты:\n"
        f"Адрес: <code>{wallet}</code>\n"
        f"Комментарий (Memo): <code>{memo}</code>\n\n"
        f"<blockquote>Обязательно укажите комментарий к переводу для автоматического зачисления.</blockquote>\n\n"
        f"После отправки перевода нажмите кнопку «Проверить оплату»."
    )

    kb = subscription_keyboard(
        wallet=wallet,
        memo=memo,
        amount_ton=price,
        has_sub=True,
    )
    await send_menu(
        target=callback,
        user_id=user_id,
        text=text,
        reply_markup=kb,
    )
    await callback.answer()


@dp.callback_query(F.data.startswith("sub:check:"))
async def handle_check_payment(callback: CallbackQuery):
    user_id = callback.from_user.id
    success, message = await verify_ton_payment(user_id)
    if success:
        user = await get_user(user_id)
        if user and user.get("bot_token") and not bot_manager.is_bot_running(user_id):
            await bot_manager.start_user_bot(user_id, user["bot_token"])

        text = (
            f"<blockquote><b>Оплата успешно подтверждена</b>\n\n"
            f"{message}</blockquote>\n\n"
            f"<blockquote>Теперь перейдите в «Мой оффер-бот», добавьте токен бота и подключите его к вашему Telegram Business аккаунту.</blockquote>"
        )
        await callback.answer("Оплата подтверждена!", show_alert=False)
        await edit_or_send(
            callback,
            text=text,
            reply_markup=back_to_menu_keyboard(),
        )
    else:
        memo = f"sub_{user_id}"
        await callback.answer(
            f"Транзакция пока не найдена в блокчейне.\n"
            f"Убедитесь, что отправили {config.SUBSCRIPTION_PRICE_TON:g} TON с комментарием: {memo}\n\n"
            f"Сети TON может потребоваться до 1-2 минут для подтверждения.",
            show_alert=True,
        )


# ---------------- My Offer Bot Management ----------------
@dp.callback_query(F.data == "menu:bot")
async def handle_bot_menu(callback: CallbackQuery, state: FSMContext):
    await state.clear()
    user_id = callback.from_user.id
    user = await get_user(user_id)
    has_sub = await is_subscription_active(user_id)

    if not has_sub:
        wallet = await get_active_wallet()
        memo = f"sub_{user_id}"
        price = config.SUBSCRIPTION_PRICE_TON
        days = config.SUBSCRIPTION_DAYS

        text = (
            f"<blockquote><b>Подписка не активна</b>\n\n"
            f"Для запуска персональной копии оффер-бота требуется подписка.\n"
            f"Стоимость: <code>{price:g} TON</code> на <code>{days} дней</code>.</blockquote>\n\n"
            f"Реквизиты для оплаты:\n"
            f"Адрес: <code>{wallet}</code>\n"
            f"Комментарий (Memo): <code>{memo}</code>\n\n"
            f"<blockquote>Обязательно укажите комментарий при переводе для автоматической активации.</blockquote>"
        )
        kb = subscription_keyboard(
            wallet=wallet,
            memo=memo,
            amount_ton=price,
            has_sub=False,
        )
        await send_menu(target=callback, user_id=user_id, text=text, reply_markup=kb)
        await callback.answer()
        return

    bot_token = user.get("bot_token") if user else None
    bot_username = user.get("bot_username") if user else None
    recipient = (user.get("recipient_username") if user else None) or "не задан"
    sub_date = format_sub_date(user.get("subscription_until") if user else None)
    is_active = bot_manager.is_bot_running(user_id)

    if not bot_token:
        status_line = "токен не добавлен"
    elif is_active:
        status_line = f"активен (@{bot_username})"
    else:
        status_line = f"остановлен (@{bot_username})"

    text = (
        f"<blockquote><b>Управление оффер-ботом</b>\n\n"
        f"Статус: <b>{status_line}</b>\n"
        f"Бот: <code>@{bot_username or 'не подключен'}</code>\n"
        f"Получатель: <code>@{html.escape(recipient)}</code>\n"
        f"Подписка активна: <code>{sub_date}</code></blockquote>\n\n"
        f"<blockquote>При принятии оффера покупателю будет отправлена ссылка на отправку подарка на аккаунт <code>@{html.escape(recipient)}</code>.</blockquote>"
    )

    kb = bot_management_keyboard(
        has_token=bool(bot_token),
        is_active=is_active,
        recipient=recipient,
    )
    await send_menu(target=callback, user_id=user_id, text=text, reply_markup=kb)
    await callback.answer()


# ---------------- Set/Change Bot Token ----------------
@dp.callback_query(F.data == "bot:set_token")
async def handle_set_token_start(callback: CallbackQuery, state: FSMContext):
    user_id = callback.from_user.id
    if not await is_subscription_active(user_id):
        await callback.answer("Сначала активируйте подписку.", show_alert=True)
        return

    await state.set_state(BotTokenState.waiting_for_token)
    text = (
        f"<blockquote><b>Подключение токена оффер-бота</b>\n\n"
        f"1. Перейдите в @BotFather в Telegram.\n"
        f"2. Создайте нового бота (<code>/newbot</code>) или выберите существующего (<code>/mybots</code>).\n"
        f"3. Скопируйте полученный API токен.\n"
        f"4. В @BotFather: <code>Bot Settings -> Secretary Mode -> ON</code>.\n"
        f"Только потом подключайте бота к Telegram Business!\n\n"
        f"Отправьте токен вашего бота в этот чат сообщением:</blockquote>"
    )
    await edit_or_send(callback, text=text, reply_markup=cancel_keyboard("menu:bot"))
    await callback.answer()


@dp.message(BotTokenState.waiting_for_token)
async def handle_bot_token_received(message: Message, state: FSMContext):
    token = message.text.strip()
    user_id = message.from_user.id

    if not await is_subscription_active(user_id):
        await state.clear()
        await message.answer("Срок подписки истек. Оформите подписку в меню.")
        return

    try:
        await message.delete()
    except Exception:
        pass

    checking_msg = await message.answer("Проверка токена и запуск бота...")
    try:
        success, msg, bot_uname = await bot_manager.start_user_bot(user_id, token)
    except Exception as e:
        logger.error(f"Unexpected error starting bot for user {user_id}: {e}", exc_info=True)
        success, msg, bot_uname = False, f"Внутренняя ошибка запуска: {e}", None

    if success:
        await state.clear()
        await checking_msg.edit_text(
            f"<blockquote><b>Оффер-бот успешно запущен</b>\n\n"
            f"Юзернейм бота: <code>@{bot_uname}</code></blockquote>\n\n"
            f"<blockquote><b>Подключение к Telegram Business:</b>\n"
            f"1. В @BotFather: <code>Bot Settings -> Secretary Mode -> ON</code>.\n"
            f"2. Только после этого: <b>Настройки -> Telegram Business -> Чат-боты</b> -> добавьте <code>@{bot_uname}</code>.\n\n"
            f"<b>Команда в чатах:</b>\n"
            f"<code>man &lt;ссылка&gt; &lt;цена&gt; STARS ru</code>\n\n"
            f"<b>Inline-режим:</b>\n"
            f"<code>@{bot_uname} &lt;slug&gt; &lt;цена&gt; STARS ru</code></blockquote>",
            reply_markup=back_to_menu_keyboard(),
        )
    else:
        await checking_msg.edit_text(
            f"<blockquote><b>Ошибка при запуске бота:</b>\n{html.escape(msg)}\n\n"
            f"Проверьте правильность токена и отправьте его снова или нажмите «Отмена».</blockquote>",
            reply_markup=cancel_keyboard("menu:bot"),
        )


# ---------------- Start / Pause Bot ----------------
@dp.callback_query(F.data == "bot:pause")
async def handle_bot_pause(callback: CallbackQuery):
    user_id = callback.from_user.id
    await bot_manager.stop_user_bot(user_id, mark_inactive=True)
    await callback.answer("Бот остановлен.", show_alert=True)
    await handle_bot_menu(callback, None)


@dp.callback_query(F.data == "bot:resume")
async def handle_bot_resume(callback: CallbackQuery):
    user_id = callback.from_user.id
    user = await get_user(user_id)
    token = user.get("bot_token") if user else None
    if not token:
        await callback.answer("Токен бота не настроен.", show_alert=True)
        return

    success, msg, uname = await bot_manager.start_user_bot(user_id, token)
    if success:
        await callback.answer("Бот запущен.", show_alert=True)
    else:
        await callback.answer(f"Ошибка запуска: {msg}", show_alert=True)
    await handle_bot_menu(callback, None)


# ---------------- Change Recipient (All settings in bot menu) ----------------
@dp.callback_query(F.data == "bot:set_recipient")
async def handle_set_recipient_start(callback: CallbackQuery, state: FSMContext):
    await state.set_state(RecipientState.waiting_for_recipient)
    text = (
        f"<blockquote><b>Смена получателя подарков</b>\n\n"
        f"Отправьте Telegram username (без @ или с @), на который покупатели должны отправлять подарки.\n"
        f"Пример: <code>my_receiver</code></blockquote>"
    )
    await edit_or_send(callback, text=text, reply_markup=cancel_keyboard("menu:bot"))
    await callback.answer()


@dp.message(RecipientState.waiting_for_recipient)
async def handle_recipient_received(message: Message, state: FSMContext):
    raw_text = message.text.strip().lstrip("@")
    if not RECIPIENT_PATTERN.match(raw_text):
        await message.answer(
            "Неверный формат username. Введите от 3 до 32 символов (буквы, цифры, подчёркивание).\nПопробуйте ещё раз:",
            reply_markup=cancel_keyboard("menu:bot"),
        )
        return

    await update_recipient(message.from_user.id, raw_text)
    await state.clear()

    await message.answer(
        f"<blockquote><b>Получатель обновлен</b>\n\n"
        f"Новый получатель: <code>@{html.escape(raw_text)}</code>\n"
        f"Все новые офферы и кнопки передачи подарков будут вести на этот аккаунт.</blockquote>",
        reply_markup=back_to_menu_keyboard(),
    )


# ---------------- Help / Instructions ----------------
@dp.callback_query(F.data == "menu:help")
async def handle_help_menu(callback: CallbackQuery):
    photo_file = os.path.join(os.path.dirname(__file__), "photo_2026-11-10_03-22-35.jpg")
    text = (
        f"<blockquote><b>Инструкция по использованию</b>\n\n"
        f"1. Настройка в @BotFather:\n"
        f"• <code>/newbot</code> -> скопируйте токен в меню «Мой оффер-бот».\n"
        f"• <b>Обязательно включите:</b>\n"
        f"<code>Bot Settings -> Secretary Mode -> ON</code>\n\n"
        f"2. Подключение к Telegram Business:\n"
        f"• <b>Только после Secretary Mode</b>:\n"
        f"Настройки -> Telegram Business -> Чат-боты -> добавьте вашего бота и разрешите доступ к чатам.\n\n"
        f"3. Формат команд для создания оффера в чатах:\n"
        f"<code>man &lt;ссылка_или_slug&gt; &lt;цена&gt; [STARS|GRAM] [ru|en|ch|ar]</code>\n\n"
        f"Примеры:\n"
        f"• <code>man t.me/nft/SpicedWine-32395 2500 STARS ru</code>\n"
        f"• <code>man PlushPepe-1 450 GRAM en</code>\n\n"
        f"Бот удалит команду и отправит карточку предложения (как на фото) с кнопками «Принять» и «Отклонить».\n\n"
        f"4. Передача подарка:\n"
        f"При нажатии «Принять» карточка обновляется на передачу подарка с кнопкой на ваш юзернейм получателя (<code>tg://send_gift?to=&lt;получатель&gt;</code>), а вам приходит уведомление.</blockquote>"
    )

    target_bot = getattr(callback, "bot", None) or main_bot
    if os.path.exists(photo_file) and target_bot:
        try:
            await callback.message.delete()
        except Exception:
            pass
        await target_bot.send_photo(
            chat_id=callback.from_user.id,
            photo=FSInputFile(photo_file),
            caption=text,
            reply_markup=back_to_menu_keyboard(),
            parse_mode=ParseMode.HTML,
        )
    else:
        await edit_or_send(callback, text=text, reply_markup=back_to_menu_keyboard())
    await callback.answer()


# ---------------- Admin Panel ----------------
@dp.message(Command("admin"))
async def handle_cmd_admin(message: Message, state: FSMContext):
    await state.clear()
    if not is_admin(message.from_user.id):
        return

    stats = await get_admin_stats()
    wallet = await get_active_wallet()
    log_chat = await get_active_log_chat_id()
    log_topic = await get_active_log_topic_id()
    log_info = f"{log_chat} (топик: {log_topic})" if log_topic else (str(log_chat) if log_chat else "не настроен")

    text = (
        f"<blockquote><b>Панель администратора</b>\n\n"
        f"Пользователей: <code>{stats['total_users']}</code>\n"
        f"Активных подписок: <code>{stats['active_subs']}</code>\n"
        f"Работающих ботов: <code>{stats['active_bots']}</code>\n"
        f"Создано офферов: <code>{stats['total_offers']}</code>\n"
        f"Принято офферов: <code>{stats['accepted_offers']}</code>\n"
        f"Оплачено: <code>{stats['total_ton']} TON</code>\n\n"
        f"TON кошелек: <code>{wallet}</code>\n"
        f"Лог-чат: <code>{log_info}</code></blockquote>"
    )

    await message.answer(text=text, reply_markup=admin_keyboard())


@dp.callback_query(F.data.in_({"admin:home", "admin:stats"}))
async def handle_admin_home(callback: CallbackQuery, state: Optional[FSMContext] = None):
    if state is not None:
        await state.clear()
    if not is_admin(callback.from_user.id):
        await callback.answer("Доступ запрещен.", show_alert=True)
        return

    stats = await get_admin_stats()
    wallet = await get_active_wallet()
    log_chat = await get_active_log_chat_id()
    log_topic = await get_active_log_topic_id()
    log_info = f"{log_chat} (топик: {log_topic})" if log_topic else (str(log_chat) if log_chat else "не настроен")

    text = (
        f"<blockquote><b>Панель администратора</b>\n\n"
        f"Пользователей: <code>{stats['total_users']}</code>\n"
        f"Активных подписок: <code>{stats['active_subs']}</code>\n"
        f"Работающих ботов: <code>{stats['active_bots']}</code>\n"
        f"Создано офферов: <code>{stats['total_offers']}</code>\n"
        f"Принято офферов: <code>{stats['accepted_offers']}</code>\n"
        f"Оплачено: <code>{stats['total_ton']} TON</code>\n\n"
        f"TON кошелек: <code>{wallet}</code>\n"
        f"Лог-чат: <code>{log_info}</code></blockquote>"
    )

    await edit_or_send(callback, text=text, reply_markup=admin_keyboard())
    await callback.answer()


@dp.callback_query(F.data.startswith("admin:users"))
async def handle_admin_users(callback: CallbackQuery, state: FSMContext):
    await state.clear()
    if not is_admin(callback.from_user.id):
        await callback.answer("Доступ запрещен.", show_alert=True)
        return

    parts = callback.data.split(":")
    page = int(parts[2]) if len(parts) >= 3 and parts[2].isdigit() else 0

    users = await get_all_users()
    total_users = len(users)
    per_page = 5
    total_pages = max(1, (total_users + per_page - 1) // per_page)
    page = max(0, min(page, total_pages - 1))

    start_idx = page * per_page
    end_idx = start_idx + per_page
    page_users = users[start_idx:end_idx]

    now_iso = datetime.now(timezone.utc).isoformat()

    lines = [
        f"<blockquote><b>Список пользователей (Всего: {total_users})</b>\n"
        f"Страница {page + 1} из {total_pages}</blockquote>\n",
    ]

    if not page_users:
        lines.append("<blockquote>В базе данных пока нет пользователей.</blockquote>")
    else:
        for idx, u in enumerate(page_users, start=start_idx + 1):
            uid = u["user_id"]
            uname = f"@{u['username']}" if u.get("username") else "без username"
            full_name = html.escape(u.get("full_name") or "")

            sub_until = u.get("subscription_until")
            if sub_until and sub_until > now_iso:
                dt_str = format_sub_date(sub_until)
                sub_status = f"Активна (до {dt_str})"
            else:
                sub_status = "Не активна"

            bot_uname = u.get("bot_username")
            if bot_uname:
                is_active = bool(u.get("is_bot_active", 1))
                bot_status = f"@{bot_uname} ({'работает' if is_active else 'остановлен'})"
            else:
                bot_status = "не настроен"

            recipient = u.get("recipient_username")
            rec_str = f"@{recipient}" if recipient else "не задан"

            user_block = (
                f"<blockquote><b>{idx}. {uname}</b> (<code>{uid}</code>)\n"
                f"Имя: {full_name}\n"
                f"Подписка: <code>{sub_status}</code>\n"
                f"Бот: <code>{bot_status}</code>\n"
                f"Получатель: <code>{rec_str}</code></blockquote>"
            )
            lines.append(user_block)

    text = "\n".join(lines)
    await edit_or_send(
        callback,
        text=text,
        reply_markup=admin_users_keyboard(page=page, total_pages=total_pages),
    )
    await callback.answer()


@dp.callback_query(F.data == "noop")
async def handle_noop(callback: CallbackQuery):
    await callback.answer()


@dp.callback_query(F.data == "admin:give_sub")
async def handle_admin_give_sub_start(callback: CallbackQuery, state: FSMContext):
    if not is_admin(callback.from_user.id):
        return
    await state.set_state(AdminState.waiting_for_sub_target)
    text = (
        "<blockquote><b>Выдача подписки</b>\n\n"
        "Введите Telegram User ID (число) или Username пользователя для выдачи подписки:</blockquote>"
    )
    await edit_or_send(
        callback,
        text=text,
        reply_markup=cancel_keyboard("admin:home"),
    )
    await callback.answer()


@dp.message(AdminState.waiting_for_sub_target)
async def handle_admin_sub_target(message: Message, state: FSMContext):
    target_raw = message.text.strip().lstrip("@")
    target_id = None

    if target_raw.isdigit():
        target_id = int(target_raw)
    else:
        users = await get_all_users()
        for u in users:
            if (u.get("username") or "").lower() == target_raw.lower():
                target_id = u["user_id"]
                break

    if not target_id:
        await message.answer(
            f"<blockquote>Пользователь '{target_raw}' не найден в базе данных.\n"
            f"Введите цифровой Telegram User ID (например <code>8991619147</code>) или отправьте username существующего пользователя:</blockquote>",
            reply_markup=cancel_keyboard("admin:home"),
        )
        return

    await state.update_data(target_id=target_id)
    await state.set_state(AdminState.waiting_for_sub_days)
    await message.answer(
        f"<blockquote>Пользователь выбран: <code>{target_id}</code>\n\n"
        f"Укажите количество дней подписки (например, 7, 14, 30, 365):</blockquote>",
        reply_markup=cancel_keyboard("admin:home"),
    )


@dp.message(AdminState.waiting_for_sub_days)
async def handle_admin_sub_days(message: Message, state: FSMContext):
    days_raw = message.text.strip()
    if not days_raw.isdigit() or int(days_raw) <= 0:
        await message.answer(
            "<blockquote>Введите положительное число дней (например, 7):</blockquote>",
            reply_markup=cancel_keyboard("admin:home"),
        )
        return

    days = int(days_raw)
    data = await state.get_data()
    target_id = data.get("target_id")
    await state.clear()

    if not target_id:
        await message.answer("Ошибка: пользователь не определен.", reply_markup=admin_keyboard())
        return

    new_until = await extend_subscription(target_id, days)
    dt_formatted = format_sub_date(new_until)

    target_user = await get_user(target_id)
    if target_user and target_user.get("bot_token") and not bot_manager.is_bot_running(target_id):
        await bot_manager.start_user_bot(target_id, target_user["bot_token"])

    try:
        target_bot = message.bot or main_bot
        if target_bot:
            await target_bot.send_message(
                chat_id=target_id,
                text=(
                    f"<blockquote><b>Вам начислена подписка</b>\n\n"
                    f"Добавлено: <code>+{days} дней</code>\n"
                    f"Подписка активна до: <code>{dt_formatted}</code>\n\n"
                    f"Вы можете настроить и запустить оффер-бота в меню «Мой оффер-бот».</blockquote>"
                ),
            )
    except Exception:
        pass

    await message.answer(
        f"<blockquote>Подписка для <code>{target_id}</code> успешно продлена на <code>+{days} дней</code>\n"
        f"Активна до: <code>{dt_formatted}</code></blockquote>",
        reply_markup=admin_keyboard(),
    )


@dp.callback_query(F.data == "admin:wallet")
async def handle_admin_change_wallet(callback: CallbackQuery, state: FSMContext):
    if not is_admin(callback.from_user.id):
        return
    await state.set_state(AdminState.waiting_for_wallet)
    cur_wallet = await get_active_wallet()
    await edit_or_send(
        callback,
        text=(
            f"<blockquote><b>Настройка TON кошелька</b>\n\n"
            f"Текущий TON кошелек:\n<code>{cur_wallet}</code>\n\n"
            f"Отправьте новый адрес TON кошелька (формат UQ... или EQ...):</blockquote>"
        ),
        reply_markup=cancel_keyboard("admin:home"),
    )
    await callback.answer()


@dp.message(AdminState.waiting_for_wallet)
async def handle_admin_wallet_received(message: Message, state: FSMContext):
    new_wallet = message.text.strip()
    if not is_valid_ton_address(new_wallet):
        await message.answer(
            "<blockquote><b>Неверный адрес TON</b>\n\n"
            "Адрес должен быть действительным TON адресом (Base64url 48 символов, например <code>UQ...</code> / <code>EQ...</code> или Raw <code>0:...</code>) с корректной контрольной суммой.\n\n"
            "Попробуйте ещё раз или нажмите «Отмена»:</blockquote>",
            reply_markup=cancel_keyboard("admin:home"),
        )
        return

    await set_setting("ton_wallet_address", new_wallet)
    await state.clear()
    await message.answer(
        f"<blockquote><b>TON кошелек успешно обновлен</b>\n\n"
        f"Новый адрес:\n<code>{new_wallet}</code>\n\n"
        f"Все новые платежи и проверки оплаты будут использовать этот адрес.</blockquote>",
        reply_markup=admin_keyboard(),
    )


@dp.callback_query(F.data == "admin:broadcast")
async def handle_admin_broadcast_start(callback: CallbackQuery, state: FSMContext):
    if not is_admin(callback.from_user.id):
        return
    await state.set_state(AdminState.waiting_for_broadcast)
    await edit_or_send(
        callback,
        text=(
            "<blockquote><b>Рассылка сообщений</b>\n\n"
            "Отправьте текст сообщения для рассылки всем пользователям бота:</blockquote>"
        ),
        reply_markup=cancel_keyboard("admin:home"),
    )
    await callback.answer()


@dp.message(AdminState.waiting_for_broadcast)
async def handle_admin_broadcast_send(message: Message, state: FSMContext):
    broadcast_text = message.text or message.caption or ""
    if not broadcast_text.strip():
        await message.answer(
            "<blockquote>Отправьте текстовое сообщение для рассылки или нажмите «Отмена»:</blockquote>",
            reply_markup=cancel_keyboard("admin:home"),
        )
        return

    await state.clear()
    users = await get_all_users()
    sent = 0
    errors = 0

    progress_msg = await message.answer(f"<blockquote>Рассылка для {len(users)} пользователей...</blockquote>")

    for u in users:
        uid = u["user_id"]
        try:
            target_bot = message.bot or main_bot
            if target_bot:
                await target_bot.send_message(chat_id=uid, text=broadcast_text, parse_mode=None)
                sent += 1
                await asyncio.sleep(0.05)
        except Exception:
            errors += 1

    await progress_msg.edit_text(
        f"<blockquote><b>Рассылка завершена</b>\n\n"
        f"Доставлено: <code>{sent}</code>\n"
        f"Ошибок: <code>{errors}</code></blockquote>",
        reply_markup=admin_keyboard(),
    )


# ---------------- Admin Log Chat (/log_chat) ----------------
@dp.message(Command("log_chat"))
async def handle_cmd_log_chat(message: Message):
    if not is_admin(message.from_user.id):
        return

    text_tokens = message.text.strip().split()

    # Disconnect option: /log_chat off or /log_chat 0
    if len(text_tokens) >= 2 and text_tokens[1].lower() in {"off", "0", "disable", "отключить"}:
        await set_setting("log_chat_id", "")
        await set_setting("log_topic_id", "")
        await message.answer(
            "<blockquote><b>Лог-чат отключен</b>\n\n"
            "Отправка логов приостановлена. Чтобы снова привязать чат, напишите <code>/log_chat</code> в нужной группе или топике.</blockquote>"
        )
        return

    # Explicit IDs option: /log_chat <chat_id> [topic_id]
    if len(text_tokens) >= 2 and text_tokens[1].lstrip("-").isdigit():
        chat_id = int(text_tokens[1])
        topic_id = int(text_tokens[2]) if len(text_tokens) >= 3 and text_tokens[2].isdigit() else None
        await set_setting("log_chat_id", str(chat_id))
        await set_setting("log_topic_id", str(topic_id) if topic_id else "")
        topic_str = f"<code>{topic_id}</code>" if topic_id else "основной / без топика"
        await message.answer(
            f"<blockquote><b>Лог-чат успешно привязан</b>\n\n"
            f"<b>Chat ID:</b> <code>{chat_id}</code>\n"
            f"<b>Топик:</b> {topic_str}\n\n"
            f"Все уведомления (новые пользователи, принятые офферы, оплаты) теперь будут отправляться сюда.</blockquote>"
        )
        return

    # Automatic binding to current chat & thread: just write /log_chat in the chat/topic!
    chat_id = message.chat.id
    topic_id = message.message_thread_id
    chat_title = html.escape(message.chat.title or message.chat.full_name or str(chat_id))

    await set_setting("log_chat_id", str(chat_id))
    await set_setting("log_topic_id", str(topic_id) if topic_id else "")

    topic_str = f"<code>{topic_id}</code>" if topic_id else "основной / без топика"
    await message.answer(
        f"<blockquote><b>Лог-чат успешно привязан</b>\n\n"
        f"<b>Чат:</b> {chat_title}\n"
        f"<b>Chat ID:</b> <code>{chat_id}</code>\n"
        f"<b>Топик:</b> {topic_str}\n\n"
        f"Все уведомления о новых пользователях, оплатах подписок и принятых офферах теперь будут приходить сюда.</blockquote>"
    )


# ---------------- Admin Commands /give_sub and /remove_sub ----------------
@dp.message(Command("give_sub"))
async def handle_cmd_give_sub(message: Message):
    if not is_admin(message.from_user.id):
        return

    tokens = message.text.strip().split()
    if len(tokens) < 2:
        await message.answer("Использование: <code>/give_sub &lt;user_id&gt; [дни=7]</code>")
        return

    target_raw = tokens[1]
    days = int(tokens[2]) if len(tokens) >= 3 and tokens[2].isdigit() else 7

    if not target_raw.isdigit():
        await message.answer("User ID должен быть числом.")
        return

    target_id = int(target_raw)
    new_until = await extend_subscription(target_id, days)
    dt_formatted = format_sub_date(new_until)

    u = await get_user(target_id)
    if u and u.get("bot_token") and not bot_manager.is_bot_running(target_id):
        await bot_manager.start_user_bot(target_id, u["bot_token"])

    try:
        target_bot = message.bot or main_bot
        if target_bot:
            await target_bot.send_message(
                chat_id=target_id,
                text=f"Вам выдана подписка на +{days} дней ({dt_formatted}).",
            )
    except Exception:
        pass

    await message.answer(f"Подписка для <code>{target_id}</code> продлена на +{days} дней ({dt_formatted}).")


@dp.message(Command("remove_sub"))
async def handle_cmd_remove_sub(message: Message):
    if not is_admin(message.from_user.id):
        return

    tokens = message.text.strip().split()
    if len(tokens) < 2 or not tokens[1].isdigit():
        await message.answer("Использование: <code>/remove_sub &lt;user_id&gt;</code>")
        return

    target_id = int(tokens[1])
    await revoke_subscription(target_id)
    await bot_manager.stop_user_bot(target_id, mark_inactive=True)
    await message.answer(f"Подписка для <code>{target_id}</code> аннулирована, бот остановлен.")


# ---------------- Application Lifecycle ----------------
async def main():
    logger.info("Initializing OfferKam Database...")
    await init_db()

    if not config.BOT_TOKEN:
        logger.warning(
            "BOT_TOKEN is empty in .env! Please set your main bot token in /home/qqwwdd/Desktop/offerkam/.env"
        )

    bot_manager.init_manager(main_bot)

    if config.BOT_TOKEN:
        set_main_bot(main_bot)
        try:
            me = await main_bot.get_me()
            logger.info(f"Main Bot initialized as @{me.username} ({me.full_name})")
        except Exception as e:
            logger.error(f"Failed to connect to Main Bot with BOT_TOKEN: {e}")

        await bot_manager.start_all_active_bots()
        bot_manager.start_background_tasks()

        logger.info("Starting Main Bot polling...")
        try:
            await dp.start_polling(main_bot)
        finally:
            await bot_manager.shutdown()
            await main_bot.session.close()
    else:
        logger.info(
            "Main bot polling not started because BOT_TOKEN is empty. Set it in .env to run."
        )


if __name__ == "__main__":
    asyncio.run(main())
