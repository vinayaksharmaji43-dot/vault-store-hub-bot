"""Admin user management handlers (list, search ID/username, profile, block/unblock, tickets)."""

import math
from typing import Any, Dict

from aiogram import F, Router
from aiogram.exceptions import TelegramBadRequest
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message

from keyboards.admin_kb import admin_cancel_kb, user_admin_detail_kb, users_admin_list_kb
from services.admin_service import AdminService, PermissionDeniedError
from services.user_service import UserService
from utils.formatting import esc, fmt_dt, format_username, status_badge

router = Router(name="admin_users")


class UserSearchState(StatesGroup):
    waiting_query = State()


class UserBlockReasonState(StatesGroup):
    waiting_reason = State()


def _format_user_profile(u: Dict[str, Any]) -> str:
    blocked = "🚫 Blocked" if u.get("is_blocked") else "✅ Active"
    reason = f"\n<b>Block Reason:</b> {esc(u.get('block_reason'))}" if u.get("is_blocked") and u.get("block_reason") else ""
    return (
        f"👤 <b>User Profile</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━\n"
        f"<b>User ID:</b> <code>{u['user_id']}</code>\n"
        f"<b>First Name:</b> {esc(u.get('first_name'))}\n"
        f"<b>Last Name:</b> {esc(u.get('last_name') or 'N/A')}\n"
        f"<b>Username:</b> {format_username(u.get('username'))}\n"
        f"<b>Status:</b> {blocked}{reason}\n"
        f"<b>Registered:</b> {fmt_dt(u.get('registered_at'))}\n"
        f"<b>Last Activity:</b> {fmt_dt(u.get('last_active_at'))}"
    )


@router.callback_query(F.data.startswith("a:users:"))
async def cb_admin_users_list(
    callback: CallbackQuery,
    state: FSMContext,
    user_service: UserService,
) -> None:
    await state.clear()
    page = int(callback.data.split(":")[2])
    per_page = 8
    try:
        users, total = await user_service.list_users(callback.from_user.id, page=page, per_page=per_page)
    except PermissionDeniedError:
        await callback.answer("⛔ Permission denied.", show_alert=True)
        return

    total_pages = max(1, math.ceil(total / per_page))
    text = (
        "👥 <b>User Management</b>\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        f"Total registered users: <b>{total}</b> (Page {page + 1}/{total_pages})"
    )
    if callback.message is not None:
        try:
            await callback.message.edit_text(
                text, parse_mode="HTML", reply_markup=users_admin_list_kb(users, page, total_pages)
            )
        except TelegramBadRequest:
            await callback.message.answer(
                text, parse_mode="HTML", reply_markup=users_admin_list_kb(users, page, total_pages)
            )
    await callback.answer()


@router.callback_query(F.data == "a:user_search")
async def cb_admin_user_search_prompt(
    callback: CallbackQuery,
    state: FSMContext,
    admin_service: AdminService,
) -> None:
    try:
        await admin_service.require_permission(callback.from_user.id, "manage_users")
    except PermissionDeniedError:
        await callback.answer("⛔ Permission denied.", show_alert=True)
        return

    await state.set_state(UserSearchState.waiting_query)
    if callback.message is not None:
        await callback.message.edit_text(
            "🔍 <b>Search User</b>\n\nSend a numeric <b>Telegram User ID</b> or <b>@username</b>:",
            parse_mode="HTML",
            reply_markup=admin_cancel_kb("a:users:0"),
        )
    await callback.answer()


@router.message(UserSearchState.waiting_query, F.chat.type == "private")
async def msg_admin_user_search(
    message: Message,
    state: FSMContext,
    user_service: UserService,
) -> None:
    query = (message.text or "").strip()
    if not query:
        await message.answer("Please enter a User ID or @username.")
        return

    await state.clear()
    try:
        matches = await user_service.search_users(message.from_user.id, query)  # type: ignore[union-attr]
    except PermissionDeniedError:
        await message.answer("⛔ Permission denied.")
        return

    if not matches:
        await message.answer(
            f"🔍 No user found matching <b>{esc(query)}</b>.",
            parse_mode="HTML",
            reply_markup=admin_cancel_kb("a:users:0"),
        )
        return

    if len(matches) == 1:
        u = matches[0]
        await message.answer(
            _format_user_profile(u),
            parse_mode="HTML",
            reply_markup=user_admin_detail_kb(u, page=0),
        )
    else:
        await message.answer(
            f"🔍 Found {len(matches)} matching users:",
            reply_markup=users_admin_list_kb(matches, page=0, total_pages=1),
        )


@router.callback_query(F.data.startswith("a:user_view:"))
async def cb_admin_user_view(
    callback: CallbackQuery,
    user_service: UserService,
) -> None:
    parts = callback.data.split(":")
    target_id = int(parts[2])
    page = int(parts[3]) if len(parts) > 3 else 0
    try:
        u = await user_service.get_user_profile(callback.from_user.id, target_id)
    except PermissionDeniedError:
        await callback.answer("⛔ Permission denied.", show_alert=True)
        return
    if not u:
        await callback.answer("User not found.", show_alert=True)
        return

    if callback.message is not None:
        await callback.message.edit_text(
            _format_user_profile(u),
            parse_mode="HTML",
            reply_markup=user_admin_detail_kb(u, page),
        )
    await callback.answer()


@router.callback_query(F.data.startswith("a:user_block:"))
async def cb_admin_user_block_prompt(
    callback: CallbackQuery,
    state: FSMContext,
    admin_service: AdminService,
) -> None:
    try:
        await admin_service.require_permission(callback.from_user.id, "manage_users")
    except PermissionDeniedError:
        await callback.answer("⛔ Permission denied.", show_alert=True)
        return

    parts = callback.data.split(":")
    target_id = int(parts[2])
    page = int(parts[3]) if len(parts) > 3 else 0
    await state.set_state(UserBlockReasonState.waiting_reason)
    await state.update_data(target_user_id=target_id, page=page)

    if callback.message is not None:
        await callback.message.edit_text(
            f"🚫 <b>Block User <code>{target_id}</code></b>\n\n"
            "Send the block reason (or send <code>skip</code> for default):",
            parse_mode="HTML",
            reply_markup=admin_cancel_kb(f"a:user_view:{target_id}:{page}"),
        )
    await callback.answer()


@router.message(UserBlockReasonState.waiting_reason, F.chat.type == "private")
async def msg_admin_user_block_confirm(
    message: Message,
    state: FSMContext,
    user_service: UserService,
) -> None:
    data = await state.get_data()
    target_id = data["target_user_id"]
    page = data.get("page", 0)
    await state.clear()

    raw = (message.text or "").strip()
    reason = "Blocked by administrator" if raw.lower() in ("skip", "-", "") else raw

    try:
        u = await user_service.set_blocked(
            message.from_user.id, target_id, is_blocked=True, reason=reason  # type: ignore[union-attr]
        )
    except PermissionDeniedError as exc:
        await message.answer(f"⛔ {esc(str(exc))}", parse_mode="HTML")
        return

    if u:
        await message.answer(
            f"🚫 User blocked.\n\n{_format_user_profile(u)}",
            parse_mode="HTML",
            reply_markup=user_admin_detail_kb(u, page),
        )


@router.callback_query(F.data.startswith("a:user_unblock:"))
async def cb_admin_user_unblock(
    callback: CallbackQuery,
    user_service: UserService,
) -> None:
    parts = callback.data.split(":")
    target_id = int(parts[2])
    page = int(parts[3]) if len(parts) > 3 else 0
    try:
        u = await user_service.set_blocked(callback.from_user.id, target_id, is_blocked=False)
    except PermissionDeniedError as exc:
        await callback.answer(f"⛔ {exc}", show_alert=True)
        return

    if u and callback.message is not None:
        await callback.message.edit_text(
            f"✅ User unblocked.\n\n{_format_user_profile(u)}",
            parse_mode="HTML",
            reply_markup=user_admin_detail_kb(u, page),
        )
    await callback.answer("User unblocked.")


@router.callback_query(F.data.startswith("a:user_tkts:"))
async def cb_admin_user_tickets(
    callback: CallbackQuery,
    user_service: UserService,
) -> None:
    parts = callback.data.split(":")
    target_id = int(parts[2])
    page = int(parts[3]) if len(parts) > 3 else 0
    try:
        tickets = await user_service.get_user_tickets(callback.from_user.id, target_id)
    except PermissionDeniedError:
        await callback.answer("⛔ Permission denied.", show_alert=True)
        return

    lines = [
        f"• <code>{esc(t['ticket_code'])}</code> — {status_badge(t['status'])} ({fmt_dt(t.get('created_at'))})"
        for t in tickets
    ]
    text = (
        f"🎫 <b>Ticket History for <code>{target_id}</code></b>\n"
        f"━━━━━━━━━━━━━━━━━━━━\n"
        + ("\n".join(lines) if lines else "No tickets found for this user.")
    )
    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="🔙 Back to Profile", callback_data=f"a:user_view:{target_id}:{page}")]
        ]
    )
    if callback.message is not None:
        await callback.message.edit_text(text, parse_mode="HTML", reply_markup=kb)
    await callback.answer()
