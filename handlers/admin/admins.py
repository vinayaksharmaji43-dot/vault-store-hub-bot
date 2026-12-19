"""Owner-only Admin Management handlers (Add, Role, Permissions, Remove, Activity)."""

from typing import Dict

from aiogram import F, Router
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message

from keyboards.admin_kb import (
    admin_cancel_kb,
    admin_confirm_add_kb,
    admin_detail_kb,
    admin_list_kb,
    admin_perms_kb,
    admin_role_select_kb,
)
from services.admin_service import (
    ALL_PERMISSIONS,
    DEFAULT_ROLE_PERMISSIONS,
    PERMISSION_LABELS,
    AdminService,
    PermissionDeniedError,
)
from services.stats_service import StatsService
from utils.formatting import esc, fmt_dt, format_username, role_badge

router = Router(name="admin_admins")

EDITABLE_PERM_LABELS = {k: v for k, v in PERMISSION_LABELS.items() if k != "manage_admins"}


class AdminAddState(StatesGroup):
    waiting_user_id = State()
    selecting_role = State()
    toggling_perms = State()
    confirming = State()


class AdminEditPermsState(StatesGroup):
    toggling = State()


@router.callback_query(F.data == "a:admins")
async def cb_admins_list(
    callback: CallbackQuery,
    state: FSMContext,
    admin_service: AdminService,
) -> None:
    try:
        await admin_service.require_owner(callback.from_user.id)
    except PermissionDeniedError:
        await callback.answer("⛔ Owner only.", show_alert=True)
        return

    await state.clear()
    admins = await admin_service.list_admins()
    text = (
        "🛡️ <b>Administrator Management</b>\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        f"Total active administrators: <b>{len(admins)}</b>\n\n"
        "Select an administrator to manage or add a new one:"
    )
    if callback.message is not None:
        await callback.message.edit_text(
            text, parse_mode="HTML", reply_markup=admin_list_kb(admins)
        )
    await callback.answer()


@router.callback_query(F.data.startswith("a:adm_view:"))
async def cb_admin_view(
    callback: CallbackQuery,
    admin_service: AdminService,
) -> None:
    try:
        await admin_service.require_owner(callback.from_user.id)
    except PermissionDeniedError:
        await callback.answer("⛔ Owner only.", show_alert=True)
        return

    target_id = int(callback.data.split(":")[2])
    adm = await admin_service.get_admin_with_permissions(target_id)
    if not adm:
        await callback.answer("Administrator not found.", show_alert=True)
        return

    perms = adm.get("permissions", {})
    perm_lines = "\n".join(
        f"• {'✅' if perms.get(k) else '⬜'} {esc(label)}"
        for k, label in PERMISSION_LABELS.items()
    )
    text = (
        f"🛡️ <b>Administrator Profile</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━\n"
        f"<b>User ID:</b> <code>{adm['user_id']}</code>\n"
        f"<b>Name:</b> {esc(adm.get('first_name') or 'N/A')}\n"
        f"<b>Username:</b> {format_username(adm.get('username'))}\n"
        f"<b>Role:</b> {role_badge(adm['role'])}\n\n"
        f"<b>Permissions:</b>\n{perm_lines}"
    )
    if callback.message is not None:
        await callback.message.edit_text(
            text,
            parse_mode="HTML",
            reply_markup=admin_detail_kb(adm["user_id"], adm["role"]),
        )
    await callback.answer()


# ------------------------------------------------------------------
# Add Admin Flow (Owner Only: ID -> Role -> Permissions -> Confirm)
# ------------------------------------------------------------------
@router.callback_query(F.data == "a:adm_add")
async def cb_admin_add_start(
    callback: CallbackQuery,
    state: FSMContext,
    admin_service: AdminService,
) -> None:
    try:
        await admin_service.require_owner(callback.from_user.id)
    except PermissionDeniedError:
        await callback.answer("⛔ Owner only.", show_alert=True)
        return

    await state.set_state(AdminAddState.waiting_user_id)
    if callback.message is not None:
        await callback.message.edit_text(
            "➕ <b>Add Administrator (Step 1/4)</b>\n\n"
            "Enter the person's numeric <b>Telegram User ID</b>:",
            parse_mode="HTML",
            reply_markup=admin_cancel_kb("a:admins"),
        )
    await callback.answer()


@router.message(AdminAddState.waiting_user_id, F.chat.type == "private")
async def msg_admin_add_id(
    message: Message,
    state: FSMContext,
    admin_service: AdminService,
) -> None:
    try:
        await admin_service.require_owner(message.from_user.id)  # type: ignore[union-attr]
    except PermissionDeniedError:
        await message.answer("⛔ Owner only.")
        return

    raw = (message.text or "").strip()
    if not raw.isdigit():
        await message.answer("Please enter a valid numeric Telegram User ID.")
        return
    target_id = int(raw)
    if target_id == admin_service.owner_id:
        await message.answer("The Owner already has full control and cannot be re-added.")
        return

    await state.update_data(target_user_id=target_id)
    await state.set_state(AdminAddState.selecting_role)
    await message.answer(
        f"➕ <b>Add Administrator (Step 2/4)</b>\n\n"
        f"Target User ID: <code>{target_id}</code>\nSelect an admin role:",
        parse_mode="HTML",
        reply_markup=admin_role_select_kb("a:adm_add_role"),
    )


@router.callback_query(AdminAddState.selecting_role, F.data.startswith("a:adm_add_role:"))
async def cb_admin_add_role(callback: CallbackQuery, state: FSMContext) -> None:
    role = callback.data.split(":")[2]
    perms = dict(DEFAULT_ROLE_PERMISSIONS.get(role, {}))
    await state.update_data(role=role, perms=perms)
    await state.set_state(AdminAddState.toggling_perms)

    if callback.message is not None:
        await callback.message.edit_text(
            f"➕ <b>Add Administrator (Step 3/4)</b>\n\n"
            f"Role: {role_badge(role)}\n"
            "Toggle permissions below, then tap <b>Save / Continue</b>:",
            parse_mode="HTML",
            reply_markup=admin_perms_kb(
                perms=perms,
                perm_labels=EDITABLE_PERM_LABELS,
                toggle_prefix="a:adm_add_ptog",
                done_cb="a:adm_add_review",
            ),
        )
    await callback.answer()


@router.callback_query(AdminAddState.toggling_perms, F.data.startswith("a:adm_add_ptog:"))
async def cb_admin_add_toggle_perm(callback: CallbackQuery, state: FSMContext) -> None:
    perm_key = callback.data.split(":")[2]
    data = await state.get_data()
    perms: Dict[str, bool] = dict(data.get("perms", {}))
    perms[perm_key] = not bool(perms.get(perm_key, False))
    await state.update_data(perms=perms)

    if callback.message is not None:
        await callback.message.edit_reply_markup(
            reply_markup=admin_perms_kb(
                perms=perms,
                perm_labels=EDITABLE_PERM_LABELS,
                toggle_prefix="a:adm_add_ptog",
                done_cb="a:adm_add_review",
            )
        )
    await callback.answer()


@router.callback_query(AdminAddState.toggling_perms, F.data == "a:adm_add_review")
async def cb_admin_add_review(callback: CallbackQuery, state: FSMContext) -> None:
    data = await state.get_data()
    target_id = data["target_user_id"]
    role = data["role"]
    perms = data["perms"]
    await state.set_state(AdminAddState.confirming)

    enabled = [EDITABLE_PERM_LABELS[k] for k, v in perms.items() if v and k in EDITABLE_PERM_LABELS]
    perm_summary = "\n".join(f"• ✅ {esc(p)}" for p in enabled) if enabled else "• None"

    if callback.message is not None:
        await callback.message.edit_text(
            "➕ <b>Confirm New Administrator (Step 4/4)</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            f"<b>User ID:</b> <code>{target_id}</code>\n"
            f"<b>Role:</b> {role_badge(role)}\n\n"
            f"<b>Assigned Permissions:</b>\n{perm_summary}",
            parse_mode="HTML",
            reply_markup=admin_confirm_add_kb(),
        )
    await callback.answer()


@router.callback_query(AdminAddState.confirming, F.data == "a:adm_add_confirm")
async def cb_admin_add_confirm(
    callback: CallbackQuery,
    state: FSMContext,
    admin_service: AdminService,
) -> None:
    data = await state.get_data()
    await state.clear()
    try:
        await admin_service.add_or_update_admin(
            actor_id=callback.from_user.id,
            target_user_id=data["target_user_id"],
            role=data["role"],
            permissions=data["perms"],
        )
    except PermissionDeniedError:
        await callback.answer("⛔ Owner only.", show_alert=True)
        return

    admins = await admin_service.list_admins()
    if callback.message is not None:
        await callback.message.edit_text(
            f"✅ Administrator <code>{data['target_user_id']}</code> added!",
            parse_mode="HTML",
            reply_markup=admin_list_kb(admins),
        )
    await callback.answer("Admin added.")


# ------------------------------------------------------------------
# Change Role / Edit Permissions / Remove / Activity
# ------------------------------------------------------------------
@router.callback_query(F.data.startswith("a:adm_role:"))
async def cb_admin_change_role_menu(
    callback: CallbackQuery,
    admin_service: AdminService,
) -> None:
    try:
        await admin_service.require_owner(callback.from_user.id)
    except PermissionDeniedError:
        await callback.answer("⛔ Owner only.", show_alert=True)
        return

    target_id = int(callback.data.split(":")[2])
    if target_id == admin_service.owner_id:
        await callback.answer("⛔ Cannot change Owner role.", show_alert=True)
        return

    if callback.message is not None:
        await callback.message.edit_text(
            f"🔄 Select new role for <code>{target_id}</code>:",
            parse_mode="HTML",
            reply_markup=admin_role_select_kb(f"a:adm_setrole:{target_id}"),
        )
    await callback.answer()


@router.callback_query(F.data.startswith("a:adm_setrole:"))
async def cb_admin_set_role(
    callback: CallbackQuery,
    admin_service: AdminService,
) -> None:
    parts = callback.data.split(":")  # a:adm_setrole:<target_id>:<role>
    target_id = int(parts[2])
    new_role = parts[3]
    try:
        await admin_service.change_role(callback.from_user.id, target_id, new_role)
    except PermissionDeniedError as exc:
        await callback.answer(f"⛔ {exc}", show_alert=True)
        return

    adm = await admin_service.get_admin_with_permissions(target_id)
    if adm and callback.message is not None:
        await callback.message.edit_text(
            f"✅ Role updated to {role_badge(new_role)} for <code>{target_id}</code>.",
            parse_mode="HTML",
            reply_markup=admin_detail_kb(target_id, adm["role"]),
        )
    await callback.answer("Role updated.")


@router.callback_query(F.data.startswith("a:adm_perms:"))
async def cb_admin_edit_perms(
    callback: CallbackQuery,
    state: FSMContext,
    admin_service: AdminService,
) -> None:
    try:
        await admin_service.require_owner(callback.from_user.id)
    except PermissionDeniedError:
        await callback.answer("⛔ Owner only.", show_alert=True)
        return

    target_id = int(callback.data.split(":")[2])
    if target_id == admin_service.owner_id:
        await callback.answer("⛔ Cannot modify Owner permissions.", show_alert=True)
        return

    adm = await admin_service.get_admin_with_permissions(target_id)
    if not adm:
        await callback.answer("Admin not found.", show_alert=True)
        return

    perms = dict(adm.get("permissions", {}))
    await state.set_state(AdminEditPermsState.toggling)
    await state.update_data(target_user_id=target_id, perms=perms)

    if callback.message is not None:
        await callback.message.edit_text(
            f"🔑 <b>Edit Permissions for <code>{target_id}</code></b>",
            parse_mode="HTML",
            reply_markup=admin_perms_kb(
                perms=perms,
                perm_labels=EDITABLE_PERM_LABELS,
                toggle_prefix="a:adm_eptog",
                done_cb="a:adm_epsave",
                cancel_cb=f"a:adm_view:{target_id}",
            ),
        )
    await callback.answer()


@router.callback_query(AdminEditPermsState.toggling, F.data.startswith("a:adm_eptog:"))
async def cb_admin_edit_perm_toggle(callback: CallbackQuery, state: FSMContext) -> None:
    perm_key = callback.data.split(":")[2]
    data = await state.get_data()
    perms: Dict[str, bool] = dict(data.get("perms", {}))
    perms[perm_key] = not bool(perms.get(perm_key, False))
    await state.update_data(perms=perms)

    if callback.message is not None:
        await callback.message.edit_reply_markup(
            reply_markup=admin_perms_kb(
                perms=perms,
                perm_labels=EDITABLE_PERM_LABELS,
                toggle_prefix="a:adm_eptog",
                done_cb="a:adm_epsave",
                cancel_cb=f"a:adm_view:{data['target_user_id']}",
            )
        )
    await callback.answer()


@router.callback_query(AdminEditPermsState.toggling, F.data == "a:adm_epsave")
async def cb_admin_edit_perms_save(
    callback: CallbackQuery,
    state: FSMContext,
    admin_service: AdminService,
) -> None:
    data = await state.get_data()
    target_id = data["target_user_id"]
    perms = data["perms"]
    await state.clear()
    try:
        await admin_service.update_permissions(callback.from_user.id, target_id, perms)
    except PermissionDeniedError as exc:
        await callback.answer(f"⛔ {exc}", show_alert=True)
        return

    adm = await admin_service.get_admin_with_permissions(target_id)
    if adm and callback.message is not None:
        await callback.message.edit_text(
            f"✅ Permissions saved for <code>{target_id}</code>.",
            parse_mode="HTML",
            reply_markup=admin_detail_kb(target_id, adm["role"]),
        )
    await callback.answer("Permissions saved.")


@router.callback_query(F.data.startswith("a:adm_del_cfm:"))
async def cb_admin_delete_confirm(
    callback: CallbackQuery,
    admin_service: AdminService,
) -> None:
    try:
        await admin_service.require_owner(callback.from_user.id)
    except PermissionDeniedError:
        await callback.answer("⛔ Owner only.", show_alert=True)
        return

    target_id = int(callback.data.split(":")[2])
    if target_id == admin_service.owner_id:
        await callback.answer("⛔ Never allow removing the Owner.", show_alert=True)
        return

    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="🗑️ Yes, Remove Admin",
                    callback_data=f"a:adm_del:{target_id}",
                )
            ],
            [InlineKeyboardButton(text="❌ Cancel", callback_data=f"a:adm_view:{target_id}")],
        ]
    )
    if callback.message is not None:
        await callback.message.edit_text(
            f"⚠️ Remove administrator <code>{target_id}</code>?",
            parse_mode="HTML",
            reply_markup=kb,
        )
    await callback.answer()


@router.callback_query(F.data.startswith("a:adm_del:"))
async def cb_admin_delete(
    callback: CallbackQuery,
    admin_service: AdminService,
) -> None:
    target_id = int(callback.data.split(":")[2])
    try:
        await admin_service.remove_admin(callback.from_user.id, target_id)
    except PermissionDeniedError as exc:
        await callback.answer(f"⛔ {exc}", show_alert=True)
        return

    admins = await admin_service.list_admins()
    if callback.message is not None:
        await callback.message.edit_text(
            f"🗑️ Administrator <code>{target_id}</code> removed.",
            parse_mode="HTML",
            reply_markup=admin_list_kb(admins),
        )
    await callback.answer("Admin removed.")


@router.callback_query(F.data.startswith("a:adm_act:"))
async def cb_admin_activity(
    callback: CallbackQuery,
    admin_service: AdminService,
    stats_service: StatsService,
) -> None:
    try:
        await admin_service.require_owner(callback.from_user.id)
    except PermissionDeniedError:
        await callback.answer("⛔ Owner only.", show_alert=True)
        return

    parts = callback.data.split(":")
    target_id = int(parts[2])
    page = int(parts[3]) if len(parts) > 3 else 0

    logs = await stats_service.list_logs(
        actor_id=callback.from_user.id, target_admin_id=target_id, page=page, per_page=10
    )
    lines = [
        f"• <code>{fmt_dt(l.get('created_at'))}</code> — <b>{esc(l['action'])}</b>"
        for l in logs
    ]
    text = (
        f"📜 <b>Activity for Admin <code>{target_id}</code></b>\n"
        f"━━━━━━━━━━━━━━━━━━━━\n"
        + ("\n".join(lines) if lines else "No recorded activity yet.")
    )
    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="🔙 Back", callback_data=f"a:adm_view:{target_id}")]
        ]
    )
    if callback.message is not None:
        await callback.message.edit_text(text, parse_mode="HTML", reply_markup=kb)
    await callback.answer()
