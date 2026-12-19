"""Admin panel entry (/admin) and home dashboard."""

from typing import Any, Dict, Optional

from aiogram import F, Router
from aiogram.exceptions import TelegramBadRequest
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from keyboards.admin_kb import admin_home_kb
from utils.formatting import esc, role_badge

router = Router(name="admin_panel")


def _panel_text(admin_record: Dict[str, Any], is_owner: bool) -> str:
    role = "owner" if is_owner else admin_record["role"]
    name = admin_record.get("first_name") or "Administrator"
    return (
        "🛡️ <b>VAULT STORE — Admin Control Panel</b>\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        f"<b>Operator:</b> {esc(name)}\n"
        f"<b>Role:</b> {role_badge(role)}\n\n"
        "Select a management module below:"
    )


@router.message(Command("admin"), F.chat.type == "private")
async def cmd_admin(
    message: Message,
    state: FSMContext,
    is_admin: bool,
    is_owner: bool,
    admin_record: Optional[Dict[str, Any]],
) -> None:
    if not is_admin or admin_record is None:
        await message.answer("⛔ Unauthorized. This command is restricted to administrators.")
        return

    await state.clear()
    perms = admin_record.get("permissions", {})
    await message.answer(
        _panel_text(admin_record, is_owner),
        parse_mode="HTML",
        reply_markup=admin_home_kb(perms, is_owner),
    )


@router.callback_query(F.data == "a:home")
async def cb_admin_home(
    callback: CallbackQuery,
    state: FSMContext,
    is_admin: bool,
    is_owner: bool,
    admin_record: Optional[Dict[str, Any]],
) -> None:
    if not is_admin or admin_record is None:
        await callback.answer("⛔ Unauthorized.", show_alert=True)
        return

    await state.clear()
    perms = admin_record.get("permissions", {})
    if callback.message is not None:
        try:
            await callback.message.edit_text(
                _panel_text(admin_record, is_owner),
                parse_mode="HTML",
                reply_markup=admin_home_kb(perms, is_owner),
            )
        except TelegramBadRequest:
            await callback.message.answer(
                _panel_text(admin_record, is_owner),
                parse_mode="HTML",
                reply_markup=admin_home_kb(perms, is_owner),
            )
    await callback.answer()
