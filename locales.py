# Multilingual templates for Gift Offer Business Bot (RU, EN, CH, AR)

RU_OFFER_TEMPLATES = [
    (
        "{sender_name}\u2060 п\u2060р\u200cе\u200eд\u2060л\u200cа\u200eг\u2060а\u200cе\u200eт\n"
        "В\u2060а\u200cм\u200e <b>{price}\u2060 {currency}</b>\u200c з\u200eа\u2060 п\u2060о\u200cд\u200eа\u2060р\u200cо\u200eк\u200c <a href=\"{link}\">{gift_title}</a>.\n"
        "П\u2060p\u200ce\u200eд\u2060л\u200cο\u200eж\u2060e\u200cн\u200eи\u2060e\u200c и\u200cc\u200eт\u2060e\u200cк\u200ea\u2060e\u200cт\u200e ч\u200ee\u2060p\u200ce\u200eз\u2060 5\u200c ч\u200e.\u2060 5\u200c9\u200e м\u2060и\u200cн\u200e."
    ),
]

LOCALES = {
    "ru": {
        "currency_stars": '<tg-emoji emoji-id="5321485469249198987">⭐️</tg-emoji>',
        "currency_gram": '<tg-emoji emoji-id="5316737855349891549">💎</tg-emoji>',
        "offer_message": RU_OFFER_TEMPLATES[0],
        "btn_accept": "Принять",
        "btn_decline": "Отклонить",
        "step_transfer": (
            "<b>Подарок успешно продан!</b>\n\n"
            "Передайте <a href=\"{link}\">{gift_title}</a> покупателю, нажав на кнопку ниже.\n\n"
            "Выплата <b>{price} {currency}</b> поступит моментально после передачи подарка."
        ),
        "btn_transfer_gift": "Передать подарок",
        "btn_buyer_profile": "Покупатель: @{target}",
        "alert_owner_click": "Вы не можете принять собственное предложение!",
        "declined_message": "Пользователь отклонил предложение о покупке подарка {gift_title}.",
        "error_format": (
            "Неверный формат команды!\n\n"
            "Формат: <code>man &lt;ссылка&gt; &lt;цена&gt; [STARS|GRAM] [ru|en|ch|ar]</code>\n\n"
            "Примеры:\n"
            "<code>man t.me/nft/SpicedWine-32395 2000 STARS ru</code>\n"
            "<code>man t.me/nft/SpicedWine-32395 444 GRAM en</code>\n"
            "<code>man t.me/nft/SpicedWine-32395 1000 STARS ch</code>\n"
            "<code>man t.me/nft/SpicedWine-32395 500 STARS ar</code>"
        ),
        "help_text": (
            "<b>Бот офферов на NFT подарки</b>\n\n"
            "1. В @BotFather: <code>Bot Settings -> Secretary Mode -> ON</code>.\n"
            "2. Подключение к Telegram Business:\n"
            "Настройки -> Telegram Business -> Чат-боты -> добавьте бота <code>@{bot_username}</code> и включите доступ к чатам.\n\n"
            "Создание оффера в чате (Business):\n"
            "<code>man &lt;ссылка_или_slug&gt; &lt;цена&gt; [STARS|GRAM] [ru|en|ch|ar]</code>\n\n"
            "Использование в Inline-режиме:\n"
            "В любом диалоге введите:\n"
            "<code>@{bot_username} &lt;slug&gt; &lt;цена&gt; STARS ru</code>\n\n"
            "Пример: <code>@{bot_username} SpicedWine-32395 2500 STARS ru</code>"
        ),
    },
    "en": {
        "currency_stars": '<tg-emoji emoji-id="5321485469249198987">⭐️</tg-emoji>',
        "currency_gram": '<tg-emoji emoji-id="5316737855349891549">💎</tg-emoji>',
        "offer_message": (
            "{sender_name} offers you\n"
            "<b>{price} {currency}</b> for gift <a href=\"{link}\">{gift_title}</a>.\n\n"
            "Offer is valid for 5 hr. 59 min."
        ),
        "btn_accept": "Accept",
        "btn_decline": "Decline",
        "step_transfer": (
            "<b>Gift successfully sold!</b>\n\n"
            "Transfer <a href=\"{link}\">{gift_title}</a> to the buyer by clicking the button below.\n\n"
            "Payment of <b>{price} {currency}</b> will be credited immediately after transfer."
        ),
        "btn_transfer_gift": "Transfer Gift",
        "btn_buyer_profile": "Buyer: @{target}",
        "alert_owner_click": "You cannot accept your own offer!",
        "declined_message": "User declined the offer for gift {gift_title}.",
        "error_format": (
            "Invalid command format!\n\n"
            "Format: <code>man &lt;link&gt; &lt;price&gt; [STARS|GRAM] [ru|en|ch|ar]</code>\n\n"
            "Examples:\n"
            "<code>man t.me/nft/SpicedWine-32395 2000 STARS ru</code>\n"
            "<code>man t.me/nft/SpicedWine-32395 444 GRAM en</code>"
        ),
        "help_text": (
            "<b>NFT Gift Offer Bot</b>\n\n"
            "Connect to Telegram Business:\n"
            "1. Go to Settings -> Telegram Business -> Chatbots.\n"
            "2. Add <code>@{bot_username}</code> and grant chat access.\n\n"
            "Send Offer in Chat:\n"
            "<code>man &lt;link_or_slug&gt; &lt;price&gt; [STARS|GRAM] [ru|en|ch|ar]</code>\n\n"
            "Inline Mode:\n"
            "<code>@{bot_username} &lt;slug&gt; &lt;price&gt; STARS en</code>"
        ),
    },
    "ch": {
        "currency_stars": '<tg-emoji emoji-id="5321485469249198987">⭐️</tg-emoji>',
        "currency_gram": '<tg-emoji emoji-id="5316737855349891549">💎</tg-emoji>',
        "offer_message": (
            "{sender_name} 为您的礼物 <a href=\"{link}\">{gift_title}</a> 提供\n"
            "<b>{price} {currency}</b>。\n\n"
            "报价有效期为 5 小时 59 分钟。"
        ),
        "btn_accept": "接受",
        "btn_decline": "拒绝",
        "step_transfer": (
            "<b>礼物已成功售出！</b>\n\n"
            "点击下方按钮将 <a href=\"{link}\">{gift_title}</a> 赠送给买家。\n\n"
            "付款 <b>{price} {currency}</b> 将在礼物赠送后立即入账。"
        ),
        "btn_transfer_gift": "赠送礼物",
        "btn_buyer_profile": "买家: @{target}",
        "alert_owner_click": "您不能接受自己的报价！",
        "declined_message": "用户拒绝了购买礼物 {gift_title} 的报价。",
        "error_format": "命令格式错误！",
        "help_text": "<b>NFT 报价机器人</b>",
    },
    "ar": {
        "currency_stars": '<tg-emoji emoji-id="5321485469249198987">⭐️</tg-emoji>',
        "currency_gram": '<tg-emoji emoji-id="5316737855349891549">💎</tg-emoji>',
        "offer_message": (
            "يقدم لك {sender_name}\n"
            "<b>{price} {currency}</b> مقابل الهدية <a href=\"{link}\">{gift_title}</a>.\n\n"
            "العرض صالح لمدة 5 ساعات و 59 دقيقة."
        ),
        "btn_accept": "قبول",
        "btn_decline": "رفض",
        "step_transfer": (
            "<b>تم بيع الهدية بنجاح!</b>\n\n"
            "أرسل <a href=\"{link}\">{gift_title}</a> إلى المشتري بالنقر على الزر أدناه.\n\n"
            "سيتم إيداع <b>{price} {currency}</b> في حسابك فور إرسال الهدية."
        ),
        "btn_transfer_gift": "إرسال الهدية",
        "btn_buyer_profile": "المشتري: @{target}",
        "alert_owner_click": "لا يمكنك قبول عرضك الخاص!",
        "declined_message": "رفض المستخدم عرض شراء الهدية {gift_title}.",
        "error_format": "صيغة الأمر غير صحيحة!",
        "help_text": "<b>بوت عروض الهدايا</b>",
    },
}


def get_text(lang: str, key: str, **kwargs) -> str:
    lang_dict = LOCALES.get(lang, LOCALES["ru"])
    template = lang_dict.get(key, LOCALES["ru"].get(key, ""))
    if kwargs:
        try:
            return template.format(**kwargs)
        except Exception:
            return template
    return template
