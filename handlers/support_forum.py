"""Telegram Supergroup Forum Topic handlers (Admin replies & ticket controls)."""

from aiogram import Bot, F, Router
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message

from database.repositories import Repository
from services.admin_service import AdminService, PermissionDeniedError
from services.support_service import SupportService
from utils.formatting import esc, fmt_dt, format_username, status_badge, truncate

router = Router(name="support_forum")

_ACTION_TO_STATUS = {
    "resolve": "resolved",
    "reopen": "reopened",
    "open": "open",
    "pending": "pending",
    "in_progress": "in_progress",
    "close": "closed",
}


@router.callback_query(F.data.startswith("tkt:"))
async def cb_ticket_controls(
    callback: CallbackQuery,
    bot: Bot,
    repo: Repository,
    admin_service: AdminService,
    support_service: SupportService,
) -> None:
    parts = callback.data.split(":")  # tkt:<action>:<ticket_id>[:extra]
    action = parts[1]
    ticket_id = int(parts[2])
    actor_id = callback.from_user.id

    try:
        if action in _ACTION_TO_STATUS:
            new_status = _ACTION_TO_STATUS[action]
            updated = await support_service.change_ticket_status(
                bot=bot, ticket_id=ticket_id, new_status=new_status, actor_id=actor_id
            )
            if not updated:
                await callback.answer("Ticket not found.", show_alert=True)
                return
            await callback.answer(f"Ticket marked as {new_status.replace('_', ' ')}.")
            return

        if action == "assign":
            await admin_service.require_permission(actor_id, "manage_tickets")
            ticket = await repo.get_ticket_by_id(ticket_id)
            if not ticket:
                await callback.answer("Ticket not found.", show_alert=True)
                return
            admins = await admin_service.list_admins()
            rows = [
                [
                    InlineKeyboardButton(
                        text=f"👤 {truncate(a.get('first_name') or str(a['user_id']), 28)} ({a['role']})",
                        callback_data=f"tkt:assign_to:{ticket_id}:{a['user_id']}",
                    )
                ]
                for a in admins
                if a.get("is_active")
            ]
            if not rows:
                await callback.answer("No active admins found.", show_alert=True)
                return
            await bot.send_message(
                chat_id=ticket["forum_chat_id"],
                message_thread_id=ticket["forum_thread_id"],
                text=f"👤 <b>Select Admin to assign to {esc(ticket['ticket_code'])}:</b>",
                parse_mode="HTML",
                reply_markup=InlineKeyboardMarkup(inline_keyboard=rows),
            )
            await callback.answer("Select an admin in the topic.")
            return

        if action == "assign_to":
            admin_id = int(parts[3])
            updated = await support_service.assign_admin(
                bot=bot, ticket_id=ticket_id, admin_id=admin_id, actor_id=actor_id
            )
            if not updated:
                await callback.answer("Ticket not found.", show_alert=True)
                return
            if callback.message is not None:
                try:
                    await callback.message.edit_text(
                        f"✅ Ticket <code>{esc(updated['ticket_code'])}</code> assigned to admin <code>{admin_id}</code>.",
                        parse_mode="HTML",
                    )
                except Exception:
                    pass
            await callback.answer("Admin assigned.")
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
            atts = await repo.list_ticket_attachments(ticket_id)
            prod_name = ticket.get("product_name") or "General Support"
            cat_name = ticket.get("issue_category_name") or "General Inquiry"
            assigned = ticket.get("assigned_admin_id") or "Unassigned"
            detail_text = (
                f"📋 <b>Ticket Details — {esc(ticket['ticket_code'])}</b>\n"
                f"━━━━━━━━━━━━━━━━━━━━\n"
                f"• <b>Status:</b> {status_badge(ticket['status'])}\n"
                f"• <b>Product:</b> {esc(prod_name)}\n"
                f"• <b>Issue Category:</b> {esc(cat_name)}\n"
                f"• <b>Assigned Admin:</b> <code>{esc(assigned)}</code>\n"
                f"• <b>Attachments:</b> {len(atts)} file(s)\n"
                f"• <b>Submitted:</b> {fmt_dt(ticket.get('created_at'))}\n"
                f"• <b>Description:</b> {esc(truncate(ticket.get('description') or 'N/A', 400))}\n\n"
                f"<b>👤 Customer Details</b>\n"
                f"• <b>User ID:</b> <code>{user['user_id']}</code>\n"
                f"• <b>First Name:</b> {esc(user.get('first_name'))}\n"
                f"• <b>Last Name:</b> {esc(user.get('last_name') or 'N/A')}\n"
                f"• <b>Username:</b> {format_username(user.get('username'))}\n"
                f"• <b>Blocked:</b> {'🚫 Yes' if user.get('is_blocked') else '✅ No'}\n"
                f"• <b>Registered:</b> {fmt_dt(user.get('registered_at'))}\n"
                f"• <b>Last Active:</b> {fmt_dt(user.get('last_active_at'))}"
            )
            await bot.send_message(
                chat_id=ticket["forum_chat_id"],
                message_thread_id=ticket["forum_thread_id"],
                text=detail_text,
                parse_mode="HTML",
            )
            await callback.answer("Ticket details posted in topic.")
            return

        if action == "history":
            await admin_service.require_permission(actor_id, "view_customer_details")
            ticket = await repo.get_ticket_by_id(ticket_id)
            if not ticket:
                await callback.answer("Ticket not found.", show_alert=True)
                return
            history = await repo.list_user_tickets(ticket["user_id"], limit=10)
            lines = [
                f"• <code>{esc(t['ticket_code'])}</code> — {status_badge(t['status'])} "
                f"({esc(t.get('product_name') or 'General')}, {fmt_dt(t.get('created_at'))})"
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
