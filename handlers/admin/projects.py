"""Admin project directory management handlers (Add, Edit, Toggle, Delete)."""

import json
import math
from typing import Any, Dict, List

from aiogram import Bot, F, Router
from aiogram.exceptions import TelegramBadRequest
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message

from keyboards.admin_kb import admin_cancel_kb, project_admin_detail_kb, projects_admin_list_kb
from services.admin_service import AdminService, PermissionDeniedError
from services.project_service import ProjectService
from services.storage_service import SupabaseStorageService
from utils.formatting import esc

router = Router(name="admin_projects")


class ProjectAddState(StatesGroup):
    category = State()
    name = State()
    short_desc = State()
    detailed_info = State()
    features = State()
    image = State()
    bot_url = State()
    website_url = State()
    custom_links = State()


class ProjectEditState(StatesGroup):
    waiting_value = State()


def _parse_features(text: str) -> List[str]:
    if text.strip().lower() in ("skip", "-", "none"):
        return []
    return [line.strip("•- \t") for line in text.splitlines() if line.strip()]


def _parse_custom_links(text: str) -> List[Dict[str, str]]:
    if text.strip().lower() in ("skip", "-", "none"):
        return []
    links: List[Dict[str, str]] = []
    for line in text.splitlines():
        if "|" in line:
            label, url = [p.strip() for p in line.split("|", 1)]
            if label and url.startswith(("http://", "https://", "tg://")):
                links.append({"label": label, "url": url})
    return links


def _format_admin_project(proj: Dict[str, Any]) -> str:
    state = "✅ Enabled" if proj.get("is_enabled") else "⛔ Disabled"
    feats = ", ".join(proj.get("features") or []) or "None"
    links = proj.get("custom_links") or []
    return (
        f"📦 <b>{esc(proj['name'])}</b> (#{proj['id']})\n"
        f"━━━━━━━━━━━━━━━━━━━━\n"
        f"<b>Status:</b> {state}\n"
        f"<b>Category:</b> {esc(proj.get('category_icon', ''))} {esc(proj.get('category_name', ''))}\n"
        f"<b>Short Desc:</b> {esc(proj['short_desc'])}\n"
        f"<b>Details:</b> {esc(proj.get('detailed_info') or 'N/A')}\n"
        f"<b>Features:</b> {esc(feats)}\n"
        f"<b>Bot URL:</b> {esc(proj.get('bot_url') or 'None')}\n"
        f"<b>Website URL:</b> {esc(proj.get('website_url') or 'None')}\n"
        f"<b>Custom Links:</b> {len(links)} link(s)\n"
        f"<b>Image:</b> {'Set' if (proj.get('image_file_id') or proj.get('image_url')) else 'None'}"
    )


@router.callback_query(F.data.startswith("a:proj:"))
async def cb_admin_projects_list(
    callback: CallbackQuery,
    state: FSMContext,
    admin_service: AdminService,
    project_service: ProjectService,
) -> None:
    try:
        await admin_service.require_permission(callback.from_user.id, "manage_projects")
    except PermissionDeniedError:
        await callback.answer("⛔ Permission denied.", show_alert=True)
        return

    await state.clear()
    page = int(callback.data.split(":")[2])
    per_page = 8
    items, total = await project_service.list_projects(enabled_only=False, page=page, per_page=per_page)
    total_pages = max(1, math.ceil(total / per_page))

    text = (
        "📦 <b>Project Directory Management</b>\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        f"Total projects: <b>{total}</b> (Page {page + 1}/{total_pages})"
    )
    if callback.message is not None:
        try:
            await callback.message.edit_text(
                text, parse_mode="HTML", reply_markup=projects_admin_list_kb(items, page, total_pages)
            )
        except TelegramBadRequest:
            await callback.message.answer(
                text, parse_mode="HTML", reply_markup=projects_admin_list_kb(items, page, total_pages)
            )
    await callback.answer()


@router.callback_query(F.data.startswith("a:proj_view:"))
async def cb_admin_project_view(
    callback: CallbackQuery,
    admin_service: AdminService,
    project_service: ProjectService,
) -> None:
    try:
        await admin_service.require_permission(callback.from_user.id, "manage_projects")
    except PermissionDeniedError:
        await callback.answer("⛔ Permission denied.", show_alert=True)
        return

    parts = callback.data.split(":")
    project_id = int(parts[2])
    page = int(parts[3]) if len(parts) > 3 else 0
    proj = await project_service.get_project(project_id)
    if not proj:
        await callback.answer("Project not found.", show_alert=True)
        return

    if callback.message is not None:
        await callback.message.edit_text(
            _format_admin_project(proj),
            parse_mode="HTML",
            reply_markup=project_admin_detail_kb(proj, page),
            disable_web_page_preview=True,
        )
    await callback.answer()


@router.callback_query(F.data.startswith("a:proj_toggle:"))
async def cb_admin_project_toggle(
    callback: CallbackQuery,
    project_service: ProjectService,
) -> None:
    parts = callback.data.split(":")
    project_id = int(parts[2])
    page = int(parts[3]) if len(parts) > 3 else 0
    try:
        updated = await project_service.toggle_project(callback.from_user.id, project_id)
    except PermissionDeniedError:
        await callback.answer("⛔ Permission denied.", show_alert=True)
        return
    if not updated:
        await callback.answer("Project not found.", show_alert=True)
        return

    full_proj = await project_service.get_project(project_id)
    if full_proj and callback.message is not None:
        await callback.message.edit_text(
            _format_admin_project(full_proj),
            parse_mode="HTML",
            reply_markup=project_admin_detail_kb(full_proj, page),
            disable_web_page_preview=True,
        )
    await callback.answer("Project status updated.")


@router.callback_query(F.data.startswith("a:proj_del_cfm:"))
async def cb_admin_project_delete_confirm(
    callback: CallbackQuery,
    admin_service: AdminService,
) -> None:
    try:
        await admin_service.require_permission(callback.from_user.id, "manage_projects")
    except PermissionDeniedError:
        await callback.answer("⛔ Permission denied.", show_alert=True)
        return
    parts = callback.data.split(":")
    project_id = int(parts[2])
    page = int(parts[3]) if len(parts) > 3 else 0
    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="🗑️ Yes, Delete Permanently",
                    callback_data=f"a:proj_del:{project_id}:{page}",
                )
            ],
            [InlineKeyboardButton(text="❌ Cancel", callback_data=f"a:proj_view:{project_id}:{page}")],
        ]
    )
    if callback.message is not None:
        await callback.message.edit_text(
            "⚠️ <b>Confirm Project Deletion</b>\n\nAre you sure you want to delete this project?",
            parse_mode="HTML",
            reply_markup=kb,
        )
    await callback.answer()


@router.callback_query(F.data.startswith("a:proj_del:"))
async def cb_admin_project_delete(
    callback: CallbackQuery,
    project_service: ProjectService,
) -> None:
    parts = callback.data.split(":")
    project_id = int(parts[2])
    page = int(parts[3]) if len(parts) > 3 else 0
    try:
        await project_service.delete_project(callback.from_user.id, project_id)
    except PermissionDeniedError:
        await callback.answer("⛔ Permission denied.", show_alert=True)
        return

    items, total = await project_service.list_projects(enabled_only=False, page=page, per_page=8)
    total_pages = max(1, math.ceil(total / 8))
    if callback.message is not None:
        await callback.message.edit_text(
            f"🗑️ Project deleted.\n\nTotal projects: <b>{total}</b>",
            parse_mode="HTML",
            reply_markup=projects_admin_list_kb(items, page, total_pages),
        )
    await callback.answer("Deleted.")


# ------------------------------------------------------------------
# Add Project Wizard
# ------------------------------------------------------------------
@router.callback_query(F.data == "a:proj_add")
async def cb_proj_add_start(
    callback: CallbackQuery,
    state: FSMContext,
    admin_service: AdminService,
    project_service: ProjectService,
) -> None:
    try:
        await admin_service.require_permission(callback.from_user.id, "manage_projects")
    except PermissionDeniedError:
        await callback.answer("⛔ Permission denied.", show_alert=True)
        return

    cats = await project_service.list_categories()
    rows = [
        [
            InlineKeyboardButton(
                text=f"{c.get('icon', '📁')} {c['name']}",
                callback_data=f"a:proj_add_cat:{c['id']}",
            )
        ]
        for c in cats
    ]
    rows.append([InlineKeyboardButton(text="❌ Cancel", callback_data="a:proj:0")])
    await state.set_state(ProjectAddState.category)
    if callback.message is not None:
        await callback.message.edit_text(
            "➕ <b>Add New Project (Step 1/8)</b>\n\nSelect a category:",
            parse_mode="HTML",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=rows),
        )
    await callback.answer()


@router.callback_query(ProjectAddState.category, F.data.startswith("a:proj_add_cat:"))
async def cb_proj_add_cat(callback: CallbackQuery, state: FSMContext) -> None:
    cat_id = int(callback.data.split(":")[2])
    await state.update_data(category_id=cat_id)
    await state.set_state(ProjectAddState.name)
    if callback.message is not None:
        await callback.message.edit_text(
            "➕ <b>Add Project (Step 2/8)</b>\n\nSend the <b>Project Name</b>:",
            parse_mode="HTML",
            reply_markup=admin_cancel_kb("a:proj:0"),
        )
    await callback.answer()


@router.message(ProjectAddState.name, F.chat.type == "private")
async def msg_proj_add_name(message: Message, state: FSMContext) -> None:
    name = (message.text or "").strip()
    if not name:
        await message.answer("Please enter a valid project name.")
        return
    await state.update_data(name=name)
    await state.set_state(ProjectAddState.short_desc)
    await message.answer(
        "➕ <b>Add Project (Step 3/8)</b>\n\nSend a <b>Short Description</b>:",
        parse_mode="HTML",
        reply_markup=admin_cancel_kb("a:proj:0"),
    )


@router.message(ProjectAddState.short_desc, F.chat.type == "private")
async def msg_proj_add_short(message: Message, state: FSMContext) -> None:
    short_desc = (message.text or "").strip()
    if not short_desc:
        await message.answer("Please enter a short description.")
        return
    await state.update_data(short_desc=short_desc)
    await state.set_state(ProjectAddState.detailed_info)
    await message.answer(
        "➕ <b>Add Project (Step 4/8)</b>\n\nSend <b>Detailed Information</b> (or send <code>skip</code>):",
        parse_mode="HTML",
        reply_markup=admin_cancel_kb("a:proj:0"),
    )


@router.message(ProjectAddState.detailed_info, F.chat.type == "private")
async def msg_proj_add_details(message: Message, state: FSMContext) -> None:
    raw = (message.text or "").strip()
    details = "" if raw.lower() in ("skip", "-") else raw
    await state.update_data(detailed_info=details)
    await state.set_state(ProjectAddState.features)
    await message.answer(
        "➕ <b>Add Project (Step 5/8)</b>\n\nSend <b>Features</b> (one per line), or <code>skip</code>:",
        parse_mode="HTML",
        reply_markup=admin_cancel_kb("a:proj:0"),
    )


@router.message(ProjectAddState.features, F.chat.type == "private")
async def msg_proj_add_features(message: Message, state: FSMContext) -> None:
    feats = _parse_features(message.text or "")
    await state.update_data(features=feats)
    await state.set_state(ProjectAddState.image)
    await message.answer(
        "➕ <b>Add Project (Step 6/8)</b>\n\nSend a <b>Logo/Image</b> photo, image URL, or <code>skip</code>:",
        parse_mode="HTML",
        reply_markup=admin_cancel_kb("a:proj:0"),
    )


@router.message(ProjectAddState.image, F.chat.type == "private")
async def msg_proj_add_image(
    message: Message,
    state: FSMContext,
    bot: Bot,
    storage_service: SupabaseStorageService,
) -> None:
    image_file_id = None
    image_url = None
    if message.photo:
        image_file_id = message.photo[-1].file_id
        if storage_service.is_configured:
            image_url = await storage_service.upload_telegram_file(
                bot, image_file_id, folder="projects", filename="logo.jpg", content_type="image/jpeg"
            )
    elif message.text and message.text.strip().startswith(("http://", "https://")):
        image_url = message.text.strip()
    await state.update_data(image_file_id=image_file_id, image_url=image_url)
    await state.set_state(ProjectAddState.bot_url)
    await message.answer(
        "➕ <b>Add Project (Step 7/8)</b>\n\nSend the <b>Open Bot URL</b> (e.g. https://t.me/YourBot) or <code>skip</code>:",
        parse_mode="HTML",
        reply_markup=admin_cancel_kb("a:proj:0"),
    )


@router.message(ProjectAddState.bot_url, F.chat.type == "private")
async def msg_proj_add_bot_url(message: Message, state: FSMContext) -> None:
    raw = (message.text or "").strip()
    bot_url = raw if raw.startswith(("http://", "https://", "tg://")) else None
    await state.update_data(bot_url=bot_url)
    await state.set_state(ProjectAddState.website_url)
    await message.answer(
        "➕ <b>Add Project (Step 8/8)</b>\n\nSend the <b>Visit Website URL</b> (https://...) or <code>skip</code>:",
        parse_mode="HTML",
        reply_markup=admin_cancel_kb("a:proj:0"),
    )


@router.message(ProjectAddState.website_url, F.chat.type == "private")
async def msg_proj_add_web_url(message: Message, state: FSMContext) -> None:
    raw = (message.text or "").strip()
    website_url = raw if raw.startswith(("http://", "https://")) else None
    await state.update_data(website_url=website_url)
    await state.set_state(ProjectAddState.custom_links)
    await message.answer(
        "🔗 <b>Optional: Custom External Links</b>\n\n"
        "Send links as <code>Label | https://url</code> (one per line), or send <code>skip</code> to finish:",
        parse_mode="HTML",
        reply_markup=admin_cancel_kb("a:proj:0"),
    )


@router.message(ProjectAddState.custom_links, F.chat.type == "private")
async def msg_proj_add_finish(
    message: Message,
    state: FSMContext,
    project_service: ProjectService,
) -> None:
    data = await state.get_data()
    custom_links = _parse_custom_links(message.text or "")
    await state.clear()

    try:
        proj = await project_service.create_project(
            actor_id=message.from_user.id,  # type: ignore[union-attr]
            category_id=data["category_id"],
            name=data["name"],
            short_desc=data["short_desc"],
            detailed_info=data.get("detailed_info", ""),
            features=data.get("features", []),
            image_file_id=data.get("image_file_id"),
            image_url=data.get("image_url"),
            bot_url=data.get("bot_url"),
            website_url=data.get("website_url"),
            custom_links=custom_links,
        )
    except PermissionDeniedError:
        await message.answer("⛔ Permission denied.")
        return

    full = await project_service.get_project(proj["id"])
    await message.answer(
        f"✅ <b>Project Created!</b>\n\n{_format_admin_project(full or proj)}",
        parse_mode="HTML",
        reply_markup=project_admin_detail_kb(full or proj, page=0),
        disable_web_page_preview=True,
    )


# ------------------------------------------------------------------
# Edit Individual Project Fields
# ------------------------------------------------------------------
@router.callback_query(F.data.startswith("a:proj_edit_cat:"))
async def cb_proj_edit_category(
    callback: CallbackQuery,
    admin_service: AdminService,
    project_service: ProjectService,
) -> None:
    try:
        await admin_service.require_permission(callback.from_user.id, "manage_projects")
    except PermissionDeniedError:
        await callback.answer("⛔ Permission denied.", show_alert=True)
        return

    project_id = int(callback.data.split(":")[2])
    cats = await project_service.list_categories()
    rows = [
        [
            InlineKeyboardButton(
                text=f"{c.get('icon', '📁')} {c['name']}",
                callback_data=f"a:proj_setcat:{project_id}:{c['id']}",
            )
        ]
        for c in cats
    ]
    rows.append([InlineKeyboardButton(text="❌ Cancel", callback_data=f"a:proj_view:{project_id}:0")])
    if callback.message is not None:
        await callback.message.edit_text(
            "📁 Select new category:",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=rows),
        )
    await callback.answer()


@router.callback_query(F.data.startswith("a:proj_setcat:"))
async def cb_proj_set_category(
    callback: CallbackQuery,
    project_service: ProjectService,
) -> None:
    parts = callback.data.split(":")
    project_id = int(parts[2])
    cat_id = int(parts[3])
    try:
        await project_service.update_project_field(
            callback.from_user.id, project_id, "category_id", cat_id
        )
    except PermissionDeniedError:
        await callback.answer("⛔ Permission denied.", show_alert=True)
        return

    proj = await project_service.get_project(project_id)
    if proj and callback.message is not None:
        await callback.message.edit_text(
            _format_admin_project(proj),
            parse_mode="HTML",
            reply_markup=project_admin_detail_kb(proj, 0),
            disable_web_page_preview=True,
        )
    await callback.answer("Category updated.")


@router.callback_query(F.data.startswith("a:proj_edit:"))
async def cb_proj_edit_field_prompt(
    callback: CallbackQuery,
    state: FSMContext,
    admin_service: AdminService,
) -> None:
    try:
        await admin_service.require_permission(callback.from_user.id, "manage_projects")
    except PermissionDeniedError:
        await callback.answer("⛔ Permission denied.", show_alert=True)
        return

    parts = callback.data.split(":")  # a:proj_edit:<id>:<field>
    project_id = int(parts[2])
    field = parts[3]
    await state.set_state(ProjectEditState.waiting_value)
    await state.update_data(project_id=project_id, field=field)

    hint = {
        "features": "Send features one per line (or <code>clear</code>).",
        "custom_links": "Send links as <code>Label | https://url</code> one per line (or <code>clear</code>).",
        "image": "Send a new photo, an image URL, or <code>clear</code>.",
        "bot_url": "Send new Bot URL or <code>clear</code>.",
        "website_url": "Send new Website URL or <code>clear</code>.",
    }.get(field, f"Send the new value for <b>{esc(field)}</b>:")

    if callback.message is not None:
        await callback.message.edit_text(
            f"✏️ <b>Edit Project Field</b>\n\n{hint}",
            parse_mode="HTML",
            reply_markup=admin_cancel_kb(f"a:proj_view:{project_id}:0"),
        )
    await callback.answer()


@router.message(ProjectEditState.waiting_value, F.chat.type == "private")
async def msg_proj_edit_field_save(
    message: Message,
    state: FSMContext,
    bot: Bot,
    project_service: ProjectService,
    storage_service: SupabaseStorageService,
) -> None:
    data = await state.get_data()
    project_id = data["project_id"]
    field = data["field"]
    await state.clear()
    actor_id = message.from_user.id  # type: ignore[union-attr]
    raw = (message.text or "").strip()

    try:
        if field == "image":
            if message.photo:
                fid = message.photo[-1].file_id
                await project_service.update_project_field(actor_id, project_id, "image_file_id", fid)
                if storage_service.is_configured:
                    url = await storage_service.upload_telegram_file(
                        bot, fid, folder="projects", filename="logo.jpg", content_type="image/jpeg"
                    )
                    if url:
                        await project_service.update_project_field(actor_id, project_id, "image_url", url)
            elif raw.lower() == "clear":
                await project_service.update_project_field(actor_id, project_id, "image_file_id", None)
                await project_service.update_project_field(actor_id, project_id, "image_url", None)
            elif raw.startswith(("http://", "https://")):
                await project_service.update_project_field(actor_id, project_id, "image_url", raw)
        elif field == "features":
            val = [] if raw.lower() == "clear" else _parse_features(raw)
            await project_service.update_project_field(actor_id, project_id, "features", val)
        elif field == "custom_links":
            val = [] if raw.lower() == "clear" else _parse_custom_links(raw)
            await project_service.update_project_field(actor_id, project_id, "custom_links", val)
        elif field in ("bot_url", "website_url"):
            val = None if raw.lower() == "clear" else raw
            await project_service.update_project_field(actor_id, project_id, field, val)
        else:
            if not raw:
                await message.answer("Value cannot be empty.")
                return
            await project_service.update_project_field(actor_id, project_id, field, raw)
    except PermissionDeniedError:
        await message.answer("⛔ Permission denied.")
        return

    proj = await project_service.get_project(project_id)
    if proj:
        await message.answer(
            f"✅ Updated!\n\n{_format_admin_project(proj)}",
            parse_mode="HTML",
            reply_markup=project_admin_detail_kb(proj, 0),
            disable_web_page_preview=True,
        )
