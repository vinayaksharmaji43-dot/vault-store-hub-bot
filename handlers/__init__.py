"""Router registration in priority order."""

from aiogram import Dispatcher

from handlers.admin import admin_router
from handlers.announcements import router as announcements_router
from handlers.explore import router as explore_router
from handlers.start import router as start_router
from handlers.support_forum import router as support_forum_router
from handlers.support_user import router as support_user_router


def register_all_routers(dp: Dispatcher) -> None:
    """Attach all routers to the Dispatcher in strict priority order."""
    dp.include_router(admin_router)
    dp.include_router(support_forum_router)
    dp.include_router(start_router)
    dp.include_router(explore_router)
    dp.include_router(announcements_router)
    dp.include_router(support_user_router)
