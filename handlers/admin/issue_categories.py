"""Admin Issue Categories management (Add, Edit, Enable/Disable, Delete)."""

from typing import Any, Dict, List

from aiogram import F, Router
from aiogram.exceptions import TelegramBadRequest
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message

from keyboards.admin_kb import admin_cancel_kb
from services.admin_service import AdminService, PermissionDeniedError
from services.issue_category_service import IssueCategoryService
from utils.formatting import esc, truncate

router = Router(name="admin_issue_categories")


class IssueCategoryAddState(StatesGroup):
    waiting_name = State()
    waiting_icon = State()


class IssueCategoryEditState(StatesGroup):
    waiting_value = State()


def _list_kb(categories: List[Dict[str, Any]]) -> InlineKeyboardMarkup:
    rows: List[List[InlineKeyboardButton]] = [
        [InlineKeyboardButton(text="➕ Add Issue Category", callback_data="a:icat_add")]
    ]
    for c in categories:
        state_icon = "✅" if c.get("is_active", True) else "⛔"
        rows.append(
            [
                InlineKeyboardButton(
                    text=f"{state_icon} {c.get('icon', '🛠️')} {truncate(c['name'], 30)}",
                    callback_data=f"a:icat_view:{c['id']}",
                )
            ]
        )
    rows.append([InlineKeyboardButton(text="🔙 Admin Panel", callback_data="a:home")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def _detail_kb(cat: Dict[str, Any]) -> InlineKeyboardMarkup:
    cid = cat["id"]
    toggle_label = "⛔ Disable" if cat.get("is_active", True) else "✅ Enable"
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text=toggle_label, callback_data=f"a:icat_toggle:{cid}"),
                InlineKeyboardButton(text="🗑️ Delete", callback_data=f"a:icat_del:{cid}"),
            ],
            [
                InlineKeyboardButton(text="✏️ Edit Name", callback_data=f"a:icat_edit:{cid}:name"),
                InlineKeyboardButton(text="🎨 Edit Icon", callback_data=f"a:icat_edit:{cid}:icon"),
            ],
            [InlineKeyboardButton(text="🔙 Issue Categories", callback_data="a:icat:0")],
        ]
    )


def _format_cat(cat: Dict[str, Any]) -> str:
    status = "✅ Active" if cat.get("is_active", True) else "⛔ Disabled"
    return (
        f"🏷️ <b>Issue Category</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━\n"
        f"<b>Name:</b> {esc(cat['name'])}\n"
        f"<b>Icon:</b> {esc(cat.get('icon', '🛠️'))}\n"
        f"<b>Slug:</b> <code>{esc(cat['slug'])}</code>\n"
        f"<b>Status:</b> {status}"
    )


@router.callback_query(F.data.startswith("a:icat:"))
async def cb_issue_categories_list(
    callback: CallbackQuery,
    state: FSMContext,
    admin_service: AdminService,
    issue_category_service: IssueCategoryService,
) -> None:
    try:
        await admin_service.require_permission(callback.from_user.id, "manage_tickets")
    except PermissionDeniedError:
        await callback.answer("⛔ Permission denied.", show_alert=True)
        return

    await state.clear()
    cats = await issue_category_service.list_categories(active_only=False)
    text = (
        "🏷️ <b>Issue Categories Management</b>\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        f"Total categories: <b>{len(cats)}</b>\n"
        "Customers see active categories when raising a ticket:"
    )
    if callback.message is not None:
        try:
            await callback.message.edit_text(text, parse_mode="HTML", reply_markup=_list_kb(cats))
        except TelegramBadRequest:
            await callback.message.answer(text, parse_mode="HTML", reply_markup=_list_kb(cats))
    await callback.answer()


@router.callback_query(F.data.startswith("a:icat_view:"))
async def cb_issue_category_view(
    callback: CallbackQuery,
    admin_service: AdminService,
    issue_category_service: IssueCategoryService,
) -> None:
    try:
        await admin_service.require_permission(callback.from_user.id, "manage_tickets")
    except PermissionDeniedError:
        await callback.answer("⛔ Permission denied.", show_alert=True)
        return

    cid = int(callback.data.split(":")[2])
    cat = await issue_category_service.get_category(cid)
    if not cat:
        await callback.answer("Category not found.", show_alert=True)
        return
    if callback.message is not None:
        await callback.message.edit_text(
            _format_cat(cat), parse_mode="HTML", reply_markup=_detail_kb(cat)
        )
    await callback.answer()


@router.callback_query(F.data.startswith("a:icat_toggle:"))
async def cb_issue_category_toggle(
    callback: CallbackQuery,
    issue_category_service: IssueCategoryService,
) -> None:
    cid = int(callback.data.split(":")[2])
    try:
        cat = await issue_category_service.toggle_category(callback.from_user.id, cid)
    except PermissionDeniedError:
        await callback.answer("⛔ Permission denied.", show_alert=True)
        return
    if not cat:
        await callback.answer("Category not found.", show_alert=True)
        return
    if callback.message is not None:
        await callback.message.edit_text(
            _format_cat(cat), parse_mode="HTML", reply_markup=_detail_kb(cat)
        )
    await callback.answer("Status updated.")


@router.callback_query(F.data.startswith("a:icat_del:"))
async def cb_issue_category_delete(
    callback: CallbackQuery,
    issue_category_service: IssueCategoryService,
) -> None:
    cid = int(callback.data.split(":")[2])
    try:
        await issue_category_service.delete_category(callback.from_user.id, cid)
    except PermissionDeniedError:
        await callback.answer("⛔ Permission denied.", show_alert=True)
        return
    cats = await issue_category_service.list_categories(active_only=False)
    if callback.message is not None:
        await callback.message.edit_text(
            "🗑️ Category deleted.", parse_mode="HTML", reply_markup=_list_kb(cats)
        )
    await callback.answer("Deleted.")


@router.callback_query(F.data == "a:icat_add")
async def cb_issue_category_add_start(
    callback: CallbackQuery,
    state: FSMContext,
    admin_service: AdminService,
) -> None:
    try:
        await admin_service.require_permission(callback.from_user.id, "manage_tickets")
    except PermissionDeniedError:
        await callback.answer("⛔ Permission denied.", show_alert=True)
        return

    await state.set_state(IssueCategoryAddState.waiting_name)
    if callback.message is not None:
        await callback.message.edit_text(
            "➕ <b>Add Issue Category</b>\n\nSend the <b>Category Name</b> (e.g. <code>Refund Issue</code>):",
            parse_mode="HTML",
            reply_markup=admin_cancel_kb("a:icat:0"),
        )
    await callback.answer()


@router.message(IssueCategoryAddState.waiting_name, F.chat.type == "private")
async def msg_issue_category_add_name(message: Message, state: FSMContext) -> None:
    name = (message.text or "").strip()
    if not name:
        await message.answer("Please enter a valid category name.")
        return
    await state.update_data(name=name)
    await state.set_state(IssueCategoryAddState.waiting_icon)
    await message.answer(
        "🎨 Send an <b>Emoji Icon</b> for this category (or send <code>skip</code> for 🛠️):",
        parse_mode="HTML",
        reply_markup=admin_cancel_kb("a:icat:0"),
    )


@router.message(IssueCategoryAddState.waiting_icon, F.chat.type == "private")
async def msg_issue_category_add_icon(
    message: Message,
    state: FSMContext,
    issue_category_service: IssueCategoryService,
) -> None:
    raw = (message.text or "").strip()
    icon = "🛠️" if not raw or raw.lower() == "skip" else raw[:4]
    data = await state.get_data()
    await state.clear()

    try:
        cat = await issue_category_service.create_category(
            actor_id=message.from_user.id,  # type: ignore[union-attr]
            name=data["name"],
            icon=icon,
        )
    except PermissionDeniedError:
        await message.answer("⛔ Permission denied.")
        return

    await message.answer(
        f"✅ <b>Issue Category Created!</b>\n\n{_format_cat(cat)}",
        parse_mode="HTML",
        reply_markup=_detail_kb(cat),
    )


@router.callback_query(F.data.startswith("a:icat_edit:"))
async def cb_issue_category_edit_prompt(
    callback: CallbackQuery,
    state: FSMContext,
    admin_service: AdminService,
) -> None:
    try:
        await admin_service.require_permission(callback.from_user.id, "manage_tickets")
    except PermissionDeniedError:
        await callback.answer("⛔ Permission denied.", show_alert=True)
        return

    parts = callback.data.split(":")  # a:icat_edit:<id>:<field>
    cid = int(parts[2])
    field = parts[3]
    await state.set_state(IssueCategoryEditState.waiting_value)
    await state.update_data(category_id=cid, field=field)
    if callback.message is not None:
        await callback.message.edit_text(
            f"✏️ Send the new <b>{esc(field)}</b>:",
            parse_mode="HTML",
            reply_markup=admin_cancel_kb(f"a:icat_view:{cid}"),
        )
    await callback.answer()


@router.message(IssueCategoryEditState.waiting_value, F.chat.type == "private")
async def msg_issue_category_edit_save(
    message: Message,
    state: FSMContext,
    issue_category_service: IssueCategoryService,
) -> None:
    val = (message.text or "").strip()
    if not val:
        await message.answer("Value cannot be empty.")
        return
    data = await state.get_data()
    cid = data["category_id"]
    field = data["field"]
    await state.clear()

    if field == "icon":
        val = val[:4]

    try:
        cat = await issue_category_service.update_category(
            message.from_user.id, cid, {field: val}  # type: ignore[union-attr]
        )
    except PermissionDeniedError:
        await message.answer("⛔ Permission denied.")
        return

    if not cat:
        await message.answer("Category not found.")
        return
    await message.answer(
        f"✅ Updated!\n\n{_format_cat(cat)}",
        parse_mode="HTML",
        reply_markup=_detail_kb(cat),
    )
