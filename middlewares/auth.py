"""Server-side user registration, block enforcement, and admin RBAC resolution."""

import logging
from typing import Any, Awaitable, Callable, Dict, Optional

from aiogram import BaseMiddleware
from aiogram.types import CallbackQuery, Message, TelegramObject, User

from database.repositories import Repository
from services.admin_service import AdminService

logger = logging.getLogger(__name__)


class AuthMiddleware(BaseMiddleware):
    """Upserts users, enforces block status, and resolves server-side admin permissions."""

    def __init__(self, repo: Repository, admin_service: AdminService, owner_id: int) -> None:
        self.repo = repo
        self.admin_service = admin_service
        self.owner_id = owner_id

    async def __call__(
        self,
        handler: Callable[[TelegramObject, Dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: Dict[str, Any],
    ) -> Any:
        tg_user: Optional[User] = data.get("event_from_user")
        if tg_user is None or tg_user.is_bot:
            return await handler(event, data)

        db_user = await self.repo.upsert_user(
            user_id=tg_user.id,
            username=tg_user.username,
            first_name=tg_user.first_name or "User",
            last_name=tg_user.last_name,
            language_code=tg_user.language_code,
        )

        is_owner = tg_user.id == self.owner_id
        admin_record = await self.admin_service.get_admin_with_permissions(tg_user.id)

        data["db_user"] = db_user
        data["is_owner"] = is_owner
        data["admin_record"] = admin_record
        data["is_admin"] = bool(is_owner or admin_record is not None)

        # Enforce user block in private chats (never block Owner or active Admins)
        if db_user.get("is_blocked") and not is_owner and admin_record is None:
            is_private = (
                isinstance(event, Message) and event.chat.type == "private"
            ) or (
                isinstance(event, CallbackQuery)
                and event.message is not None
                and event.message.chat.type == "private"
            )
            if is_private:
                reason = db_user.get("block_reason") or "Policy violation"
                notice = (
                    "🚫 <b>Access Restricted</b>\n\n"
                    f"Your account is currently blocked from using this bot.\n"
                    f"<b>Reason:</b> {reason}"
                )
                if isinstance(event, CallbackQuery):
                    await event.answer("Your account is blocked.", show_alert=True)
                elif isinstance(event, Message):
                    await event.answer(notice, parse_mode="HTML")
                return None

        return await handler(event, data)
