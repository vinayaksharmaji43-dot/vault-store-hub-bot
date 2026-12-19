"""Advanced Telegram Supergroup Forum-based Customer Support Service."""

import asyncio
import logging
from typing import Any, Dict, List, Optional, Tuple

from aiogram import Bot
from aiogram.exceptions import TelegramBadRequest, TelegramForbiddenError
from aiogram.types import Message

from database.repositories import Repository
from keyboards.admin_kb import ticket_topic_kb
from services.admin_service import AdminService
from utils.formatting import esc, fmt_dt, format_username, status_badge, truncate
from utils.media import detect_message_type, extract_preview_text, relay_media_group, relay_single_message

logger = logging.getLogger(__name__)


class SupportService:
    """Manages support tickets, Forum Topics, and 2-way message synchronization."""

    def __init__(
        self,
        repo: Repository,
        admin_service: AdminService,
        forum_group_id: int,
    ) -> None:
        self.repo = repo
        self.admin_service = admin_service
        self.forum_group_id = forum_group_id
        self._album_buffers: Dict[Tuple[str, int, str], List[Message]] = {}
        self._album_tasks: Dict[Tuple[str, int, str], asyncio.Task[None]] = {}

    @staticmethod
    def format_ticket_card(ticket: Dict[str, Any], user: Dict[str, Any]) -> str:
        return (
            f"🎫 <b>Support Ticket {esc(ticket['ticket_code'])}</b>\n"
            f"━━━━━━━━━━━━━━━━━━━━\n"
            f"<b>Status:</b> {status_badge(ticket['status'])}\n"
            f"<b>Ticket ID:</b> <code>{esc(ticket['ticket_code'])}</code> (#{ticket['id']})\n"
            f"<b>Created:</b> {fmt_dt(ticket.get('created_at'))}\n\n"
            f"<b>👤 Customer Information</b>\n"
            f"• <b>User ID:</b> <code>{user['user_id']}</code>\n"
            f"• <b>First Name:</b> {esc(user.get('first_name'))}\n"
            f"• <b>Username:</b> {format_username(user.get('username'))}\n"
            f"• <b>Registered:</b> {fmt_dt(user.get('registered_at'))}\n"
        )

    async def get_or_create_ticket(
        self, bot: Bot, user: Dict[str, Any]
    ) -> Tuple[Dict[str, Any], bool]:
        """Return existing active ticket or create a new Forum Topic + ticket."""
        existing = await self.repo.get_active_ticket_for_user(user["user_id"])
        if existing:
            return existing, False

        ticket_code = await self.repo.next_ticket_code()
        first_name = truncate(user.get("first_name") or "Customer", 32)
        topic_name = f"🎫 {ticket_code} | {first_name}"

        topic = await bot.create_forum_topic(
            chat_id=self.forum_group_id,
            name=topic_name,
        )
        ticket = await self.repo.create_ticket(
            ticket_code=ticket_code,
            user_id=user["user_id"],
            forum_chat_id=self.forum_group_id,
            forum_thread_id=topic.message_thread_id,
        )

        card_text = self.format_ticket_card(ticket, user)
        info_msg = await bot.send_message(
            chat_id=self.forum_group_id,
            message_thread_id=topic.message_thread_id,
            text=card_text,
            parse_mode="HTML",
            reply_markup=ticket_topic_kb(ticket["id"], ticket["status"]),
        )
        await self.repo.update_ticket_info_message(ticket["id"], info_msg.message_id)
        ticket["info_message_id"] = info_msg.message_id

        try:
            await bot.pin_chat_message(
                chat_id=self.forum_group_id,
                message_id=info_msg.message_id,
                disable_notification=True,
            )
        except TelegramBadRequest:
            pass

        return ticket, True

    async def _resolve_reply_to_forum(self, message: Message) -> Optional[int]:
        if not message.reply_to_message:
            return None
        mapping = await self.repo.get_mapping_by_user_msg(
            message.chat.id, message.reply_to_message.message_id
        )
        return int(mapping["forum_message_id"]) if mapping else None

    async def _resolve_reply_to_user(self, message: Message) -> Optional[int]:
        if not message.reply_to_message:
            return None
        mapping = await self.repo.get_mapping_by_forum_msg(
            message.chat.id, message.reply_to_message.message_id
        )
        return int(mapping["user_message_id"]) if mapping else None

    async def forward_user_message(
        self, bot: Bot, message: Message, user: Dict[str, Any]
    ) -> Optional[Dict[str, Any]]:
        """Forward a customer's private message (or album) into their support topic."""
        if message.from_user and message.from_user.is_bot:
            return None

        # Prevent duplicate forwarding
        already = await self.repo.get_mapping_by_user_msg(message.chat.id, message.message_id)
        if already:
            return None

        ticket, _ = await self.get_or_create_ticket(bot, user)

        if message.media_group_id:
            key = ("u2a", message.chat.id, message.media_group_id)
            self._album_buffers.setdefault(key, []).append(message)
            if key not in self._album_tasks:
                self._album_tasks[key] = asyncio.create_task(
                    self._flush_user_album(bot, key, ticket, user)
                )
            return ticket

        reply_to_forum = await self._resolve_reply_to_forum(message)
        sent = await relay_single_message(
            bot=bot,
            source=message,
            target_chat_id=ticket["forum_chat_id"],
            message_thread_id=ticket["forum_thread_id"],
            reply_to_message_id=reply_to_forum,
        )

        await self.repo.save_support_message(
            ticket_id=ticket["id"],
            direction="user_to_admin",
            sender_user_id=user["user_id"],
            user_chat_id=message.chat.id,
            user_message_id=message.message_id,
            forum_chat_id=ticket["forum_chat_id"],
            forum_thread_id=ticket["forum_thread_id"],
            forum_message_id=sent.message_id,
            media_group_id=None,
            message_type=detect_message_type(message),
            text_preview=extract_preview_text(message),
        )

        if ticket["status"] == "pending":
            await self.repo.update_ticket_status(ticket["id"], "open")
            await self._refresh_topic_card(bot, ticket["id"])

        return ticket

    async def _flush_user_album(
        self,
        bot: Bot,
        key: Tuple[str, int, str],
        ticket: Dict[str, Any],
        user: Dict[str, Any],
    ) -> None:
        try:
            await asyncio.sleep(0.8)
            messages = self._album_buffers.pop(key, [])
            if not messages:
                return
            messages.sort(key=lambda m: m.message_id)
            reply_to_forum = await self._resolve_reply_to_forum(messages[0])
            sent_list = await relay_media_group(
                bot=bot,
                messages=messages,
                target_chat_id=ticket["forum_chat_id"],
                message_thread_id=ticket["forum_thread_id"],
                reply_to_message_id=reply_to_forum,
            )
            for src, dst in zip(messages, sent_list):
                await self.repo.save_support_message(
                    ticket_id=ticket["id"],
                    direction="user_to_admin",
                    sender_user_id=user["user_id"],
                    user_chat_id=src.chat.id,
                    user_message_id=src.message_id,
                    forum_chat_id=ticket["forum_chat_id"],
                    forum_thread_id=ticket["forum_thread_id"],
                    forum_message_id=dst.message_id,
                    media_group_id=src.media_group_id,
                    message_type=detect_message_type(src),
                    text_preview=extract_preview_text(src),
                )
        except Exception as exc:
            logger.exception("Failed to flush user album: %s", exc)
        finally:
            self._album_tasks.pop(key, None)

    async def forward_admin_reply(
        self, bot: Bot, message: Message, actor_id: int
    ) -> bool:
        """Forward an authorized admin's reply from a support Forum Topic to the customer."""
        if message.from_user and message.from_user.is_bot:
            return False
        if message.chat.id != self.forum_group_id or not message.message_thread_id:
            return False

        # Only valid support ticket topics are forwarded
        ticket = await self.repo.get_ticket_by_thread(
            message.chat.id, message.message_thread_id
        )
        if not ticket:
            return False

        # Server-side authorization check
        if not await self.admin_service.has_permission(actor_id, "manage_tickets"):
            return False

        # Prevent duplicate delivery
        already = await self.repo.get_mapping_by_forum_msg(message.chat.id, message.message_id)
        if already:
            return False

        # Closed ticket guard
        if ticket["status"] == "closed":
            await message.reply(
                f"🔒 <b>Ticket {esc(ticket['ticket_code'])} is Closed</b>\n"
                "Replies are not delivered to the customer while the ticket is closed. "
                "Please reopen the ticket first.",
                parse_mode="HTML",
            )
            return False

        if message.media_group_id:
            key = ("a2u", message.chat.id, message.media_group_id)
            self._album_buffers.setdefault(key, []).append(message)
            if key not in self._album_tasks:
                self._album_tasks[key] = asyncio.create_task(
                    self._flush_admin_album(bot, key, ticket, actor_id)
                )
            return True

        reply_to_user = await self._resolve_reply_to_user(message)
        try:
            sent = await relay_single_message(
                bot=bot,
                source=message,
                target_chat_id=ticket["user_id"],
                reply_to_message_id=reply_to_user,
            )
        except TelegramForbiddenError:
            await message.reply(
                "⚠️ <b>Delivery Failed:</b> The customer has blocked the bot.",
                parse_mode="HTML",
            )
            return False
        except TelegramBadRequest as exc:
            logger.warning("Failed to deliver admin reply to user %s: %s", ticket["user_id"], exc)
            await message.reply(
                f"⚠️ <b>Delivery Failed:</b> {esc(str(exc))}",
                parse_mode="HTML",
            )
            return False

        await self.repo.save_support_message(
            ticket_id=ticket["id"],
            direction="admin_to_user",
            sender_user_id=actor_id,
            user_chat_id=ticket["user_id"],
            user_message_id=sent.message_id,
            forum_chat_id=message.chat.id,
            forum_thread_id=message.message_thread_id,
            forum_message_id=message.message_id,
            media_group_id=None,
            message_type=detect_message_type(message),
            text_preview=extract_preview_text(message),
        )
        return True

    async def _flush_admin_album(
        self,
        bot: Bot,
        key: Tuple[str, int, str],
        ticket: Dict[str, Any],
        actor_id: int,
    ) -> None:
        try:
            await asyncio.sleep(0.8)
            messages = self._album_buffers.pop(key, [])
            if not messages:
                return
            messages.sort(key=lambda m: m.message_id)
            reply_to_user = await self._resolve_reply_to_user(messages[0])
            sent_list = await relay_media_group(
                bot=bot,
                messages=messages,
                target_chat_id=ticket["user_id"],
                reply_to_message_id=reply_to_user,
            )
            for src, dst in zip(messages, sent_list):
                await self.repo.save_support_message(
                    ticket_id=ticket["id"],
                    direction="admin_to_user",
                    sender_user_id=actor_id,
                    user_chat_id=ticket["user_id"],
                    user_message_id=dst.message_id,
                    forum_chat_id=src.chat.id,
                    forum_thread_id=src.message_thread_id or ticket["forum_thread_id"],
                    forum_message_id=src.message_id,
                    media_group_id=src.media_group_id,
                    message_type=detect_message_type(src),
                    text_preview=extract_preview_text(src),
                )
        except TelegramForbiddenError:
            await bot.send_message(
                chat_id=ticket["forum_chat_id"],
                message_thread_id=ticket["forum_thread_id"],
                text="⚠️ <b>Delivery Failed:</b> The customer has blocked the bot.",
                parse_mode="HTML",
            )
        except Exception as exc:
            logger.exception("Failed to flush admin album: %s", exc)
        finally:
            self._album_tasks.pop(key, None)

    async def _refresh_topic_card(self, bot: Bot, ticket_id: int) -> None:
        ticket = await self.repo.get_ticket_by_id(ticket_id)
        if not ticket or not ticket.get("info_message_id"):
            return
        user = await self.repo.get_user(ticket["user_id"])
        if not user:
            return
        try:
            await bot.edit_message_text(
                chat_id=ticket["forum_chat_id"],
                message_id=ticket["info_message_id"],
                text=self.format_ticket_card(ticket, user),
                parse_mode="HTML",
                reply_markup=ticket_topic_kb(ticket["id"], ticket["status"]),
            )
        except TelegramBadRequest:
            pass

    async def change_ticket_status(
        self,
        bot: Bot,
        ticket_id: int,
        new_status: str,
        actor_id: int,
        by_customer: bool = False,
    ) -> Optional[Dict[str, Any]]:
        """Update ticket status (open, pending, closed), sync topic state, and notify."""
        ticket = await self.repo.get_ticket_by_id(ticket_id)
        if not ticket:
            return None

        if not by_customer:
            await self.admin_service.require_permission(actor_id, "manage_tickets")
        elif ticket["user_id"] != actor_id:
            raise PermissionError("Customer cannot modify another user's ticket.")

        updated = await self.repo.update_ticket_status(ticket_id, new_status, actor_id=actor_id)
        if not updated:
            return None

        await self._refresh_topic_card(bot, ticket_id)

        if new_status == "closed":
            try:
                await bot.close_forum_topic(
                    chat_id=ticket["forum_chat_id"],
                    message_thread_id=ticket["forum_thread_id"],
                )
            except TelegramBadRequest:
                pass
            if not by_customer:
                try:
                    await bot.send_message(
                        chat_id=ticket["user_id"],
                        text=(
                            f"🔒 Your support ticket <code>{esc(ticket['ticket_code'])}</code> "
                            "has been marked as <b>Closed</b>.\n\n"
                            "If you need further assistance, tap <b>Talk to Admin</b> from /start."
                        ),
                        parse_mode="HTML",
                    )
                except (TelegramForbiddenError, TelegramBadRequest):
                    pass
            else:
                await bot.send_message(
                    chat_id=ticket["forum_chat_id"],
                    message_thread_id=ticket["forum_thread_id"],
                    text=f"🔒 Customer closed ticket <code>{esc(ticket['ticket_code'])}</code>.",
                    parse_mode="HTML",
                )

        elif new_status == "open" and ticket["status"] == "closed":
            try:
                await bot.reopen_forum_topic(
                    chat_id=ticket["forum_chat_id"],
                    message_thread_id=ticket["forum_thread_id"],
                )
            except TelegramBadRequest:
                pass
            try:
                await bot.send_message(
                    chat_id=ticket["user_id"],
                    text=(
                        f"🔓 Your support ticket <code>{esc(ticket['ticket_code'])}</code> "
                        "has been <b>Reopened</b>. You can continue sending messages here."
                    ),
                    parse_mode="HTML",
                )
            except (TelegramForbiddenError, TelegramBadRequest):
                pass

        action_name = f"ticket_{new_status}" if not by_customer else "ticket_closed_by_customer"
        await self.repo.log_activity(
            admin_id=actor_id,
            action=action_name,
            target_type="ticket",
            target_id=str(ticket_id),
            details={"ticket_code": ticket["ticket_code"], "new_status": new_status},
        )
        return updated
