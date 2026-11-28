import aiohttp
import asyncio
import base64
import logging
import re
from typing import Tuple, Optional
from datetime import datetime, timezone

import config
from database import (
    record_payment,
    is_payment_processed,
    extend_subscription,
    get_setting,
)

logger = logging.getLogger("Payments")


def is_valid_ton_address(addr: str) -> bool:
    """
    Validates a TON address (both user-friendly base64/base64url format with CRC16,
    and raw hex format 0:... or -1:...).
    """
    if not addr or not isinstance(addr, str):
        return False
    addr = addr.strip()

    # Raw format: 0:hex64 or -1:hex64
    if re.match(r"^(-1|0):[0-9a-fA-F]{64}$", addr):
        return True

    # User-friendly format: 48 chars
    if len(addr) == 48:
        safe_addr = addr.replace("+", "-").replace("/", "_")
        try:
            raw = base64.urlsafe_b64decode(safe_addr + "==")
            if len(raw) != 36:
                return False
            data = raw[:34]
            target = int.from_bytes(raw[34:], "big")
            crc = 0
            for b in data:
                crc ^= (b << 8)
                for _ in range(8):
                    if crc & 0x8000:
                        crc = ((crc << 1) ^ 0x1021) & 0xFFFF
                    else:
                        crc = (crc << 1) & 0xFFFF
            return crc == target
        except Exception:
            return False

    return False


async def get_active_wallet() -> str:
    db_wallet = await get_setting("ton_wallet_address")
    return (db_wallet or config.TON_WALLET_ADDRESS).strip()


def _extract_tonapi_comment(in_msg: dict) -> str:
    # 1. decoded_body
    decoded = in_msg.get("decoded_body")
    if isinstance(decoded, dict):
        text = decoded.get("text")
        if text:
            return str(text).strip().lower()
    elif isinstance(decoded, str) and decoded.strip():
        return decoded.strip().lower()

    # 2. message field
    msg = in_msg.get("message")
    if isinstance(msg, str) and msg.strip():
        return msg.strip().lower()

    # 3. raw_body hex comment fallback (00000000 prefix)
    raw = in_msg.get("raw_body")
    if raw and isinstance(raw, str):
        try:
            raw_bytes = bytes.fromhex(raw)
            idx = raw_bytes.find(b"\x00\x00\x00\x00")
            if idx != -1:
                return raw_bytes[idx + 4 :].decode("utf-8", errors="ignore").strip().lower()
        except Exception:
            pass

    return ""


def _extract_toncenter_comment(in_msg: dict) -> str:
    # 1. message field
    msg = in_msg.get("message")
    if isinstance(msg, str) and msg.strip():
        try:
            b64_dec = base64.b64decode(msg).decode("utf-8", errors="ignore").strip().lower()
            if b64_dec and any(c.isalnum() for c in b64_dec):
                return b64_dec
        except Exception:
            pass
        return msg.strip().lower()

    # 2. msg_data
    msg_data = in_msg.get("msg_data")
    if isinstance(msg_data, dict):
        text = msg_data.get("text")
        if isinstance(text, str) and text.strip():
            try:
                b64_dec = base64.b64decode(text).decode("utf-8", errors="ignore").strip().lower()
                if b64_dec and any(c.isalnum() for c in b64_dec):
                    return b64_dec
            except Exception:
                pass
            return text.strip().lower()

    return ""


async def check_tonapi_transactions(
    wallet: str, user_id: int, expected_ton: float
) -> Tuple[bool, str]:
    """
    Queries TonAPI for transactions matching memo `sub_{user_id}` or `{user_id}`.
    """
    memo_expected = f"sub_{user_id}".lower()
    min_nanotons = int((expected_ton - 0.05) * 1e9)

    url = f"https://tonapi.io/v2/blockchain/accounts/{wallet}/transactions?limit=25"
    headers = {"User-Agent": "Mozilla/5.0"}
    if config.TONAPI_KEY:
        headers["Authorization"] = f"Bearer {config.TONAPI_KEY}"

    try:
        timeout = aiohttp.ClientTimeout(total=10)
        async with aiohttp.ClientSession(headers=headers, timeout=timeout) as session:
            async with session.get(url) as resp:
                if resp.status != 200:
                    logger.warning(f"TonAPI returned status {resp.status}")
                    return False, f"TonAPI HTTP {resp.status}"

                data = await resp.json()
                transactions = data.get("transactions", [])

                for tx in transactions:
                    in_msg = tx.get("in_msg", {})
                    if not in_msg:
                        continue

                    try:
                        value = int(in_msg.get("value", 0))
                    except (ValueError, TypeError):
                        value = 0

                    if value < min_nanotons:
                        continue

                    comment = _extract_tonapi_comment(in_msg)
                    if memo_expected in comment or str(user_id) in comment:
                        tx_hash = tx.get("hash", "")
                        if not tx_hash:
                            continue

                        if await is_payment_processed(tx_hash):
                            continue

                        actual_ton = round(value / 1e9, 2)
                        days = config.SUBSCRIPTION_DAYS
                        recorded = await record_payment(
                            user_id=user_id,
                            amount_ton=actual_ton,
                            days=days,
                            tx_hash=tx_hash,
                            memo=comment,
                        )

                        if recorded:
                            new_until = await extend_subscription(user_id, days)
                            try:
                                from notifications import notify_payment
                                await notify_payment(
                                    user_id=user_id,
                                    amount_ton=actual_ton,
                                    days=days,
                                    tx_hash=tx_hash,
                                )
                            except Exception as e:
                                logger.error(f"Error sending payment notification: {e}")

                            dt = datetime.fromisoformat(new_until.replace("Z", "+00:00"))
                            formatted_date = dt.strftime("%d.%m.%Y %H:%M UTC")
                            return (
                                True,
                                f"Сумма: <code>{actual_ton} TON</code>\n"
                                f"Начислено: <code>+{days} дней</code>\n"
                                f"Подписка активна до: <code>{formatted_date}</code>",
                            )
    except Exception as e:
        logger.error(f"Error querying TonAPI: {e}")
        return False, str(e)

    return False, "Транзакция пока не найдена в TonAPI."


async def check_toncenter_transactions(
    wallet: str, user_id: int, expected_ton: float
) -> Tuple[bool, str]:
    """
    Fallback to Toncenter public API.
    """
    memo_expected = f"sub_{user_id}".lower()
    min_nanotons = int((expected_ton - 0.05) * 1e9)

    url = f"https://toncenter.com/api/v2/getTransactions?address={wallet}&limit=25"
    headers = {"User-Agent": "Mozilla/5.0"}

    try:
        timeout = aiohttp.ClientTimeout(total=10)
        async with aiohttp.ClientSession(headers=headers, timeout=timeout) as session:
            async with session.get(url) as resp:
                if resp.status != 200:
                    return False, f"Toncenter HTTP {resp.status}"

                data = await resp.json()
                if not data.get("ok"):
                    return False, "Toncenter error response"

                transactions = data.get("result", [])
                for tx in transactions:
                    in_msg = tx.get("in_msg", {})
                    if not in_msg:
                        continue

                    try:
                        value = int(in_msg.get("value", 0))
                    except (ValueError, TypeError):
                        value = 0

                    if value < min_nanotons:
                        continue

                    comment = _extract_toncenter_comment(in_msg)
                    if memo_expected in comment or str(user_id) in comment:
                        tx_id_data = tx.get("transaction_id", {})
                        tx_hash = tx_id_data.get("hash", "")
                        if not tx_hash:
                            continue

                        if await is_payment_processed(tx_hash):
                            continue

                        actual_ton = round(value / 1e9, 2)
                        days = config.SUBSCRIPTION_DAYS
                        recorded = await record_payment(
                            user_id=user_id,
                            amount_ton=actual_ton,
                            days=days,
                            tx_hash=tx_hash,
                            memo=comment,
                        )

                        if recorded:
                            new_until = await extend_subscription(user_id, days)
                            try:
                                from notifications import notify_payment
                                await notify_payment(
                                    user_id=user_id,
                                    amount_ton=actual_ton,
                                    days=days,
                                    tx_hash=tx_hash,
                                )
                            except Exception as e:
                                logger.error(f"Error sending payment notification: {e}")

                            dt = datetime.fromisoformat(new_until.replace("Z", "+00:00"))
                            formatted_date = dt.strftime("%d.%m.%Y %H:%M UTC")
                            return (
                                True,
                                f"Сумма: <code>{actual_ton} TON</code>\n"
                                f"Начислено: <code>+{days} дней</code>\n"
                                f"Подписка активна до: <code>{formatted_date}</code>",
                            )
    except Exception as e:
        logger.error(f"Error querying Toncenter: {e}")
        return False, str(e)

    return False, "Транзакция пока не найдена в Toncenter."


async def verify_ton_payment(user_id: int) -> Tuple[bool, str]:
    wallet = await get_active_wallet()
    if not wallet or not is_valid_ton_address(wallet):
        return False, "Кошелек для приёма платежей не настроен или указан неверно."

    expected = config.SUBSCRIPTION_PRICE_TON

    # 1. Try TonAPI
    success, msg = await check_tonapi_transactions(wallet, user_id, expected)
    if success:
        return True, msg

    # 2. Try Toncenter as fallback
    success_tc, msg_tc = await check_toncenter_transactions(wallet, user_id, expected)
    if success_tc:
        return True, msg_tc

    return False, "Транзакция пока не найдена в сети TON."
