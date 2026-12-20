"""Admin panel routers."""

from aiogram import Router

from handlers.admin import (
    admins,
    announcements,
    issue_categories,
    panel,
    projects,
    settings,
    stats_logs,
    users,
)

admin_router = Router(name="admin")
admin_router.include_router(panel.router)
admin_router.include_router(projects.router)
admin_router.include_router(issue_categories.router)
admin_router.include_router(admins.router)
admin_router.include_router(announcements.router)
admin_router.include_router(users.router)
admin_router.include_router(stats_logs.router)
admin_router.include_router(settings.router)

__all__ = ["admin_router"]
