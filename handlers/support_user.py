"""Customer-side support ticket handlers (Talk to Admin & message forwarding)."""

from typing import Any, Dict

from aiogram import Bot, F, Router
from aiogram.exceptions import TelegramBadRequest
from aiogram.filters import StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, Message

from database.repositories import Repository
from keyboards.user_kb import main_menu_kb, support_active_kb
from services.project_service import ProjectService
from services.support_service import SupportService
from utils.formatting import esc, status_badge

router = Router(name="support_user")


class SupportChatState(StatesGroup):
    chatting = State()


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

    if callback.message is not None:
        try:
            await callback.message.edit_text(
                text, parse_mode="HTML", reply_markup=support_active_kb()
            )
        except TelegramBadRequest:
            await callback.message.answer(
                text, parse_mode="HTML", reply_markup=support_active_kb()
            )
    await callback.answer()


@router.callback_query(F.data.startswith("u:issue:"))
async def cb_report_project_issue(
    callback: CallbackQuery,
    state: FSMContext,
    bot: Bot,
    db_user: Dict[str, Any],
    project_service: ProjectService,
    support_service: SupportService,
) -> None:
    project_id = int(callback.data.split(":")[2])
    proj = await project_service.get_project(project_id)
    if not proj or not proj.get("is_enabled"):
        await callback.answer("This project is currently unavailable.", show_alert=True)
        return

    ticket, _ = await support_service.get_or_create_ticket(bot, db_user)
    await state.set_state(SupportChatState.chatting)

    kind_parts = []
    if proj.get("bot_url"):
        kind_parts.append(f"Bot: {esc(proj['bot_url'])}")
    if proj.get("website_url"):
        kind_parts.append(f"Website: {esc(proj['website_url'])}")
    links_info = "\n• ".join(kind_parts) if kind_parts else "No URL attached"

    try:
        await bot.send_message(
            chat_id=ticket["forum_chat_id"],
            message_thread_id=ticket["forum_thread_id"],
            text=(
                f"🛠️ <b>Issue Reported For:</b> {esc(proj['name'])}\n"
                f"• <b>Category:</b> {esc(proj.get('category_name', 'Project'))}\n"
                f"• {links_info}"
            ),
            parse_mode="HTML",
            disable_web_page_preview=True,
        )
    except TelegramBadRequest:
        pass

    text = (
        f"🛠️ <b>Report Issue — {esc(proj['name'])}</b>\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        f"<b>Ticket ID:</b> <code>{esc(ticket['ticket_code'])}</code>\n"
        f"<b>Status:</b> {status_badge(ticket['status'])}\n\n"
        f"Please describe the issue you are facing with <b>{esc(proj['name'])}</b> "
        "(you can send text, screenshots, videos, voice notes, or documents)."
    )
    if callback.message is not None:
        try:
            if callback.message.photo or callback.message.video or callback.message.document:
                await callback.message.delete()
                await callback.message.answer(
                    text, parse_mode="HTML", reply_markup=support_active_kb()
                )
            else:
                await callback.message.edit_text(
                    text, parse_mode="HTML", reply_markup=support_active_kb()
                )
        except TelegramBadRequest:
            await callback.message.answer(
                text, parse_mode="HTML", reply_markup=support_active_kb()
            )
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
    if callback.message is not None:
        try:
            await callback.message.edit_text(
                f"🔒 Ticket <code>{esc(ticket['ticket_code'])}</code> has been closed.\n"
                "You can open a new ticket anytime from the main menu.",
                parse_mode="HTML",
                reply_markup=main_menu_kb(is_admin=is_admin),
            )
        except TelegramBadRequest:
            pass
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
            "👋 Use the menu below to explore <b>VAULT STORE</b> or start a support chat:",
            parse_mode="HTML",
            reply_markup=main_menu_kb(is_admin=is_admin),
        )
        return

    ticket = await support_service.forward_user_message(bot, message, db_user)
    if ticket and current_state != SupportChatState.chatting.state:
        await state.set_state(SupportChatState.chatting)
