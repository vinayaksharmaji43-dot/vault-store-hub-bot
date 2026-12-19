"""Admin Bot & About Vault Settings handlers."""

from aiogram import F, Router
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, Message

from keyboards.admin_kb import admin_cancel_kb, settings_admin_kb
from services.admin_service import AdminService, PermissionDeniedError
from services.settings_service import SettingsService
from utils.formatting import esc

router = Router(name="admin_settings")


class SettingEditState(StatesGroup):
    waiting_value = State()


@router.callback_query(F.data == "a:settings")
async def cb_admin_settings(
    callback: CallbackQuery,
    state: FSMContext,
    admin_service: AdminService,
    settings_service: SettingsService,
) -> None:
    try:
        await admin_service.require_permission(callback.from_user.id, "manage_settings")
    except PermissionDeniedError:
        await callback.answer("⛔ Permission denied.", show_alert=True)
        return

    await state.clear()
    cfg = await settings_service.get_all()
    text = (
        "⚙️ <b>Bot & About Vault Settings</b>\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        f"<b>Welcome Title:</b> {esc(cfg.get('welcome_title', ''))}\n"
        f"<b>Official Channel:</b> {esc(cfg.get('official_channel', ''))}\n"
        f"<b>Owner Info:</b> {esc(cfg.get('owner_info', ''))}\n\n"
        "Select a field below to edit:"
    )
    if callback.message is not None:
        await callback.message.edit_text(
            text, parse_mode="HTML", reply_markup=settings_admin_kb(), disable_web_page_preview=True
        )
    await callback.answer()


@router.callback_query(F.data.startswith("a:set_edit:"))
async def cb_admin_setting_edit_prompt(
    callback: CallbackQuery,
    state: FSMContext,
    admin_service: AdminService,
    settings_service: SettingsService,
) -> None:
    try:
        await admin_service.require_permission(callback.from_user.id, "manage_settings")
    except PermissionDeniedError:
        await callback.answer("⛔ Permission denied.", show_alert=True)
        return

    key = callback.data.split(":")[2]
    current = await settings_service.get(key, "")
    await state.set_state(SettingEditState.waiting_value)
    await state.update_data(setting_key=key)

    if callback.message is not None:
        await callback.message.edit_text(
            f"✏️ <b>Edit <code>{esc(key)}</code></b>\n\n"
            f"<b>Current value:</b>\n{esc(current or 'Empty')}\n\n"
            "Send the new text:",
            parse_mode="HTML",
            reply_markup=admin_cancel_kb("a:settings"),
            disable_web_page_preview=True,
        )
    await callback.answer()


@router.message(SettingEditState.waiting_value, F.chat.type == "private")
async def msg_admin_setting_save(
    message: Message,
    state: FSMContext,
    settings_service: SettingsService,
) -> None:
    data = await state.get_data()
    key = data["setting_key"]
    value = (message.text or "").strip()
    if not value:
        await message.answer("Value cannot be empty.")
        return

    await state.clear()
    try:
        await settings_service.update_setting(message.from_user.id, key, value)  # type: ignore[union-attr]
    except PermissionDeniedError:
        await message.answer("⛔ Permission denied.")
        return

    await message.answer(
        f"✅ Updated <code>{esc(key)}</code>!",
        parse_mode="HTML",
        reply_markup=settings_admin_kb(),
    )
