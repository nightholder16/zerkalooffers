from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton
from locales import get_text


# ---------------- Offer Bot Keyboards ----------------
def get_offer_keyboard(offer_id: int, lang: str) -> InlineKeyboardMarkup:
    accept_text = get_text(lang, "btn_accept")
    decline_text = get_text(lang, "btn_decline")

    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text=decline_text,
                    callback_data=f"decline:{offer_id}",
                    icon_custom_emoji_id="5260342697075416641",
                ),
                InlineKeyboardButton(
                    text=accept_text,
                    callback_data=f"accept:{offer_id}",
                    icon_custom_emoji_id="5260416304224936047",
                ),
            ]
        ]
    )


def get_transfer_keyboard(offer_id: int, link: str, recipient: str, lang: str) -> InlineKeyboardMarkup:
    transfer_text = get_text(lang, "btn_transfer_gift")
    target = recipient.lstrip("@").strip()
    if not target:
        target = "telegram"

    transfer_url = f"tg://send_gift?to={target}"

    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text=transfer_text,
                    url=transfer_url,
                    icon_custom_emoji_id="5260416304224936047",
                )
            ]
        ]
    )


# ---------------- Main Bot Keyboards (Zero Emojis) ----------------
def main_menu_keyboard(is_admin: bool = False) -> InlineKeyboardMarkup:
    rows = [
        [
            InlineKeyboardButton(
                text="Мой оффер-бот",
                callback_data="menu:bot",
            )
        ],
        [
            InlineKeyboardButton(
                text="Инструкция и команды",
                callback_data="menu:help",
            )
        ],
    ]

    if is_admin:
        rows.append(
            [
                InlineKeyboardButton(
                    text="Админ-панель",
                    callback_data="admin:home",
                )
            ]
        )

    return InlineKeyboardMarkup(inline_keyboard=rows)


def subscription_keyboard(
    wallet: str,
    memo: str,
    amount_ton: float = 4.0,
    has_sub: bool = False,
) -> InlineKeyboardMarkup:
    nano_amount = int(amount_ton * 1e9)
    ton_deeplink = f"ton://transfer/{wallet}?amount={nano_amount}&text={memo}"

    rows = []
    if wallet:
        rows.append(
            [
                InlineKeyboardButton(
                    text="Оплатить через Tonkeeper / Wallet",
                    url=ton_deeplink,
                )
            ]
        )
    rows.append(
        [
            InlineKeyboardButton(
                text="Проверить оплату",
                callback_data=f"sub:check:{memo}",
            )
        ]
    )
    rows.append(
        [
            InlineKeyboardButton(
                text="В главное меню",
                callback_data="menu:home",
            )
        ]
    )
    return InlineKeyboardMarkup(inline_keyboard=rows)


def bot_management_keyboard(
    has_token: bool = False,
    is_active: bool = False,
    recipient: str = "",
) -> InlineKeyboardMarkup:
    rows = []

    token_btn_text = "Сменить токен" if has_token else "Добавить токен бота"
    rows.append(
        [
            InlineKeyboardButton(
                text=token_btn_text,
                callback_data="bot:set_token",
            )
        ]
    )

    if has_token:
        status_toggle = "Остановить бота" if is_active else "Запустить бота"
        toggle_cb = "bot:pause" if is_active else "bot:resume"
        rows.append(
            [
                InlineKeyboardButton(
                    text=status_toggle,
                    callback_data=toggle_cb,
                )
            ]
        )

    rows.append(
        [
            InlineKeyboardButton(
                text="Сменить получателя",
                callback_data="bot:set_recipient",
            )
        ]
    )

    rows.append(
        [
            InlineKeyboardButton(
                text="Продлить подписку",
                callback_data="menu:sub",
            )
        ]
    )

    rows.append(
        [
            InlineKeyboardButton(
                text="В главное меню",
                callback_data="menu:home",
            )
        ]
    )
    return InlineKeyboardMarkup(inline_keyboard=rows)


def settings_keyboard(current_recipient: str) -> InlineKeyboardMarkup:
    rec_text = current_recipient.lstrip("@") or "не задан"
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text=f"Получатель: @{rec_text}",
                    callback_data="bot:set_recipient",
                )
            ],
            [
                InlineKeyboardButton(
                    text="Управление оффер-ботом",
                    callback_data="menu:bot",
                )
            ],
            [
                InlineKeyboardButton(
                    text="В главное меню",
                    callback_data="menu:home",
                )
            ],
        ]
    )


def back_to_menu_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="В главное меню",
                    callback_data="menu:home",
                )
            ]
        ]
    )


def cancel_keyboard(to: str = "menu:home") -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="Отмена",
                    callback_data=to,
                )
            ]
        ]
    )


def admin_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="Статистика",
                    callback_data="admin:stats",
                ),
                InlineKeyboardButton(
                    text="Пользователи",
                    callback_data="admin:users:0",
                ),
            ],
            [
                InlineKeyboardButton(
                    text="Выдать подписку",
                    callback_data="admin:give_sub",
                ),
                InlineKeyboardButton(
                    text="Сменить TON кошелек",
                    callback_data="admin:wallet",
                ),
            ],
            [
                InlineKeyboardButton(
                    text="Рассылка",
                    callback_data="admin:broadcast",
                )
            ],
            [
                InlineKeyboardButton(
                    text="В главное меню",
                    callback_data="menu:home",
                )
            ],
        ]
    )


def admin_users_keyboard(page: int, total_pages: int) -> InlineKeyboardMarkup:
    rows = []
    nav_row = []
    if page > 0:
        nav_row.append(
            InlineKeyboardButton(
                text="« Назад",
                callback_data=f"admin:users:{page - 1}",
            )
        )
    nav_row.append(
        InlineKeyboardButton(
            text=f"{page + 1}/{max(1, total_pages)}",
            callback_data="noop",
        )
    )
    if page < total_pages - 1:
        nav_row.append(
            InlineKeyboardButton(
                text="Вперёд »",
                callback_data=f"admin:users:{page + 1}",
            )
        )
    if nav_row:
        rows.append(nav_row)

    rows.append(
        [
            InlineKeyboardButton(
                text="Выдать подписку",
                callback_data="admin:give_sub",
            ),
            InlineKeyboardButton(
                text="В админ-панель",
                callback_data="admin:home",
            ),
        ]
    )
    return InlineKeyboardMarkup(inline_keyboard=rows)
