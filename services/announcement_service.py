"""Announcement management, scheduling, and broadcasting service."""

import asyncio
from datetime import datetime
import logging
from typing import Any, Dict, List, Optional, Tuple

from aiogram import Bot
from aiogram.exceptions import TelegramBadRequest, TelegramForbiddenError, TelegramRetryAfter

from database.repositories import Repository
from services.admin_service import AdminService
from utils.formatting import esc

logger = logging.getLogger(__name__)


class AnnouncementService:
    """Manages announcements, pinning, scheduling, and rate-safe broadcasting."""

    def __init__(self, repo: Repository, admin_service: AdminService) -> None:
        self.repo = repo
        self.admin_service = admin_service

    async def list_for_users(
        self, page: int = 0, per_page: int = 6
    ) -> Tuple[List[Dict[str, Any]], int]:
        total = await self.repo.count_announcements(published_only=True)
        items = await self.repo.list_announcements(
            published_only=True, offset=page * per_page, limit=per_page
        )
        return items, total

    async def list_for_admin(
        self, actor_id: int, page: int = 0, per_page: int = 6
    ) -> Tuple[List[Dict[str, Any]], int]:
        await self.admin_service.require_permission(actor_id, "manage_announcements")
        total = await self.repo.count_announcements(published_only=False)
        items = await self.repo.list_announcements(
            published_only=False, offset=page * per_page, limit=per_page
        )
        return items, total

    async def get_announcement(self, announcement_id: int) -> Optional[Dict[str, Any]]:
        return await self.repo.get_announcement(announcement_id)

    async def create_announcement(
        self,
        actor_id: int,
        title: str,
        body: str,
        media_type: Optional[str] = None,
        media_file_id: Optional[str] = None,
        media_url: Optional[str] = None,
        is_pinned: bool = False,
    ) -> Dict[str, Any]:
        await self.admin_service.require_permission(actor_id, "manage_announcements")
        ann = await self.repo.create_announcement(
            title=title,
            body=body,
            media_type=media_type,
            media_file_id=media_file_id,
            media_url=media_url,
            is_pinned=is_pinned,
            status="draft",
            created_by=actor_id,
        )
        await self.repo.log_activity(
            admin_id=actor_id,
            action="announcement_created",
            target_type="announcement",
            target_id=str(ann["id"]),
            details={"title": title},
        )
        return ann

    async def update_field(
        self, actor_id: int, announcement_id: int, field: str, value: Any
    ) -> Optional[Dict[str, Any]]:
        await self.admin_service.require_permission(actor_id, "manage_announcements")
        ann = await self.repo.update_announcement_field(announcement_id, field, value)
        if ann:
            await self.repo.log_activity(
                admin_id=actor_id,
                action="announcement_updated",
                target_type="announcement",
                target_id=str(announcement_id),
                details={"field": field},
            )
        return ann

    async def toggle_pin(self, actor_id: int, announcement_id: int) -> Optional[Dict[str, Any]]:
        await self.admin_service.require_permission(actor_id, "manage_announcements")
        ann = await self.repo.get_announcement(announcement_id)
        if not ann:
            return None
        new_pin = not bool(ann["is_pinned"])
        return await self.update_field(actor_id, announcement_id, "is_pinned", new_pin)

    async def schedule_announcement(
        self, actor_id: int, announcement_id: int, scheduled_at: datetime
    ) -> Optional[Dict[str, Any]]:
        await self.admin_service.require_permission(actor_id, "manage_announcements")
        await self.repo.update_announcement_field(announcement_id, "scheduled_at", scheduled_at)
        ann = await self.repo.update_announcement_field(announcement_id, "status", "scheduled")
        if ann:
            await self.repo.log_activity(
                admin_id=actor_id,
                action="announcement_scheduled",
                target_type="announcement",
                target_id=str(announcement_id),
                details={"scheduled_at": scheduled_at.isoformat()},
            )
        return ann

    async def delete_announcement(self, actor_id: int, announcement_id: int) -> bool:
        await self.admin_service.require_permission(actor_id, "manage_announcements")
        deleted = await self.repo.delete_announcement(announcement_id)
        if deleted:
            await self.repo.log_activity(
                admin_id=actor_id,
                action="announcement_deleted",
                target_type="announcement",
                target_id=str(announcement_id),
            )
        return deleted

    @staticmethod
    def format_announcement_text(ann: Dict[str, Any]) -> str:
        pin = "📌 <b>PINNED ANNOUNCEMENT</b>\n" if ann.get("is_pinned") else "📢 <b>ANNOUNCEMENT</b>\n"
        return f"{pin}\n<b>{esc(ann['title'])}</b>\n\n{esc(ann['body'])}"

    async def _send_to_user(self, bot: Bot, user_id: int, ann: Dict[str, Any]) -> str:
        """Send announcement to one user. Returns 'sent', 'blocked', or 'failed'."""
        text = self.format_announcement_text(ann)
        media_type = ann.get("media_type")
        media_ref = ann.get("media_file_id") or ann.get("media_url")

        try:
            if media_type == "photo" and media_ref:
                await bot.send_photo(user_id, photo=media_ref, caption=text, parse_mode="HTML")
            elif media_type == "video" and media_ref:
                await bot.send_video(user_id, video=media_ref, caption=text, parse_mode="HTML")
            elif media_type == "document" and media_ref:
                await bot.send_document(user_id, document=media_ref, caption=text, parse_mode="HTML")
            else:
                await bot.send_message(
                    user_id, text=text, parse_mode="HTML", disable_web_page_preview=True
                )
            return "sent"
        except TelegramRetryAfter as exc:
            await asyncio.sleep(exc.retry_after + 0.5)
            return await self._send_to_user(bot, user_id, ann)
        except TelegramForbiddenError:
            return "blocked"
        except TelegramBadRequest as exc:
            logger.warning("Broadcast failed for user %s: %s", user_id, exc)
            return "failed"
        except Exception as exc:
            logger.warning("Unexpected broadcast error for user %s: %s", user_id, exc)
            return "failed"

    async def broadcast_announcement(
        self, bot: Bot, actor_id: int, announcement_id: int, skip_auth: bool = False
    ) -> Dict[str, int]:
        if not skip_auth:
            await self.admin_service.require_permission(actor_id, "manage_announcements")
        ann = await self.repo.get_announcement(announcement_id)
        if not ann:
            raise ValueError(f"Announcement {announcement_id} not found")

        user_ids = await self.repo.list_active_user_ids()
        sent = 0
        failed = 0
        blocked = 0

        for uid in user_ids:
            res = await self._send_to_user(bot, uid, ann)
            if res == "sent":
                sent += 1
            elif res == "blocked":
                blocked += 1
            else:
                failed += 1
            await asyncio.sleep(0.05)  # ~20 msgs/sec safe Telegram broadcast pace

        await self.repo.mark_announcement_published(
            announcement_id=announcement_id,
            total_targets=len(user_ids),
            sent_count=sent,
            failed_count=failed,
            blocked_count=blocked,
        )
        await self.repo.log_activity(
            admin_id=actor_id,
            action="announcement_published",
            target_type="announcement",
            target_id=str(announcement_id),
            details={
                "title": ann["title"],
                "total_targets": len(user_ids),
                "sent": sent,
                "blocked": blocked,
                "failed": failed,
            },
        )
        return {
            "total_targets": len(user_ids),
            "sent_count": sent,
            "blocked_count": blocked,
            "failed_count": failed,
        }

    async def process_due_scheduled(self, bot: Bot, owner_id: int) -> int:
        """Broadcast any scheduled announcements whose scheduled_at <= NOW()."""
        due = await self.repo.list_due_scheduled_announcements()
        count = 0
        for ann in due:
            actor = ann.get("created_by") or owner_id
            try:
                await self.broadcast_announcement(bot, actor, ann["id"], skip_auth=True)
                count += 1
            except Exception as exc:
                logger.exception("Failed scheduled announcement %s: %s", ann["id"], exc)
        return count
