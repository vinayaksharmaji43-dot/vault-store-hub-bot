"""Entrypoint for VAULT STORE – Official Hub Telegram Bot."""

import asyncio
import contextlib
import logging
import os
import sys
import traceback
from typing import Any, Dict

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.fsm.storage.base import BaseStorage
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import BotCommand, ErrorEvent
from aiogram.webhook.aiohttp_server import SimpleRequestHandler, setup_application
from aiohttp import web

from config import get_settings
from database import Database, Repository, SupabaseFSMStorage
from handlers import register_all_routers
from middlewares import AuthMiddleware, ThrottleMiddleware
from services import (
    AdminService,
    AnnouncementService,
    IssueCategoryService,
    ProjectService,
    SettingsService,
    StatsService,
    SupportService,
    UserService,
)
from utils.logging_setup import setup_logging

logger = logging.getLogger(__name__)


async def scheduled_announcement_loop(
    bot: Bot,
    announcement_service: AnnouncementService,
    owner_id: int,
    interval_seconds: int,
) -> None:
    """Periodically check and broadcast due scheduled announcements."""
    while True:
        try:
            sent_count = await announcement_service.process_due_scheduled(bot, owner_id)
            if sent_count:
                logger.info("Processed %d scheduled announcement(s).", sent_count)
        except asyncio.CancelledError:
            break
        except Exception as exc:
            logger.exception("Scheduled announcement loop error: %s", exc)
        await asyncio.sleep(interval_seconds)


async def set_bot_commands(bot: Bot) -> None:
    """Register public slash commands."""
    await bot.set_my_commands(
        [
            BotCommand(command="start", description="Open VAULT STORE Main Menu"),
            BotCommand(command="help", description="Show help & how to use the bot"),
            BotCommand(command="cancel", description="Cancel current action"),
        ]
    )


def build_dispatcher(
    repo: Repository,
    owner_id: int,
    forum_group_id: int,
    rate_limit_messages: int,
    rate_limit_window: int,
    fsm_storage: BaseStorage | None = None,
) -> tuple[Dispatcher, Dict[str, Any]]:
    """Wire services, middlewares, and routers into an aiogram Dispatcher."""
    admin_service = AdminService(repo, owner_id)
    project_service = ProjectService(repo, admin_service)
    issue_category_service = IssueCategoryService(repo, admin_service)
    support_service = SupportService(repo, admin_service, forum_group_id)
    announcement_service = AnnouncementService(repo, admin_service)
    user_service = UserService(repo, admin_service, owner_id)
    stats_service = StatsService(repo, admin_service)
    settings_service = SettingsService(repo, admin_service)

    dp = Dispatcher(storage=fsm_storage or MemoryStorage())

    services_ctx: Dict[str, Any] = {
        "repo": repo,
        "admin_service": admin_service,
        "project_service": project_service,
        "issue_category_service": issue_category_service,
        "support_service": support_service,
        "announcement_service": announcement_service,
        "user_service": user_service,
        "stats_service": stats_service,
        "settings_service": settings_service,
    }
    for key, val in services_ctx.items():
        dp[key] = val

    auth_mw = AuthMiddleware(repo, admin_service, owner_id)
    throttle_mw = ThrottleMiddleware(
        max_messages=rate_limit_messages,
        window_seconds=rate_limit_window,
    )
    dp.message.middleware(auth_mw)
    dp.callback_query.middleware(auth_mw)
    dp.message.middleware(throttle_mw)
    dp.callback_query.middleware(throttle_mw)

    register_all_routers(dp)

    @dp.error()
    async def global_error_handler(event: ErrorEvent) -> bool:
        logger.exception("Unhandled error while processing update: %s", event.exception)
        return True

    return dp, services_ctx


async def main() -> None:
    settings = get_settings()
    setup_logging(settings.log_level)

    db = Database(settings.database_url)
    await db.connect()
    assert db.pool is not None
    repo = Repository(db.pool)
    fsm_storage = SupabaseFSMStorage(db.pool)

    dp, services_ctx = build_dispatcher(
        repo=repo,
        owner_id=settings.owner_id,
        forum_group_id=settings.support_forum_group_id,
        rate_limit_messages=settings.rate_limit_messages,
        rate_limit_window=settings.rate_limit_window_seconds,
        fsm_storage=fsm_storage,
    )

    admin_service: AdminService = services_ctx["admin_service"]
    announcement_service: AnnouncementService = services_ctx["announcement_service"]
    await admin_service.bootstrap_owner()

    bot = Bot(
        token=settings.bot_token,
        default=DefaultBotProperties(parse_mode=ParseMode.HTML),
    )
    await set_bot_commands(bot)

    scheduler_task = asyncio.create_task(
        scheduled_announcement_loop(
            bot=bot,
            announcement_service=announcement_service,
            owner_id=settings.owner_id,
            interval_seconds=settings.announcement_check_interval_seconds,
        )
    )

    try:
        if settings.use_webhook:
            if not settings.webhook_base_url:
                raise ValueError("WEBHOOK_BASE_URL must be set when USE_WEBHOOK=true")
            webhook_url = settings.webhook_base_url.rstrip("/") + settings.webhook_path
            await bot.set_webhook(
                url=webhook_url,
                secret_token=settings.webhook_secret or None,
                drop_pending_updates=False,
            )

            app = web.Application()

            async def health(_request: web.Request) -> web.Response:
                ok = await db.healthcheck()
                return web.json_response(
                    {"status": "ok" if ok else "degraded"},
                    status=200 if ok else 503,
                )

            app.router.add_get("/health", health)
            SimpleRequestHandler(
                dispatcher=dp,
                bot=bot,
                secret_token=settings.webhook_secret or None,
            ).register(app, path=settings.webhook_path)
            setup_application(app, dp, bot=bot)

            runner = web.AppRunner(app)
            await runner.setup()
            site = web.TCPSite(runner, host="0.0.0.0", port=settings.port)
            await site.start()
            logger.info("Webhook server running on port %d -> %s", settings.port, webhook_url)
            await asyncio.Event().wait()
        else:
            health_runner = None
            if os.environ.get("PORT"):
                health_app = web.Application()

                async def health_poll(_request: web.Request) -> web.Response:
                    ok = await db.healthcheck()
                    return web.json_response(
                        {"status": "ok" if ok else "degraded", "mode": "polling"},
                        status=200 if ok else 503,
                    )

                health_app.router.add_get("/", health_poll)
                health_app.router.add_get("/health", health_poll)
                health_runner = web.AppRunner(health_app)
                await health_runner.setup()
                site = web.TCPSite(health_runner, host="0.0.0.0", port=settings.port)
                await site.start()
                logger.info("Health server listening on port %d (polling mode)", settings.port)

            await bot.delete_webhook(drop_pending_updates=False)
            logger.info("Starting VAULT STORE – Official Hub Bot in polling mode...")
            try:
                await dp.start_polling(bot, allowed_updates=dp.resolve_used_update_types())
            finally:
                if health_runner is not None:
                    await health_runner.cleanup()
    finally:
        scheduler_task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await scheduler_task
        await bot.session.close()
        await db.close()
        logger.info("VAULT STORE – Official Hub Bot stopped cleanly.")


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except (KeyboardInterrupt, SystemExit):
        pass
    except Exception:
        traceback.print_exc(file=sys.stderr)
        sys.stderr.flush()
        sys.stdout.flush()
        sys.exit(1)
