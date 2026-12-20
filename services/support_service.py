"""Advanced Telegram Supergroup Forum-based Customer Support Service."""

import asyncio
import logging
from typing import Any, Awaitable, Callable, Dict, List, Optional, Tuple

from aiogram import Bot
from aiogram.exceptions import TelegramBadRequest, TelegramForbiddenError
from aiogram.types import Message

from database.repositories import Repository
from keyboards.admin_kb import ticket_topic_kb
from services.admin_service import AdminService
from utils.formatting import esc, fmt_dt, format_username, status_badge, truncate
from utils.media import detect_message_type, extract_preview_text, relay_media_group, relay_single_message

logger = logging.getLogger(__name__)


def _is_topic_closed_error(exc: Exception) -> bool:
    msg = str(exc).lower()
    return "topic_closed" in msg or "topic is closed" in msg


def _is_topic_missing_error(exc: Exception) -> bool:
    msg = str(exc).lower()
    return (
        "thread not found" in msg
        or "topic_id_invalid" in msg
        or "topic not found" in msg
        or "message thread not found" in msg
    )


class SupportService:
    """Manages support tickets, permanent Forum Topics, and 2-way message synchronization."""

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
        self._topic_locks: Dict[Tuple[int, Optional[int]], asyncio.Lock] = {}

    def _get_topic_lock(self, user_id: int, product_id: Optional[int]) -> asyncio.Lock:
        key = (user_id, product_id)
        lock = self._topic_locks.get(key)
        if lock is None:
            lock = asyncio.Lock()
            self._topic_locks[key] = lock
        return lock

    @staticmethod
    def format_ticket_card(
        ticket: Dict[str, Any],
        user: Dict[str, Any],
        attachments_count: int = 0,
    ) -> str:
        product_name = ticket.get("product_name") or "General Support"
        cat_icon = ticket.get("issue_category_icon") or "🛠️"
        cat_name = ticket.get("issue_category_name") or "General Inquiry"
        desc = (ticket.get("description") or "").strip()
        assigned_id = ticket.get("assigned_admin_id")

        lines = [
            f"🎫 <b>Support Ticket {esc(ticket['ticket_code'])}</b>",
            "━━━━━━━━━━━━━━━━━━━━",
            f"<b>Status:</b> {status_badge(ticket['status'])}",
            f"<b>Ticket ID:</b> <code>{esc(ticket['ticket_code'])}</code> (#{ticket['id']})",
            f"<b>Product:</b> {esc(product_name)}",
            f"<b>Category:</b> {esc(cat_icon)} {esc(cat_name)}",
            f"<b>Created:</b> {fmt_dt(ticket.get('created_at'))}",
        ]
        if assigned_id:
            lines.append(f"<b>Assigned Admin:</b> <code>{assigned_id}</code>")
        if attachments_count:
            lines.append(f"<b>Attachments:</b> {attachments_count} file(s)")
        if desc:
            lines.append(f"\n<b>📝 Description:</b>\n{esc(truncate(desc, 800))}")

        lines.extend(
            [
                "",
                "<b>👤 Customer Information</b>",
                f"• <b>User ID:</b> <code>{user['user_id']}</code>",
                f"• <b>First Name:</b> {esc(user.get('first_name'))}",
                f"• <b>Username:</b> {format_username(user.get('username'))}",
                f"• <b>Registered:</b> {fmt_dt(user.get('registered_at'))}",
            ]
        )
        return "\n".join(lines)

    async def _create_forum_topic_for_mapping(
        self,
        bot: Bot,
        user: Dict[str, Any],
        product: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        first_name = truncate(user.get("first_name") or "Customer", 24)
        if product:
            prod_label = truncate(product.get("name") or "Product", 28)
            topic_name = f"💬 {first_name} | {prod_label}"
        else:
            topic_name = f"💬 {first_name} | General Support"

        topic = await bot.create_forum_topic(
            chat_id=self.forum_group_id,
            name=topic_name,
        )
        product_id = product["id"] if product else None
        return await self.repo.upsert_permanent_topic_mapping(
            user_id=user["user_id"],
            product_id=product_id,
            forum_chat_id=self.forum_group_id,
            forum_thread_id=topic.message_thread_id,
            is_topic_closed=False,
        )

    async def _reopen_forum_topic_safe(
        self, bot: Bot, forum_chat_id: int, forum_thread_id: int
    ) -> None:
        try:
            await bot.reopen_forum_topic(
                chat_id=forum_chat_id,
                message_thread_id=forum_thread_id,
            )
            await self.repo.set_topic_closed_state(forum_chat_id, forum_thread_id, False)
        except TelegramBadRequest as exc:
            if "not_modified" in str(exc).lower():
                await self.repo.set_topic_closed_state(forum_chat_id, forum_thread_id, False)
            elif _is_topic_missing_error(exc):
                raise

    async def _ensure_permanent_topic(
        self,
        bot: Bot,
        user: Dict[str, Any],
        product: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """Return existing permanent topic mapping for (user, product) or create one."""
        product_id = product["id"] if product else None
        mapping = await self.repo.get_permanent_topic_mapping(user["user_id"], product_id)
        if mapping:
            if mapping.get("is_topic_closed"):
                try:
                    await self._reopen_forum_topic_safe(
                        bot, mapping["forum_chat_id"], mapping["forum_thread_id"]
                    )
                    mapping["is_topic_closed"] = False
                except TelegramBadRequest as exc:
                    if _is_topic_missing_error(exc):
                        logger.warning(
                            "Permanent topic %s missing for user=%s product=%s; creating replacement.",
                            mapping["forum_thread_id"],
                            user["user_id"],
                            product_id,
                        )
                        return await self._create_forum_topic_for_mapping(bot, user, product)
            return mapping

        return await self._create_forum_topic_for_mapping(bot, user, product)

    async def _send_with_topic_recovery(
        self,
        bot: Bot,
        mapping: Dict[str, Any],
        user: Dict[str, Any],
        product: Optional[Dict[str, Any]],
        send_fn: Callable[[int, int], Awaitable[Any]],
    ) -> Tuple[Any, Dict[str, Any]]:
        """Send into permanent topic; reopen if closed, replace only if genuinely deleted."""
        chat_id = mapping["forum_chat_id"]
        thread_id = mapping["forum_thread_id"]
        try:
            res = await send_fn(chat_id, thread_id)
            return res, mapping
        except TelegramBadRequest as exc:
            if _is_topic_closed_error(exc):
                try:
                    await self._reopen_forum_topic_safe(bot, chat_id, thread_id)
                    mapping["is_topic_closed"] = False
                    res = await send_fn(chat_id, thread_id)
                    return res, mapping
                except TelegramBadRequest as inner_exc:
                    if not _is_topic_missing_error(inner_exc):
                        raise
                    mapping = await self._create_forum_topic_for_mapping(bot, user, product)
                    res = await send_fn(mapping["forum_chat_id"], mapping["forum_thread_id"])
                    return res, mapping
            if _is_topic_missing_error(exc):
                logger.warning(
                    "Topic %s missing when sending for user=%s; creating replacement.",
                    thread_id,
                    user["user_id"],
                )
                mapping = await self._create_forum_topic_for_mapping(bot, user, product)
                res = await send_fn(mapping["forum_chat_id"], mapping["forum_thread_id"])
                return res, mapping
            raise

    async def _send_ticket_attachments_to_topic(
        self,
        bot: Bot,
        forum_chat_id: int,
        forum_thread_id: int,
        ticket_code: str,
        attachments: List[Dict[str, Any]],
    ) -> None:
        for att in attachments:
            ftype = att["file_type"]
            fid = att["file_id"]
            cap = att.get("caption") or f"📎 Attachment for {ticket_code}"
            try:
                if ftype == "photo":
                    await bot.send_photo(
                        chat_id=forum_chat_id,
                        message_thread_id=forum_thread_id,
                        photo=fid,
                        caption=cap,
                    )
                elif ftype == "video":
                    await bot.send_video(
                        chat_id=forum_chat_id,
                        message_thread_id=forum_thread_id,
                        video=fid,
                        caption=cap,
                    )
                elif ftype == "document":
                    await bot.send_document(
                        chat_id=forum_chat_id,
                        message_thread_id=forum_thread_id,
                        document=fid,
                        caption=cap,
                    )
                elif ftype == "voice":
                    await bot.send_voice(
                        chat_id=forum_chat_id,
                        message_thread_id=forum_thread_id,
                        voice=fid,
                        caption=cap,
                    )
                elif ftype == "audio":
                    await bot.send_audio(
                        chat_id=forum_chat_id,
                        message_thread_id=forum_thread_id,
                        audio=fid,
                        caption=cap,
                    )
                elif ftype == "animation":
                    await bot.send_animation(
                        chat_id=forum_chat_id,
                        message_thread_id=forum_thread_id,
                        animation=fid,
                        caption=cap,
                    )
            except TelegramBadRequest as exc:
                logger.warning("Failed to send attachment %s to topic: %s", fid, exc)

    async def raise_ticket(
        self,
        bot: Bot,
        user: Dict[str, Any],
        product: Optional[Dict[str, Any]] = None,
        issue_category: Optional[Dict[str, Any]] = None,
        description: str = "",
        attachments: Optional[List[Dict[str, Any]]] = None,
    ) -> Dict[str, Any]:
        """Raise a new ticket for (user, product), always reusing the permanent topic."""
        product_id = product["id"] if product else None
        issue_category_id = issue_category["id"] if issue_category else None
        atts = attachments or []

        async with self._get_topic_lock(user["user_id"], product_id):
            mapping = await self._ensure_permanent_topic(bot, user, product)
            ticket_code = await self.repo.next_ticket_code()

            # Build preview ticket dict for card formatting before/after insert
            ticket = await self.repo.create_ticket(
                ticket_code=ticket_code,
                user_id=user["user_id"],
                forum_chat_id=mapping["forum_chat_id"],
                forum_thread_id=mapping["forum_thread_id"],
                product_id=product_id,
                issue_category_id=issue_category_id,
                permanent_topic_id=mapping.get("id"),
                description=description,
            )
            if atts:
                await self.repo.add_ticket_attachments(ticket["id"], user["user_id"], atts)

            card_text = self.format_ticket_card(ticket, user, attachments_count=len(atts))
            info_msg, mapping = await self._send_with_topic_recovery(
                bot=bot,
                mapping=mapping,
                user=user,
                product=product,
                send_fn=lambda cid, tid: bot.send_message(
                    chat_id=cid,
                    message_thread_id=tid,
                    text=card_text,
                    parse_mode="HTML",
                    reply_markup=ticket_topic_kb(ticket["id"], ticket["status"]),
                    disable_web_page_preview=True,
                ),
            )
            if (
                mapping["forum_chat_id"] != ticket["forum_chat_id"]
                or mapping["forum_thread_id"] != ticket["forum_thread_id"]
            ):
                # Topic was replaced; keep ticket synced if needed
                ticket["forum_chat_id"] = mapping["forum_chat_id"]
                ticket["forum_thread_id"] = mapping["forum_thread_id"]

            await self.repo.update_ticket_info_message(ticket["id"], info_msg.message_id)
            ticket["info_message_id"] = info_msg.message_id

            if atts:
                await self._send_ticket_attachments_to_topic(
                    bot,
                    mapping["forum_chat_id"],
                    mapping["forum_thread_id"],
                    ticket["ticket_code"],
                    atts,
                )

            try:
                await bot.pin_chat_message(
                    chat_id=mapping["forum_chat_id"],
                    message_id=info_msg.message_id,
                    disable_notification=True,
                )
            except TelegramBadRequest:
                pass

            return ticket

    async def get_or_create_ticket(
        self,
        bot: Bot,
        user: Dict[str, Any],
        product: Optional[Dict[str, Any]] = None,
    ) -> Tuple[Dict[str, Any], bool]:
        """Return existing active ticket or create a new ticket reusing permanent topic."""
        existing = await self.repo.get_active_ticket_for_user(user["user_id"])
        if existing:
            return existing, False

        ticket = await self.raise_ticket(bot=bot, user=user, product=product)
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
            await self.repo.update_ticket_status(ticket["id"], "open", actor_id=user["user_id"])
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

        # Resolve target ticket (if replying to a specific mapped message, prefer its ticket)
        ticket = None
        if message.reply_to_message:
            replied_map = await self.repo.get_mapping_by_forum_msg(
                message.chat.id, message.reply_to_message.message_id
            )
            if replied_map:
                ticket = await self.repo.get_ticket_by_id(replied_map["ticket_id"])
        if ticket is None:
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
        atts = await self.repo.list_ticket_attachments(ticket_id)
        try:
            await bot.edit_message_text(
                chat_id=ticket["forum_chat_id"],
                message_id=ticket["info_message_id"],
                text=self.format_ticket_card(ticket, user, attachments_count=len(atts)),
                parse_mode="HTML",
                reply_markup=ticket_topic_kb(ticket["id"], ticket["status"]),
                disable_web_page_preview=True,
            )
        except TelegramBadRequest:
            pass

    async def assign_admin(
        self,
        bot: Bot,
        ticket_id: int,
        admin_id: int,
        actor_id: int,
    ) -> Optional[Dict[str, Any]]:
        """Assign an admin to a ticket and refresh the topic card."""
        await self.admin_service.require_permission(actor_id, "manage_tickets")
        updated = await self.repo.assign_ticket_admin(ticket_id, admin_id, actor_id)
        if not updated:
            return None
        await self._refresh_topic_card(bot, ticket_id)
        await self.repo.log_activity(
            admin_id=actor_id,
            action="ticket_assigned",
            target_type="ticket",
            target_id=str(ticket_id),
            details={"assigned_admin_id": admin_id, "ticket_code": updated["ticket_code"]},
        )
        return updated

    async def change_ticket_status(
        self,
        bot: Bot,
        ticket_id: int,
        new_status: str,
        actor_id: int,
        by_customer: bool = False,
    ) -> Optional[Dict[str, Any]]:
        """Update ticket status, sync topic state, log history, and notify customer."""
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
                await self.repo.set_topic_closed_state(
                    ticket["forum_chat_id"], ticket["forum_thread_id"], True
                )
            except TelegramBadRequest:
                pass
            if by_customer:
                await bot.send_message(
                    chat_id=ticket["forum_chat_id"],
                    message_thread_id=ticket["forum_thread_id"],
                    text=f"🔒 Customer closed ticket <code>{esc(ticket['ticket_code'])}</code>.",
                    parse_mode="HTML",
                )

        elif new_status in ("open", "reopened") and ticket["status"] in ("closed", "resolved"):
            try:
                await self._reopen_forum_topic_safe(
                    bot, ticket["forum_chat_id"], ticket["forum_thread_id"]
                )
            except TelegramBadRequest:
                pass

        if not by_customer:
            try:
                await bot.send_message(
                    chat_id=ticket["user_id"],
                    text=(
                        f"🔔 <b>Ticket Status Updated</b>\n"
                        f"<b>Ticket ID:</b> <code>{esc(ticket['ticket_code'])}</code>\n"
                        f"<b>New Status:</b> {status_badge(new_status)}"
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
