import re
from typing import Optional, Tuple


def parse_gift_info(link: str) -> Tuple[str, str, str]:
    """
    Parses NFT/gift link and extracts clean title and formatted link.
    Returns (gift_title, full_link, slug)
    Examples:
        t.me/nft/SpicedWine-32395 -> ('Spiced Wine #32395', 'https://t.me/nft/SpicedWine-32395', 'SpicedWine-32395')
    """
    cleaned = link.strip().replace("http://", "").replace("https://", "")
    if not cleaned.startswith("t.me/"):
        cleaned = f"t.me/nft/{cleaned}"

    full_link = f"https://{cleaned}"

    match = re.search(r"t\.me/nft/([A-Za-z0-9_-]+)", full_link)
    if not match:
        # fallback: use last path segment or raw input
        slug = cleaned.rstrip("/").split("/")[-1]
    else:
        slug = match.group(1)

    # Check pattern like SpicedWine-32395 or SpicedWine_32395
    slug_match = re.match(r"^([A-Za-z]+)[-_](\d+)$", slug)
    if slug_match:
        raw_name = slug_match.group(1)
        number = slug_match.group(2)
        # Separate camel case: SpicedWine -> Spiced Wine
        words = re.sub(r"([a-z])([A-Z])", r"\1 \2", raw_name)
        gift_title = f"{words} #{number}"
    else:
        # Try generic split by hyphen/underscore
        parts = re.split(r"[-_]", slug)
        if len(parts) >= 2 and parts[-1].isdigit():
            name_part = " ".join(parts[:-1])
            name_part = re.sub(r"([a-z])([A-Z])", r"\1 \2", name_part)
            gift_title = f"{name_part.title()} #{parts[-1]}"
        else:
            gift_title = slug.replace("-", " ").replace("_", " ").title()

    return gift_title, full_link, slug


def parse_buy_command(text: str) -> Optional[dict]:
    """
    Parses:
    man <link> <price> [STARS|GRAM] [ru|en|cn]
    or legacy good / fg / /buy <link> <price> ...

    Supports flexible ordering of currency and language:
    man t.me/nft/SpicedWine-32395 2000 STARS ru
    man t.me/nft/SpicedWine-32395 444 GRAM en
    man t.me/nft/SpicedWine-32395 1000 STARS cn
    man t.me/nft/SpicedWine-32395 2000
    """
    tokens = text.strip().split()
    if len(tokens) < 3:
        return None

    cmd = tokens[0].lower()
    if not (cmd in ["man", "/man", "good", "/good", "fg", "/fg"] or cmd.startswith("/buy")):
        return None

    link = tokens[1]
    price = tokens[2]

    # Validate price format (numbers only or with k/m)
    clean_price = price.replace(",", "").replace(".", "").replace("k", "000").replace("K", "000")
    if not clean_price.isdigit():
        return None

    currency = "STARS"
    lang = "ru"

    remaining = [t.lower() for t in tokens[3:]]
    for token in remaining:
        if token in ["stars", "star", "звезды", "звёзд", "звезд"]:
            currency = "STARS"
        elif token in ["gram", "grams", "ton", "тон", "грам"]:
            currency = "GRAM"
        elif token in ["ru", "rus", "рус"]:
            lang = "ru"
        elif token in ["en", "eng", "англ"]:
            lang = "en"
        elif token in ["ch", "cn", "zh", "кит", "китай"]:
            lang = "ch"
        elif token in ["ar", "ara", "араб", "арабский"]:
            lang = "ar"

    gift_title, full_link, slug = parse_gift_info(link)

    return {
        "link": full_link,
        "price": price,
        "currency": currency,
        "lang": lang,
        "gift_title": gift_title,
        "slug": slug,
    }


def parse_inline_query_text(query_text: str) -> Optional[dict]:
    """
    Parses inline query string:
    <link/slug> <price> [STARS|GRAM] [ru|en|cn|ar]
    Examples:
      t.me/nft/SpicedWine-32395 2000 STARS ru
      SpicedWine-32395 500 en
      https://t.me/nft/PlushPepe-1 1500 GRAM
    """
    text = query_text.strip()
    if not text:
        return None

    # Allow leading man, good, fg or /buy if someone types it in inline mode
    if text.lower().startswith("man "):
        text = text[4:].strip()
    elif text.lower().startswith("/man "):
        text = text[5:].strip()
    elif text.lower().startswith("good "):
        text = text[5:].strip()
    elif text.lower().startswith("/good "):
        text = text[6:].strip()
    elif text.lower().startswith("fg "):
        text = text[3:].strip()
    elif text.lower().startswith("/fg "):
        text = text[4:].strip()
    elif text.startswith("/buy "):
        text = text[5:].strip()

    tokens = text.split()
    if len(tokens) < 2:
        return None

    link = tokens[0]
    price = tokens[1]

    clean_price = price.replace(",", "").replace(".", "").replace("k", "000").replace("K", "000")
    if not clean_price.isdigit():
        return None

    currency = "STARS"
    lang = "ru"

    remaining = [t.lower() for t in tokens[2:]]
    for token in remaining:
        if token in ["stars", "star", "звезды", "звёзд", "звезд"]:
            currency = "STARS"
        elif token in ["gram", "grams", "ton", "тон", "грам"]:
            currency = "GRAM"
        elif token in ["ru", "rus", "рус"]:
            lang = "ru"
        elif token in ["en", "eng", "англ"]:
            lang = "en"
        elif token in ["ch", "cn", "zh", "кит", "китай"]:
            lang = "ch"
        elif token in ["ar", "ara", "араб", "арабский"]:
            lang = "ar"

    gift_title, full_link, slug = parse_gift_info(link)

    return {
        "link": full_link,
        "price": price,
        "currency": currency,
        "lang": lang,
        "gift_title": gift_title,
        "slug": slug,
    }
