"""Telegram Supergroup Forum Topic handlers (Admin replies & ticket controls)."""

from aiogram import Bot, F, Router
from aiogram.types import CallbackQuery, Message

from database.repositories import Repository
from services.admin_service import AdminService, PermissionDeniedError
from services.support_service import SupportService
from utils.formatting import esc, fmt_dt, format_username, status_badge

router = Router(name="support_forum")


@router.callback_query(F.data.startswith("tkt:"))
async def cb_ticket_controls(
    callback: CallbackQuery,
    bot: Bot,
    repo: Repository,
    admin_service: AdminService,
    support_service: SupportService,
) -> None:
    parts = callback.data.split(":")  # tkt:<action>:<ticket_id>
    action = parts[1]
    ticket_id = int(parts[2])
    actor_id = callback.from_user.id

    try:
        if action in ("close", "reopen", "open", "pending"):
            new_status = "open" if action in ("reopen", "open") else (
                "closed" if action == "close" else "pending"
            )
            updated = await support_service.change_ticket_status(
                bot=bot, ticket_id=ticket_id, new_status=new_status, actor_id=actor_id
            )
            if not updated:
                await callback.answer("Ticket not found.", show_alert=True)
                return
            await callback.answer(f"Ticket marked as {new_status}.")
            return

        if action == "details":
            await admin_service.require_permission(actor_id, "view_customer_details")
            ticket = await repo.get_ticket_by_id(ticket_id)
            if not ticket:
                await callback.answer("Ticket not found.", show_alert=True)
                return
            user = await repo.get_user(ticket["user_id"])
            if not user:
                await callback.answer("Customer record not found.", show_alert=True)
                return
            detail_text = (
                f"👤 <b>Customer Details — {esc(ticket['ticket_code'])}</b>\n"
                f"━━━━━━━━━━━━━━━━━━━━\n"
                f"• <b>User ID:</b> <code>{user['user_id']}</code>\n"
                f"• <b>First Name:</b> {esc(user.get('first_name'))}\n"
                f"• <b>Last Name:</b> {esc(user.get('last_name') or 'N/A')}\n"
                f"• <b>Username:</b> {format_username(user.get('username'))}\n"
                f"• <b>Blocked:</b> {'🚫 Yes' if user.get('is_blocked') else '✅ No'}\n"
                f"• <b>Registered:</b> {fmt_dt(user.get('registered_at'))}\n"
                f"• <b>Last Active:</b> {fmt_dt(user.get('last_active_at'))}"
            )
            if callback.message is not None:
                await bot.send_message(
                    chat_id=ticket["forum_chat_id"],
                    message_thread_id=ticket["forum_thread_id"],
                    text=detail_text,
                    parse_mode="HTML",
                )
            await callback.answer("Customer details posted in topic.")
            return

        if action == "history":
            await admin_service.require_permission(actor_id, "view_customer_details")
            ticket = await repo.get_ticket_by_id(ticket_id)
            if not ticket:
                await callback.answer("Ticket not found.", show_alert=True)
                return
            history = await repo.list_user_tickets(ticket["user_id"], limit=10)
            lines = [
                f"• <code>{esc(t['ticket_code'])}</code> — {status_badge(t['status'])} ({fmt_dt(t.get('created_at'))})"
                for t in history
            ]
            history_text = (
                f"📜 <b>Ticket History for User <code>{ticket['user_id']}</code></b>\n"
                f"━━━━━━━━━━━━━━━━━━━━\n"
                + ("\n".join(lines) if lines else "No previous tickets.")
            )
            await bot.send_message(
                chat_id=ticket["forum_chat_id"],
                message_thread_id=ticket["forum_thread_id"],
                text=history_text,
                parse_mode="HTML",
            )
            await callback.answer("Ticket history posted in topic.")
            return

    except PermissionDeniedError:
        await callback.answer("⛔ You do not have permission for this action.", show_alert=True)


@router.message(F.chat.type.in_({"group", "supergroup"}))
async def msg_forum_topic_reply(
    message: Message,
    bot: Bot,
    support_service: SupportService,
) -> None:
    """
    Forward authorized admin messages from valid support Forum Topics to the customer.
    Unrelated group messages, non-ticket topics, and non-admin messages are ignored.
    """
    if message.from_user is None or message.from_user.is_bot:
        return
    # Ignore service messages (topic created/closed/pinned, etc.)
    if (
        message.forum_topic_created
        or message.forum_topic_closed
        or message.forum_topic_reopened
        or message.pinned_message
    ):
        return

    await support_service.forward_admin_reply(
        bot=bot,
        message=message,
        actor_id=message.from_user.id,
    )
