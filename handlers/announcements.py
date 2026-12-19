"""User-facing announcements browser (pinned, current, and previous)."""

import math

from aiogram import F, Router
from aiogram.exceptions import TelegramBadRequest
from aiogram.types import CallbackQuery

from keyboards.user_kb import announcement_detail_kb, announcements_list_kb
from services.announcement_service import AnnouncementService
from utils.formatting import esc, fmt_dt

router = Router(name="announcements")


@router.callback_query(F.data.startswith("u:ann:"))
async def cb_announcements_list(
    callback: CallbackQuery,
    announcement_service: AnnouncementService,
) -> None:
    page = int(callback.data.split(":")[2])
    per_page = 6
    items, total = await announcement_service.list_for_users(page=page, per_page=per_page)
    total_pages = max(1, math.ceil(total / per_page))

    if not items:
        text = "📢 <b>Announcements</b>\n━━━━━━━━━━━━━━━━━━━━\nNo announcements have been published yet."
    else:
        text = (
            "📢 <b>VAULT STORE Announcements</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            f"Showing {len(items)} of {total} announcement(s) (Page {page + 1}/{total_pages}).\n"
            "Pinned updates appear at the top:"
        )

    if callback.message is not None:
        try:
            if callback.message.photo or callback.message.video or callback.message.document:
                await callback.message.delete()
                await callback.message.answer(
                    text,
                    parse_mode="HTML",
                    reply_markup=announcements_list_kb(items, page, total_pages),
                )
            else:
                await callback.message.edit_text(
                    text,
                    parse_mode="HTML",
                    reply_markup=announcements_list_kb(items, page, total_pages),
                )
        except TelegramBadRequest:
            await callback.message.answer(
                text,
                parse_mode="HTML",
                reply_markup=announcements_list_kb(items, page, total_pages),
            )
    await callback.answer()


@router.callback_query(F.data.startswith("u:ann_view:"))
async def cb_announcement_detail(
    callback: CallbackQuery,
    announcement_service: AnnouncementService,
) -> None:
    parts = callback.data.split(":")  # u:ann_view:<id>:<page>
    ann_id = int(parts[2])
    page = int(parts[3]) if len(parts) > 3 else 0

    ann = await announcement_service.get_announcement(ann_id)
    if not ann or ann.get("status") != "published":
        await callback.answer("Announcement not found.", show_alert=True)
        return

    pin = "📌 <b>Pinned</b> • " if ann.get("is_pinned") else ""
    text = (
        f"{pin}📢 <b>{esc(ann['title'])}</b>\n"
        f"<i>Published: {fmt_dt(ann.get('published_at'))}</i>\n"
        f"━━━━━━━━━━━━━━━━━━━━\n"
        f"{esc(ann['body'])}"
    )
    kb = announcement_detail_kb(page)

    media_type = ann.get("media_type")
    file_id = ann.get("media_file_id")
    if callback.message is not None and media_type and file_id:
        try:
            await callback.message.delete()
        except TelegramBadRequest:
            pass
        try:
            if media_type == "photo":
                await callback.message.answer_photo(
                    file_id, caption=text[:1024], parse_mode="HTML", reply_markup=kb
                )
            elif media_type == "video":
                await callback.message.answer_video(
                    file_id, caption=text[:1024], parse_mode="HTML", reply_markup=kb
                )
            elif media_type == "document":
                await callback.message.answer_document(
                    file_id, caption=text[:1024], parse_mode="HTML", reply_markup=kb
                )
            await callback.answer()
            return
        except TelegramBadRequest:
            pass

    if callback.message is not None:
        try:
            await callback.message.edit_text(
                text, parse_mode="HTML", reply_markup=kb, disable_web_page_preview=True
            )
        except TelegramBadRequest:
            await callback.message.answer(
                text, parse_mode="HTML", reply_markup=kb, disable_web_page_preview=True
            )
    await callback.answer()
