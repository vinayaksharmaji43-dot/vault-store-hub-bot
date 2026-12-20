"""Customer-side support ticket handlers (Ticket Raising, My Tickets, & Message Forwarding)."""

import math
from typing import Any, Dict, List, Optional

from aiogram import Bot, F, Router
from aiogram.exceptions import TelegramBadRequest
from aiogram.filters import StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, Message

from database.repositories import Repository
from keyboards.user_kb import (
    back_home_kb,
    issue_categories_kb,
    main_menu_kb,
    my_ticket_detail_kb,
    my_tickets_list_kb,
    support_active_kb,
    ticket_attachment_kb,
    ticket_confirm_kb,
)
from services.issue_category_service import IssueCategoryService
from services.project_service import ProjectService
from services.support_service import SupportService
from utils.formatting import esc, fmt_dt, status_badge, truncate

router = Router(name="support_user")


class SupportChatState(StatesGroup):
    chatting = State()


class TicketRaiseState(StatesGroup):
    waiting_description = State()
    waiting_attachments = State()
    waiting_confirm = State()


def _extract_attachment(message: Message) -> Optional[Dict[str, Any]]:
    if message.photo:
        return {
            "file_id": message.photo[-1].file_id,
            "file_type": "photo",
            "file_name": None,
            "caption": message.caption,
        }
    if message.video:
        return {
            "file_id": message.video.file_id,
            "file_type": "video",
            "file_name": message.video.file_name,
            "caption": message.caption,
        }
    if message.document:
        return {
            "file_id": message.document.file_id,
            "file_type": "document",
            "file_name": message.document.file_name,
            "caption": message.caption,
        }
    if message.voice:
        return {
            "file_id": message.voice.file_id,
            "file_type": "voice",
            "file_name": None,
            "caption": message.caption,
        }
    if message.audio:
        return {
            "file_id": message.audio.file_id,
            "file_type": "audio",
            "file_name": message.audio.file_name,
            "caption": message.caption,
        }
    if message.animation:
        return {
            "file_id": message.animation.file_id,
            "file_type": "animation",
            "file_name": message.animation.file_name,
            "caption": message.caption,
        }
    return None


async def _edit_or_send(callback: CallbackQuery, text: str, markup) -> None:
    if callback.message is None:
        return
    try:
        if callback.message.photo or callback.message.video or callback.message.document:
            await callback.message.delete()
            await callback.message.answer(
                text, parse_mode="HTML", reply_markup=markup, disable_web_page_preview=True
            )
        else:
            await callback.message.edit_text(
                text, parse_mode="HTML", reply_markup=markup, disable_web_page_preview=True
            )
    except TelegramBadRequest:
        await callback.message.answer(
            text, parse_mode="HTML", reply_markup=markup, disable_web_page_preview=True
        )


def _format_ticket_summary(data: Dict[str, Any]) -> str:
    atts = data.get("attachments") or []
    return (
        "📋 <b>Review Your Support Ticket</b>\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        f"<b>Product:</b> {esc(data.get('product_name', 'N/A'))}\n"
        f"<b>Issue Category:</b> {esc(data.get('category_icon', '🛠️'))} "
        f"{esc(data.get('category_name', 'N/A'))}\n"
        f"<b>Description:</b>\n{esc(data.get('description', ''))}\n\n"
        f"<b>Attachments:</b> {len(atts)} file(s)\n\n"
        "Tap <b>Confirm &amp; Raise Ticket</b> to submit:"
    )


# ------------------------------------------------------------------
# Structured Ticket Raising Flow (Explore -> Product -> Issue Category -> Summary -> Confirm)
# ------------------------------------------------------------------
@router.callback_query(F.data.startswith("u:issue:"))
async def cb_select_issue_category(
    callback: CallbackQuery,
    state: FSMContext,
    project_service: ProjectService,
    issue_category_service: IssueCategoryService,
) -> None:
    project_id = int(callback.data.split(":")[2])
    proj = await project_service.get_project(project_id)
    if not proj or not proj.get("is_enabled"):
        await callback.answer("This project is currently unavailable.", show_alert=True)
        return

    categories = await issue_category_service.list_categories(active_only=True)
    await state.clear()
    await state.update_data(product_id=project_id, product_name=proj["name"])

    text = (
        f"🛠️ <b>Report an Issue — {esc(proj['name'])}</b>\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        "Select the issue category that best matches your problem:"
    )
    await _edit_or_send(callback, text, issue_categories_kb(project_id, categories))
    await callback.answer()


@router.callback_query(F.data.startswith("u:issue_cat:"))
async def cb_issue_category_chosen(
    callback: CallbackQuery,
    state: FSMContext,
    project_service: ProjectService,
    issue_category_service: IssueCategoryService,
) -> None:
    parts = callback.data.split(":")  # u:issue_cat:<project_id>:<cat_id>
    project_id = int(parts[2])
    cat_id = int(parts[3])

    proj = await project_service.get_project(project_id)
    cat = await issue_category_service.get_category(cat_id)
    if not proj or not cat:
        await callback.answer("Project or category not found.", show_alert=True)
        return

    await state.set_state(TicketRaiseState.waiting_description)
    await state.update_data(
        product_id=project_id,
        product_name=proj["name"],
        category_id=cat_id,
        category_name=cat["name"],
        category_icon=cat.get("icon", "🛠️"),
        attachments=[],
    )

    text = (
        f"📝 <b>Describe Your Issue</b>\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        f"<b>Product:</b> {esc(proj['name'])}\n"
        f"<b>Category:</b> {esc(cat.get('icon', '🛠️'))} {esc(cat['name'])}\n\n"
        "Please send a clear description of the problem you are facing "
        "(you can also attach a screenshot with a caption)."
    )
    await _edit_or_send(callback, text, issue_categories_kb(project_id, []))
    await callback.answer()


@router.message(TicketRaiseState.waiting_description, F.chat.type == "private")
async def msg_ticket_description(message: Message, state: FSMContext) -> None:
    if message.text and message.text.startswith("/"):
        return

    att = _extract_attachment(message)
    desc = (message.text or message.caption or "").strip()
    if not desc and not att:
        await message.answer("Please describe your issue in text or send a screenshot with details.")
        return

    if not desc and att:
        desc = "[Attachment provided]"

    data = await state.get_data()
    attachments: List[Dict[str, Any]] = list(data.get("attachments") or [])
    if att:
        attachments.append(att)

    await state.update_data(description=desc, attachments=attachments)
    await state.set_state(TicketRaiseState.waiting_attachments)

    await message.answer(
        "📎 <b>Attachments (Optional)</b>\n\n"
        f"Description saved! Current attachments: <b>{len(attachments)}</b>.\n"
        "Send any screenshots, videos, or documents, or tap <b>Review Summary</b> to continue:",
        parse_mode="HTML",
        reply_markup=ticket_attachment_kb(data["product_id"]),
    )


@router.message(TicketRaiseState.waiting_attachments, F.chat.type == "private")
async def msg_ticket_attachments(message: Message, state: FSMContext) -> None:
    if message.text and message.text.startswith("/"):
        return

    data = await state.get_data()
    att = _extract_attachment(message)
    if att:
        attachments: List[Dict[str, Any]] = list(data.get("attachments") or [])
        attachments.append(att)
        await state.update_data(attachments=attachments)
        await message.answer(
            f"📎 Attachment added (Total: <b>{len(attachments)}</b>).\n"
            "Send more files or tap <b>Review Summary</b>:",
            parse_mode="HTML",
            reply_markup=ticket_attachment_kb(data["product_id"]),
        )
        return

    if message.text:
        extra = message.text.strip()
        new_desc = f"{data.get('description', '')}\n{extra}".strip()
        await state.update_data(description=new_desc)
        await message.answer(
            "📝 Added to description. Tap <b>Review Summary</b> when ready:",
            parse_mode="HTML",
            reply_markup=ticket_attachment_kb(data["product_id"]),
        )


@router.callback_query(F.data == "u:issue_review")
async def cb_issue_review(callback: CallbackQuery, state: FSMContext) -> None:
    data = await state.get_data()
    if not data.get("product_id") or not data.get("description"):
        await callback.answer("Please describe your issue first.", show_alert=True)
        return
    await state.set_state(TicketRaiseState.waiting_confirm)
    await _edit_or_send(callback, _format_ticket_summary(data), ticket_confirm_kb(data["product_id"]))
    await callback.answer()


@router.callback_query(F.data == "u:issue_back_desc")
async def cb_issue_back_desc(callback: CallbackQuery, state: FSMContext) -> None:
    data = await state.get_data()
    product_id = data.get("product_id")
    if not product_id:
        await callback.answer("Session expired.", show_alert=True)
        return
    await state.set_state(TicketRaiseState.waiting_description)
    await _edit_or_send(
        callback,
        "📝 Send a new description for your issue:",
        ticket_attachment_kb(product_id),
    )
    await callback.answer()


@router.callback_query(F.data == "u:issue_confirm")
async def cb_issue_confirm(
    callback: CallbackQuery,
    state: FSMContext,
    bot: Bot,
    db_user: Dict[str, Any],
    project_service: ProjectService,
    issue_category_service: IssueCategoryService,
    support_service: SupportService,
) -> None:
    data = await state.get_data()
    product_id = data.get("product_id")
    category_id = data.get("category_id")
    if not product_id or not category_id:
        await callback.answer("Ticket session expired. Please start again.", show_alert=True)
        await state.clear()
        return

    proj = await project_service.get_project(product_id)
    cat = await issue_category_service.get_category(category_id)
    if not proj or not cat:
        await callback.answer("Product or category no longer exists.", show_alert=True)
        await state.clear()
        return

    ticket = await support_service.raise_ticket(
        bot=bot,
        user=db_user,
        product=proj,
        issue_category=cat,
        description=data.get("description", ""),
        attachments=data.get("attachments") or [],
    )
    await state.set_state(SupportChatState.chatting)

    text = (
        "✅ <b>Ticket Submitted Successfully!</b>\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        f"<b>Ticket ID:</b> <code>{esc(ticket['ticket_code'])}</code>\n"
        f"<b>Product:</b> {esc(proj['name'])}\n"
        f"<b>Category:</b> {esc(cat.get('icon', '🛠️'))} {esc(cat['name'])}\n"
        f"<b>Status:</b> {status_badge(ticket['status'])}\n\n"
        "Our support team has received your ticket. "
        "You can send follow-up messages or screenshots here anytime."
    )
    await _edit_or_send(callback, text, support_active_kb())
    await callback.answer("Ticket raised!")


# ------------------------------------------------------------------
# My Tickets (Customer Ticket History & Follow-up)
# ------------------------------------------------------------------
@router.callback_query(F.data.startswith("u:my_tickets:"))
async def cb_my_tickets(
    callback: CallbackQuery,
    repo: Repository,
    db_user: Dict[str, Any],
) -> None:
    page = int(callback.data.split(":")[2])
    per_page = 6
    total = await repo.count_user_tickets(db_user["user_id"])
    total_pages = max(1, math.ceil(total / per_page))
    tickets = await repo.list_user_tickets(
        db_user["user_id"], offset=page * per_page, limit=per_page
    )

    if not tickets:
        text = (
            "🎫 <b>My Support Tickets</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            "You haven't raised any tickets yet.\n\n"
            "Use <b>Explore All</b> to report an issue on any Bot or Website, "
            "or tap <b>Talk to Admin</b>."
        )
        await _edit_or_send(callback, text, back_home_kb())
    else:
        text = (
            "🎫 <b>My Support Tickets</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            f"Total tickets: <b>{total}</b> (Page {page + 1}/{total_pages})\n"
            "Select a ticket to view details or send a follow-up:"
        )
        await _edit_or_send(callback, text, my_tickets_list_kb(tickets, page, total_pages))
    await callback.answer()


@router.callback_query(F.data.startswith("u:tkt_view:"))
async def cb_my_ticket_detail(
    callback: CallbackQuery,
    repo: Repository,
    db_user: Dict[str, Any],
) -> None:
    parts = callback.data.split(":")  # u:tkt_view:<ticket_id>:<page>
    ticket_id = int(parts[2])
    page = int(parts[3]) if len(parts) > 3 else 0

    ticket = await repo.get_ticket_by_id(ticket_id)
    if not ticket or ticket["user_id"] != db_user["user_id"]:
        await callback.answer("Ticket not found.", show_alert=True)
        return

    history = await repo.list_ticket_status_history(ticket_id)
    hist_lines = "\n".join(
        f"• {status_badge(h['new_status'])} ({fmt_dt(h.get('created_at'))})"
        for h in history[-5:]
    ) or "• Created"

    prod_name = ticket.get("product_name") or "General Support"
    cat_icon = ticket.get("issue_category_icon") or "🛠️"
    cat_name = ticket.get("issue_category_name") or "General Inquiry"
    desc = truncate(ticket.get("description") or "No description", 500)

    text = (
        f"🎫 <b>Ticket {esc(ticket['ticket_code'])}</b>\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        f"<b>Status:</b> {status_badge(ticket['status'])}\n"
        f"<b>Product:</b> {esc(prod_name)}\n"
        f"<b>Category:</b> {esc(cat_icon)} {esc(cat_name)}\n"
        f"<b>Created:</b> {fmt_dt(ticket.get('created_at'))}\n\n"
        f"<b>📝 Description:</b>\n{esc(desc)}\n\n"
        f"<b>📜 Status History:</b>\n{hist_lines}"
    )
    await _edit_or_send(callback, text, my_ticket_detail_kb(ticket, page=page))
    await callback.answer()


@router.callback_query(F.data.startswith("u:tkt_followup:"))
async def cb_ticket_followup(
    callback: CallbackQuery,
    state: FSMContext,
    bot: Bot,
    repo: Repository,
    db_user: Dict[str, Any],
    support_service: SupportService,
) -> None:
    ticket_id = int(callback.data.split(":")[2])
    ticket = await repo.get_ticket_by_id(ticket_id)
    if not ticket or ticket["user_id"] != db_user["user_id"]:
        await callback.answer("Ticket not found.", show_alert=True)
        return

    if ticket["status"] in ("closed", "resolved"):
        ticket = await support_service.change_ticket_status(
            bot=bot,
            ticket_id=ticket_id,
            new_status="reopened",
            actor_id=db_user["user_id"],
            by_customer=True,
        ) or ticket

    await state.set_state(SupportChatState.chatting)
    text = (
        f"💬 <b>Follow-up Active — {esc(ticket['ticket_code'])}</b>\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        f"<b>Status:</b> {status_badge(ticket['status'])}\n\n"
        "Send your follow-up message or media below — it will be delivered to the support topic."
    )
    await _edit_or_send(callback, text, support_active_kb())
    await callback.answer()


# ------------------------------------------------------------------
# General Talk to Admin & Two-Way Messaging
# ------------------------------------------------------------------
@router.callback_query(F.data == "u:support")
async def cb_talk_to_admin(
    callback: CallbackQuery,
    state: FSMContext,
    bot: Bot,
    db_user: Dict[str, Any],
    support_service: SupportService,
) -> None:
    ticket, created = await support_service.get_or_create_ticket(bot, db_user)
    await state.set_state(SupportChatState.chatting)

    if created:
        text = (
            "💬 <b>Support Ticket Created</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            f"<b>Ticket ID:</b> <code>{esc(ticket['ticket_code'])}</code>\n"
            f"<b>Status:</b> {status_badge(ticket['status'])}\n\n"
            "Send your message, photo, video, voice note, document, or location here — "
            "it will be delivered directly to our support team."
        )
    else:
        text = (
            "💬 <b>Connected to Your Active Ticket</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            f"<b>Ticket ID:</b> <code>{esc(ticket['ticket_code'])}</code>\n"
            f"<b>Status:</b> {status_badge(ticket['status'])}\n\n"
            "Send your message or media below and our team will reply here."
        )

    await _edit_or_send(callback, text, support_active_kb())
    await callback.answer()


@router.callback_query(F.data == "u:tkt_close")
async def cb_customer_close_ticket(
    callback: CallbackQuery,
    state: FSMContext,
    bot: Bot,
    repo: Repository,
    support_service: SupportService,
    is_admin: bool = False,
) -> None:
    ticket = await repo.get_active_ticket_for_user(callback.from_user.id)
    if not ticket:
        await state.clear()
        await callback.answer("You have no active ticket.", show_alert=True)
        return

    await support_service.change_ticket_status(
        bot=bot,
        ticket_id=ticket["id"],
        new_status="closed",
        actor_id=callback.from_user.id,
        by_customer=True,
    )
    await state.clear()
    await _edit_or_send(
        callback,
        f"🔒 Ticket <code>{esc(ticket['ticket_code'])}</code> has been closed.\n"
        "You can raise a new ticket anytime from Explore All or My Tickets.",
        main_menu_kb(is_admin=is_admin),
    )
    await callback.answer("Ticket closed.")


@router.message(
    F.chat.type == "private",
    StateFilter(None, SupportChatState.chatting),
)
async def msg_user_to_support(
    message: Message,
    state: FSMContext,
    bot: Bot,
    db_user: Dict[str, Any],
    repo: Repository,
    support_service: SupportService,
    is_admin: bool = False,
) -> None:
    """
    Forward private messages from customers to their support topic.
    If the user has an active ticket OR is in SupportChatState.chatting,
    forward immediately. Otherwise, prompt them with the main menu.
    """
    if message.text and message.text.startswith("/"):
        return

    current_state = await state.get_state()
    active_ticket = await repo.get_active_ticket_for_user(db_user["user_id"])

    if current_state != SupportChatState.chatting.state and active_ticket is None:
        await message.answer(
            "👋 Use the menu below to explore <b>VAULT STORE</b>, view your tickets, or start a support chat:",
            parse_mode="HTML",
            reply_markup=main_menu_kb(is_admin=is_admin),
        )
        return

    ticket = await support_service.forward_user_message(bot, message, db_user)
    if ticket and current_state != SupportChatState.chatting.state:
        await state.set_state(SupportChatState.chatting)
