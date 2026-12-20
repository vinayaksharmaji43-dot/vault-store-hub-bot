"""Explore All – Project directory, category filtering, search, and detail view."""

import math
from typing import Any, Dict

from aiogram import F, Router
from aiogram.exceptions import TelegramBadRequest
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, Message

from keyboards.user_kb import (
    back_home_kb,
    explore_menu_kb,
    project_detail_kb,
    project_list_kb,
)
from services.project_service import ProjectService
from utils.formatting import esc

router = Router(name="explore")


class ExploreSearchState(StatesGroup):
    waiting_query = State()


def _format_project_detail(proj: Dict[str, Any]) -> str:
    icon = proj.get("category_icon", "📦")
    cat_name = proj.get("category_name", "Project")
    features = proj.get("features") or []
    features_block = ""
    if features:
        lines = "\n".join(f"• {esc(f)}" for f in features)
        features_block = f"\n\n✨ <b>Key Features:</b>\n{lines}"

    details = proj.get("detailed_info") or ""
    details_block = f"\n\n📖 <b>Details:</b>\n{esc(details)}" if details else ""

    return (
        f"{icon} <b>{esc(proj['name'])}</b>\n"
        f"<i>Category: {esc(cat_name)}</i>\n"
        f"━━━━━━━━━━━━━━━━━━━━\n"
        f"{esc(proj['short_desc'])}"
        f"{details_block}"
        f"{features_block}"
    )


async def _edit_text_safe(callback: CallbackQuery, text: str, markup) -> None:
    if callback.message is None:
        return
    try:
        if callback.message.photo or callback.message.video or callback.message.document:
            await callback.message.delete()
            await callback.message.answer(
                text=text, parse_mode="HTML", reply_markup=markup, disable_web_page_preview=True
            )
        else:
            await callback.message.edit_text(
                text=text, parse_mode="HTML", reply_markup=markup, disable_web_page_preview=True
            )
    except TelegramBadRequest:
        await callback.message.answer(
            text=text, parse_mode="HTML", reply_markup=markup, disable_web_page_preview=True
        )


@router.callback_query(F.data == "u:explore")
async def cb_explore(callback: CallbackQuery, state: FSMContext, project_service: ProjectService) -> None:
    await state.clear()
    categories = await project_service.list_categories()
    text = (
        "🚀 <b>Explore VAULT STORE Projects</b>\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        "Select <b>Bots</b> or <b>Websites</b>, browse by category, or search by keyword:"
    )
    await _edit_text_safe(callback, text, explore_menu_kb(categories))
    await callback.answer()


@router.callback_query(F.data.startswith("u:cat:"))
async def cb_category_projects(callback: CallbackQuery, project_service: ProjectService) -> None:
    parts = callback.data.split(":")  # u:cat:<cat_key>:<page>
    cat_key = parts[2]
    page = int(parts[3]) if len(parts) > 3 else 0
    per_page = 8

    category_id = None
    project_type = None
    if cat_key == "bots":
        project_type = "bot"
        header = "🤖 <b>Bots</b>"
    elif cat_key == "websites":
        project_type = "website"
        header = "🌐 <b>Websites</b>"
    elif cat_key == "all":
        header = "📋 <b>All Active Projects</b>"
    else:
        category_id = int(cat_key)
        cat = await project_service.get_category(category_id)
        icon = cat.get("icon", "📁") if cat else "📁"
        name = cat.get("name", "Category") if cat else "Category"
        header = f"{icon} <b>{esc(name)}</b>"

    projects, total = await project_service.list_projects(
        category_id=category_id,
        enabled_only=True,
        project_type=project_type,
        page=page,
        per_page=per_page,
    )
    total_pages = max(1, math.ceil(total / per_page))

    if not projects:
        text = f"{header}\n━━━━━━━━━━━━━━━━━━━━\nNo active projects found here yet."
    else:
        text = (
            f"{header}\n"
            f"━━━━━━━━━━━━━━━━━━━━\n"
            f"Showing {len(projects)} of {total} project(s) (Page {page + 1}/{total_pages}).\n"
            "Select a Bot or Website to view details or report an issue:"
        )

    await _edit_text_safe(callback, text, project_list_kb(projects, cat_key, page, total_pages))
    await callback.answer()


@router.callback_query(F.data.startswith("u:proj:"))
async def cb_project_detail(callback: CallbackQuery, project_service: ProjectService) -> None:
    parts = callback.data.split(":")  # u:proj:<id>:<cat_key>:<page>
    project_id = int(parts[2])
    cat_key = parts[3] if len(parts) > 3 else "all"
    page = int(parts[4]) if len(parts) > 4 else 0

    proj = await project_service.get_project(project_id)
    if not proj or not proj.get("is_enabled"):
        await callback.answer("This project is currently unavailable.", show_alert=True)
        return

    text = _format_project_detail(proj)
    back_cb = f"u:cat:{cat_key}:{page}"
    kb = project_detail_kb(proj, back_cb=back_cb)

    media = proj.get("image_file_id") or proj.get("image_url")
    if media and callback.message is not None:
        try:
            await callback.message.delete()
        except TelegramBadRequest:
            pass
        try:
            await callback.message.answer_photo(
                photo=media,
                caption=text[:1024],
                parse_mode="HTML",
                reply_markup=kb,
            )
            await callback.answer()
            return
        except TelegramBadRequest:
            pass

    await _edit_text_safe(callback, text, kb)
    await callback.answer()


@router.callback_query(F.data == "u:proj_search")
async def cb_project_search_prompt(callback: CallbackQuery, state: FSMContext) -> None:
    await state.set_state(ExploreSearchState.waiting_query)
    await _edit_text_safe(
        callback,
        "🔍 <b>Search Projects</b>\n\nSend a keyword (project name, feature, or description), or /cancel:",
        back_home_kb(),
    )
    await callback.answer()


@router.message(ExploreSearchState.waiting_query, F.chat.type == "private")
async def msg_project_search(
    message: Message,
    state: FSMContext,
    project_service: ProjectService,
) -> None:
    query = (message.text or "").strip()
    if not query:
        await message.answer("Please enter a text keyword to search.")
        return

    await state.clear()
    results = await project_service.search_projects(query, enabled_only=True)
    if not results:
        await message.answer(
            f"🔍 No projects matched <b>{esc(query)}</b>.",
            parse_mode="HTML",
            reply_markup=back_home_kb(),
        )
        return

    await message.answer(
        f"🔍 <b>Search results for:</b> {esc(query)} ({len(results)} found)",
        parse_mode="HTML",
        reply_markup=project_list_kb(results, category_key="all", page=0, total_pages=1),
    )
