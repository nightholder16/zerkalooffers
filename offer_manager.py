import asyncio
import logging
from dataclasses import dataclass
from typing import Optional, Dict, Tuple

from aiogram import Bot, Dispatcher
from aiogram.enums import ParseMode
from aiogram.client.default import DefaultBotProperties

from database import (
    get_all_active_bot_users,
    get_expired_active_bots,
    update_user_bot,
    set_bot_active,
    get_user,
    is_subscription_active,
)
from offer_bot import get_offer_router, set_main_bot

logger = logging.getLogger("OfferBotManager")


@dataclass
class RunningBot:
    user_id: int
    bot: Bot
    dp: Dispatcher
    task: asyncio.Task
    username: str


class OfferBotManager:
    def __init__(self):
        self._main_bot: Optional[Bot] = None
        self._running_bots: Dict[int, RunningBot] = {}
        self._bg_sub_task: Optional[asyncio.Task] = None

    def init_manager(self, main_bot: Bot):
        self._main_bot = main_bot
        set_main_bot(main_bot)

    def is_bot_running(self, user_id: int) -> bool:
        rb = self._running_bots.get(user_id)
        return rb is not None and not rb.task.done()

    def get_bot_username(self, user_id: int) -> Optional[str]:
        rb = self._running_bots.get(user_id)
        if rb:
            return rb.username
        return None

    async def _run_bot_polling(self, user_id: int, bot: Bot, dp: Dispatcher):
        try:
            logger.info(f"Started polling for user {user_id} bot @{(await bot.get_me()).username}")
            await dp.start_polling(bot, handle_signals=False)
        except asyncio.CancelledError:
            logger.info(f"Polling cancelled for user {user_id} bot")
        except Exception as e:
            logger.error(f"Error in bot polling loop for user {user_id}: {e}")
        finally:
            try:
                await bot.session.close()
            except Exception:
                pass
            if user_id in self._running_bots:
                del self._running_bots[user_id]

    async def start_user_bot(
        self, user_id: int, token: str
    ) -> Tuple[bool, str, Optional[str]]:
        """
        Validates token, saves it to DB, and starts the polling task.
        Returns: (success, message_or_error, username)
        """
        clean_token = token.strip()

        # 1. Check if user subscription is active
        if not await is_subscription_active(user_id):
            return False, "Для запуска бота требуется активная подписка.", None

        # 2. Validate token
        test_bot = Bot(token=clean_token)
        try:
            me = await test_bot.get_me()
            bot_username = me.username or f"id{me.id}"
            bot_id = me.id
            full_name = me.full_name
        except Exception as e:
            await test_bot.session.close()
            return False, f"Не удалось подключиться к Telegram: {e}", None
        finally:
            await test_bot.session.close()

        # 3. Stop running instance if any
        await self.stop_user_bot(user_id, mark_inactive=False)

        # 4. Save to DB
        await update_user_bot(
            user_id=user_id,
            bot_token=clean_token,
            bot_username=bot_username,
            bot_id=bot_id,
        )

        # 5. Launch new bot instance
        bot = Bot(
            token=clean_token,
            default=DefaultBotProperties(parse_mode=ParseMode.HTML),
        )
        dp = Dispatcher()
        dp.include_router(get_offer_router())

        task = asyncio.create_task(self._run_bot_polling(user_id, bot, dp))
        self._running_bots[user_id] = RunningBot(
            user_id=user_id,
            bot=bot,
            dp=dp,
            task=task,
            username=bot_username,
        )

        logger.info(f"User {user_id} started bot @{bot_username}")
        return True, f"@{bot_username} ({full_name})", bot_username

    async def stop_user_bot(self, user_id: int, mark_inactive: bool = True) -> bool:
        rb = self._running_bots.get(user_id)
        if rb:
            if not rb.task.done():
                rb.task.cancel()
                try:
                    await rb.task
                except asyncio.CancelledError:
                    pass
            try:
                await rb.bot.session.close()
            except Exception:
                pass
            self._running_bots.pop(user_id, None)

        if mark_inactive:
            await set_bot_active(user_id, False)

        logger.info(f"Stopped bot for user {user_id}")
        return True

    async def start_all_active_bots(self):
        """
        Called on application startup. Spawns bots for all users
        who have an active subscription and configured bot token.
        """
        users = await get_all_active_bot_users()
        logger.info(f"Found {len(users)} active bots to launch.")
        for u in users:
            uid = u["user_id"]
            token = u.get("bot_token")
            if token:
                try:
                    success, msg, uname = await self.start_user_bot(uid, token)
                    if not success:
                        logger.warning(f"Could not auto-start bot for user {uid}: {msg}")
                except Exception as e:
                    logger.error(f"Error auto-starting bot for user {uid}: {e}")

    async def _subscription_checker_loop(self):
        """
        Background loop running periodically to stop bots
        whose subscription has expired.
        """
        while True:
            try:
                await asyncio.sleep(60)
                expired_users = await get_expired_active_bots()
                for u in expired_users:
                    uid = u["user_id"]
                    if self.is_bot_running(uid):
                        logger.info(f"Subscription expired for user {uid}, stopping bot...")
                        await self.stop_user_bot(uid, mark_inactive=True)
                        if self._main_bot:
                            try:
                                await self._main_bot.send_message(
                                    chat_id=uid,
                                    text=(
                                        "<b>Срок вашей подписки истек</b>\n\n"
                                        "Ваш оффер-бот временно приостановлен.\n"
                                        "Чтобы возобновить работу бота, продлите подписку в меню «Подписка»."
                                    ),
                                    parse_mode=ParseMode.HTML,
                                )
                            except Exception as notify_err:
                                logger.debug(f"Could not notify expired user {uid}: {notify_err}")
            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.error(f"Error in subscription checker loop: {e}")

    def start_background_tasks(self):
        if not self._bg_sub_task or self._bg_sub_task.done():
            self._bg_sub_task = asyncio.create_task(self._subscription_checker_loop())

    async def shutdown(self):
        if self._bg_sub_task and not self._bg_sub_task.done():
            self._bg_sub_task.cancel()
        for uid in list(self._running_bots.keys()):
            await self.stop_user_bot(uid, mark_inactive=False)


# Global singleton instance
bot_manager = OfferBotManager()
