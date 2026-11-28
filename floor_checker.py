import aiohttp
import asyncio
import logging
import re
import urllib.parse
from typing import Optional

logger = logging.getLogger("FloorChecker")

_FLOOR_CACHE: dict[str, float] = {}
_COLLECTION_IDS: dict[str, str] = {}
_ATTR_FLOOR_CACHE: dict[str, float] = {}


def _normalize_name(name: str) -> str:
    return re.sub(r"[^a-zA-Z0-9]", "", str(name)).lower()


async def get_all_collection_floors() -> dict[str, float]:
    """
    Fetches base collection floor prices and collection IDs from portal-market with retries.
    """
    global _FLOOR_CACHE, _COLLECTION_IDS
    floors: dict[str, float] = {}
    col_ids: dict[str, str] = {}

    for attempt in range(1, 4):
        try:
            timeout = aiohttp.ClientTimeout(total=10, connect=5, sock_read=8)
            headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"}
            async with aiohttp.ClientSession(headers=headers, timeout=timeout) as session:
                async with session.get(
                    "https://portal-market.com/api/collections?limit=300"
                ) as response:
                    if response.status == 200:
                        data = await response.json()
                        for col in data.get("collections", []):
                            try:
                                floor = float(col.get("floor_price", 0))
                            except (TypeError, ValueError):
                                continue
                            name = col.get("name")
                            short_name = col.get("short_name")
                            col_id = col.get("id")

                            if name:
                                norm_name = _normalize_name(name)
                                floors[norm_name] = floor
                                if col_id:
                                    col_ids[norm_name] = col_id
                            if short_name:
                                norm_short = _normalize_name(short_name)
                                floors[norm_short] = floor
                                if col_id:
                                    col_ids[norm_short] = col_id

                        if floors:
                            _FLOOR_CACHE.update(floors)
                            _COLLECTION_IDS.update(col_ids)
                            return floors
        except Exception as e:
            logger.warning(f"Attempt {attempt}/3 fetching collection floors failed: {e}")
            if attempt < 3:
                await asyncio.sleep(1)

    if _FLOOR_CACHE:
        return dict(_FLOOR_CACHE)

    return floors


async def get_nft_attributes_from_telegram(slug: str) -> tuple[Optional[str], Optional[str]]:
    """
    Fetches model and backdrop names from Telegram NFT page (https://t.me/nft/{slug}).
    """
    for attempt in range(1, 3):
        try:
            timeout = aiohttp.ClientTimeout(total=10, connect=5, sock_read=8)
            headers = {
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
            }
            async with aiohttp.ClientSession(headers=headers, timeout=timeout) as session:
                async with session.get(f"https://t.me/nft/{slug}") as response:
                    if response.status == 200:
                        html = await response.text()
                        m_model = re.search(r"<th>Model</th>\s*<td>([^<]+)", html)
                        m_bg = re.search(r"<th>Backdrop</th>\s*<td>([^<]+)", html)
                        model = m_model.group(1).strip() if m_model else None
                        backdrop = m_bg.group(1).strip() if m_bg else None

                        if not model or not backdrop:
                            dm = re.search(r"Model:\s*([^\r\n<]+)", html)
                            db = re.search(r"Backdrop:\s*([^\r\n<]+)", html)
                            if not model and dm:
                                model = dm.group(1).strip()
                            if not backdrop and db:
                                backdrop = db.group(1).strip()

                        if model or backdrop:
                            return model, backdrop
        except Exception as e:
            logger.warning(f"Attempt {attempt}/2 Telegram fetch for '{slug}' failed: {e}")
            if attempt < 2:
                await asyncio.sleep(0.5)

    return None, None


async def get_nft_attributes_from_portal(slug: str, collection_id: Optional[str] = None) -> tuple[Optional[str], Optional[str]]:
    """
    Fallback method to fetch model and backdrop from Portal Market search.
    """
    m = re.search(r"[-_](\d+)$", slug)
    if not m:
        return None, None
    number = m.group(1)

    try:
        timeout = aiohttp.ClientTimeout(total=10, connect=5, sock_read=8)
        headers = {"User-Agent": "Mozilla/5.0"}
        
        query_params = f"search={number}"
        if collection_id:
            query_params += f"&collection_id={collection_id}"
        url = f"https://portal-market.com/api/nfts/search?{query_params}"

        async with aiohttp.ClientSession(headers=headers, timeout=timeout) as session:
            async with session.get(url) as response:
                if response.status == 200:
                    data = await response.json()
                    for item in data.get("results", []):
                        tg_id = item.get("tg_id", "")
                        ext_num = item.get("external_collection_number")
                        item_col = item.get("collection_id")

                        is_match = False
                        if tg_id and tg_id.lower() == slug.lower():
                            is_match = True
                        elif collection_id and item_col == collection_id and ext_num == int(number):
                            is_match = True

                        if is_match:
                            model, backdrop = None, None
                            for attr in item.get("attributes", []):
                                if attr.get("type") == "model":
                                    model = attr.get("value")
                                elif attr.get("type") == "backdrop":
                                    backdrop = attr.get("value")
                            if model and backdrop:
                                return model, backdrop
    except Exception as e:
        logger.warning(f"Failed to fetch Portal NFT attributes for '{slug}': {e}")

    return None, None


async def get_model_backdrop_floor(model: str, backdrop: str) -> Optional[float]:
    global _ATTR_FLOOR_CACHE
    cache_key = f"{model}:{backdrop}".strip().lower()

    try:
        timeout = aiohttp.ClientTimeout(total=10, connect=5, sock_read=8)
        headers = {"User-Agent": "Mozilla/5.0"}
        encoded_model = urllib.parse.quote(model)
        url = f"https://portal-market.com/api/collections/models/backgrounds/floors?models={encoded_model}"

        async with aiohttp.ClientSession(headers=headers, timeout=timeout) as session:
            async with session.get(url) as response:
                if response.status == 200:
                    data = await response.json()
                    bgs = data.get("model_backgrounds", {}).get(model, {})

                    if backdrop in bgs:
                        try:
                            floor_val = float(bgs[backdrop])
                            _ATTR_FLOOR_CACHE[cache_key] = floor_val
                            return floor_val
                        except (TypeError, ValueError):
                            pass

                    for bg_name, bg_price in bgs.items():
                        if bg_name.strip().lower() == backdrop.strip().lower():
                            try:
                                floor_val = float(bg_price)
                                _ATTR_FLOOR_CACHE[cache_key] = floor_val
                                return floor_val
                            except (TypeError, ValueError):
                                pass
    except Exception as e:
        logger.warning(f"Failed to fetch model backdrop floor: {e}")

    return _ATTR_FLOOR_CACHE.get(cache_key)


async def get_gift_floor_ton(slug: str, gift_title: str) -> float:
    """
    Calculates the market floor price in TON for a gift without Telethon.
    """
    floors = await get_all_collection_floors()

    base_slug = re.sub(r"[-_]\d+$", "", slug)
    key_slug = _normalize_name(base_slug)

    base_title = re.sub(r"#\d+", "", gift_title).strip()
    key_title = _normalize_name(base_title)

    base_floor = 0.0
    matched_col_id: Optional[str] = None

    if key_slug in floors:
        base_floor = floors[key_slug]
        matched_col_id = _COLLECTION_IDS.get(key_slug)
    elif key_title in floors:
        base_floor = floors[key_title]
        matched_col_id = _COLLECTION_IDS.get(key_title)
    else:
        for k, v in floors.items():
            if k in key_slug or key_slug in k or k in key_title or key_title in k:
                base_floor = v
                matched_col_id = _COLLECTION_IDS.get(k)
                break

    model, backdrop = None, None
    if re.search(r"[-_]\d+$", slug):
        model, backdrop = await get_nft_attributes_from_telegram(slug)
        if not model or not backdrop:
            model, backdrop = await get_nft_attributes_from_portal(slug, collection_id=matched_col_id)

    is_rare_backdrop = False
    if backdrop:
        clean_bg = re.sub(r"[^a-z]", "", backdrop.lower())
        if clean_bg in ["black", "onyxblack"]:
            is_rare_backdrop = True

    attr_floor: Optional[float] = None
    if model and backdrop and is_rare_backdrop:
        attr_floor = await get_model_backdrop_floor(model, backdrop)

    if is_rare_backdrop and attr_floor is not None and attr_floor > 0:
        final_floor = max(base_floor, attr_floor)
    else:
        final_floor = base_floor

    return round(final_floor, 2) if final_floor > 0 else 0.0
