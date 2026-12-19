"""Admin announcement management (create, edit, pin, schedule, broadcast, delete)."""

from datetime import datetime, timezone
import math

from aiogram import Bot, F, Router
from aiogram.exceptions import TelegramBadRequest
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, Message

from keyboards.admin_kb import (
    admin_cancel_kb,
    announcements_admin_detail_kb,
    announcements_admin_list_kb,
)
from services.admin_service import AdminService, PermissionDeniedError
from services.announcement_service import AnnouncementService
from services.storage_service import SupabaseStorageService
from utils.formatting import esc, fmt_dt, status_badge

router = Router(name="admin_announcements")


class AnnCreateState(StatesGroup):
    title = State()
    body = State()
    media = State()


class AnnEditState(StatesGroup):
    waiting_value = State()


class AnnScheduleState(StatesGroup):
    waiting_datetime = State()


def _format_admin_ann(ann: dict) -> str:
    pin = "📌 Yes" if ann.get("is_pinned") else "No"
    stats = (
        f"\n<b>Delivery:</b> {ann.get('sent_count', 0)}/{ann.get('total_targets', 0)} sent "
        f"({ann.get('blocked_count', 0)} blocked, {ann.get('failed_count', 0)} failed)"
        if ann.get("status") == "published"
        else ""
    )
    sched = f"\n<b>Scheduled For:</b> {fmt_dt(ann.get('scheduled_at'))}" if ann.get("scheduled_at") else ""
    return (
        f"📢 <b>{esc(ann['title'])}</b> (#{ann['id']})\n"
        f"━━━━━━━━━━━━━━━━━━━━\n"
        f"<b>Status:</b> {status_badge(ann['status'])}\n"
        f"<b>Pinned:</b> {pin}\n"
        f"<b>Media:</b> {esc(ann.get('media_type') or 'None')}"
        f"{sched}{stats}\n\n"
        f"{esc(ann['body'])}"
    )


@router.callback_query(F.data.startswith("a:ann:"))
async def cb_admin_ann_list(
    callback: CallbackQuery,
    state: FSMContext,
    announcement_service: AnnouncementService,
) -> None:
    page = int(callback.data.split(":")[2])
    await state.clear()
    try:
        items, total = await announcement_service.list_for_admin(
            callback.from_user.id, page=page, per_page=6
        )
    except PermissionDeniedError:
        await callback.answer("⛔ Permission denied.", show_alert=True)
        return

    total_pages = max(1, math.ceil(total / 6))
    text = (
        "📢 <b>Announcements Management</b>\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        f"Total announcements: <b>{total}</b> (Page {page + 1}/{total_pages})"
    )
    if callback.message is not None:
        try:
            await callback.message.edit_text(
                text,
                parse_mode="HTML",
                reply_markup=announcements_admin_list_kb(items, page, total_pages),
            )
        except TelegramBadRequest:
            await callback.message.answer(
                text,
                parse_mode="HTML",
                reply_markup=announcements_admin_list_kb(items, page, total_pages),
            )
    await callback.answer()


@router.callback_query(F.data.startswith("a:ann_view:"))
async def cb_admin_ann_view(
    callback: CallbackQuery,
    admin_service: AdminService,
    announcement_service: AnnouncementService,
) -> None:
    try:
        await admin_service.require_permission(callback.from_user.id, "manage_announcements")
    except PermissionDeniedError:
        await callback.answer("⛔ Permission denied.", show_alert=True)
        return

    parts = callback.data.split(":")
    ann_id = int(parts[2])
    page = int(parts[3]) if len(parts) > 3 else 0
    ann = await announcement_service.get_announcement(ann_id)
    if not ann:
        await callback.answer("Announcement not found.", show_alert=True)
        return

    if callback.message is not None:
        await callback.message.edit_text(
            _format_admin_ann(ann),
            parse_mode="HTML",
            reply_markup=announcements_admin_detail_kb(ann, page),
            disable_web_page_preview=True,
        )
    await callback.answer()


@router.callback_query(F.data == "a:ann_add")
async def cb_admin_ann_add(
    callback: CallbackQuery,
    state: FSMContext,
    admin_service: AdminService,
) -> None:
    try:
        await admin_service.require_permission(callback.from_user.id, "manage_announcements")
    except PermissionDeniedError:
        await callback.answer("⛔ Permission denied.", show_alert=True)
        return

    await state.set_state(AnnCreateState.title)
    if callback.message is not None:
        await callback.message.edit_text(
            "➕ <b>Create Announcement (Step 1/3)</b>\n\nSend the announcement <b>Title</b>:",
            parse_mode="HTML",
            reply_markup=admin_cancel_kb("a:ann:0"),
        )
    await callback.answer()


@router.message(AnnCreateState.title, F.chat.type == "private")
async def msg_ann_title(message: Message, state: FSMContext) -> None:
    title = (message.text or "").strip()
    if not title:
        await message.answer("Title cannot be empty.")
        return
    await state.update_data(title=title)
    await state.set_state(AnnCreateState.body)
    await message.answer(
        "➕ <b>Create Announcement (Step 2/3)</b>\n\nSend the announcement <b>Body text</b>:",
        parse_mode="HTML",
        reply_markup=admin_cancel_kb("a:ann:0"),
    )


@router.message(AnnCreateState.body, F.chat.type == "private")
async def msg_ann_body(message: Message, state: FSMContext) -> None:
    body = (message.text or "").strip()
    if not body:
        await message.answer("Body cannot be empty.")
        return
    await state.update_data(body=body)
    await state.set_state(AnnCreateState.media)
    await message.answer(
        "➕ <b>Create Announcement (Step 3/3)</b>\n\n"
        "Send a <b>Photo, Video, or Document</b> to attach, or send <code>skip</code>:",
        parse_mode="HTML",
        reply_markup=admin_cancel_kb("a:ann:0"),
    )


@router.message(AnnCreateState.media, F.chat.type == "private")
async def msg_ann_media(
    message: Message,
    state: FSMContext,
    bot: Bot,
    announcement_service: AnnouncementService,
    storage_service: SupabaseStorageService,
) -> None:
    data = await state.get_data()
    await state.clear()

    media_type = None
    media_file_id = None
    media_url = None
    if message.photo:
        media_type = "photo"
        media_file_id = message.photo[-1].file_id
        if storage_service.is_configured:
            media_url = await storage_service.upload_telegram_file(
                bot, media_file_id, folder="announcements", filename="image.jpg", content_type="image/jpeg"
            )
    elif message.video:
        media_type = "video"
        media_file_id = message.video.file_id
        if storage_service.is_configured:
            media_url = await storage_service.upload_telegram_file(
                bot, media_file_id, folder="announcements", filename="video.mp4", content_type="video/mp4"
            )
    elif message.document:
        media_type = "document"
        media_file_id = message.document.file_id
        if storage_service.is_configured:
            fname = message.document.file_name or "file.bin"
            mime = message.document.mime_type or "application/octet-stream"
            media_url = await storage_service.upload_telegram_file(
                bot, media_file_id, folder="announcements", filename=fname, content_type=mime
            )

    try:
        ann = await announcement_service.create_announcement(
            actor_id=message.from_user.id,  # type: ignore[union-attr]
            title=data["title"],
            body=data["body"],
            media_type=media_type,
            media_file_id=media_file_id,
            media_url=media_url,
        )
    except PermissionDeniedError:
        await message.answer("⛔ Permission denied.")
        return

    await message.answer(
        f"✅ Draft created!\n\n{_format_admin_ann(ann)}",
        parse_mode="HTML",
        reply_markup=announcements_admin_detail_kb(ann, page=0),
        disable_web_page_preview=True,
    )


@router.callback_query(F.data.startswith("a:ann_pin:"))
async def cb_admin_ann_pin(
    callback: CallbackQuery,
    announcement_service: AnnouncementService,
) -> None:
    parts = callback.data.split(":")
    ann_id = int(parts[2])
    page = int(parts[3]) if len(parts) > 3 else 0
    try:
        ann = await announcement_service.toggle_pin(callback.from_user.id, ann_id)
    except PermissionDeniedError:
        await callback.answer("⛔ Permission denied.", show_alert=True)
        return
    if ann and callback.message is not None:
        await callback.message.edit_text(
            _format_admin_ann(ann),
            parse_mode="HTML",
            reply_markup=announcements_admin_detail_kb(ann, page),
            disable_web_page_preview=True,
        )
    await callback.answer("Pin status updated.")


@router.callback_query(F.data.startswith("a:ann_send:"))
async def cb_admin_ann_broadcast(
    callback: CallbackQuery,
    bot: Bot,
    announcement_service: AnnouncementService,
) -> None:
    parts = callback.data.split(":")
    ann_id = int(parts[2])
    page = int(parts[3]) if len(parts) > 3 else 0
    await callback.answer("Broadcasting started...")

    try:
        stats = await announcement_service.broadcast_announcement(
            bot, callback.from_user.id, ann_id
        )
    except PermissionDeniedError:
        await callback.answer("⛔ Permission denied.", show_alert=True)
        return

    ann = await announcement_service.get_announcement(ann_id)
    if ann and callback.message is not None:
        await callback.message.edit_text(
            f"📣 <b>Broadcast Complete!</b>\n"
            f"Sent: {stats['sent_count']}/{stats['total_targets']} | "
            f"Blocked: {stats['blocked_count']} | Failed: {stats['failed_count']}\n\n"
            + _format_admin_ann(ann),
            parse_mode="HTML",
            reply_markup=announcements_admin_detail_kb(ann, page),
            disable_web_page_preview=True,
        )


@router.callback_query(F.data.startswith("a:ann_sched:"))
async def cb_admin_ann_schedule_prompt(
    callback: CallbackQuery,
    state: FSMContext,
    admin_service: AdminService,
) -> None:
    try:
        await admin_service.require_permission(callback.from_user.id, "manage_announcements")
    except PermissionDeniedError:
        await callback.answer("⛔ Permission denied.", show_alert=True)
        return

    ann_id = int(callback.data.split(":")[2])
    await state.set_state(AnnScheduleState.waiting_datetime)
    await state.update_data(ann_id=ann_id)
    if callback.message is not None:
        await callback.message.edit_text(
            "⏰ <b>Schedule Announcement</b>\n\n"
            "Send UTC date & time in format:\n<code>YYYY-MM-DD HH:MM</code>\n"
            "Example: <code>2026-12-25 14:30</code>",
            parse_mode="HTML",
            reply_markup=admin_cancel_kb(f"a:ann_view:{ann_id}:0"),
        )
    await callback.answer()


@router.message(AnnScheduleState.waiting_datetime, F.chat.type == "private")
async def msg_admin_ann_schedule_save(
    message: Message,
    state: FSMContext,
    announcement_service: AnnouncementService,
) -> None:
    data = await state.get_data()
    ann_id = data["ann_id"]
    raw = (message.text or "").strip()
    try:
        dt = datetime.strptime(raw, "%Y-%m-%d %H:%M").replace(tzinfo=timezone.utc)
    except ValueError:
        await message.answer("Invalid format. Use <code>YYYY-MM-DD HH:MM</code> (UTC).", parse_mode="HTML")
        return

    await state.clear()
    try:
        ann = await announcement_service.schedule_announcement(
            message.from_user.id, ann_id, dt  # type: ignore[union-attr]
        )
    except PermissionDeniedError:
        await message.answer("⛔ Permission denied.")
        return

    if ann:
        await message.answer(
            f"⏰ Scheduled for {fmt_dt(dt)}!\n\n{_format_admin_ann(ann)}",
            parse_mode="HTML",
            reply_markup=announcements_admin_detail_kb(ann, 0),
        )


@router.callback_query(F.data.startswith("a:ann_edit:"))
async def cb_admin_ann_edit_prompt(
    callback: CallbackQuery,
    state: FSMContext,
    admin_service: AdminService,
) -> None:
    try:
        await admin_service.require_permission(callback.from_user.id, "manage_announcements")
    except PermissionDeniedError:
        await callback.answer("⛔ Permission denied.", show_alert=True)
        return

    parts = callback.data.split(":")
    ann_id = int(parts[2])
    field = parts[3]
    await state.set_state(AnnEditState.waiting_value)
    await state.update_data(ann_id=ann_id, field=field)
    if callback.message is not None:
        await callback.message.edit_text(
            f"✏️ Send new <b>{esc(field)}</b> (or <code>clear</code> for media):",
            parse_mode="HTML",
            reply_markup=admin_cancel_kb(f"a:ann_view:{ann_id}:0"),
        )
    await callback.answer()


@router.message(AnnEditState.waiting_value, F.chat.type == "private")
async def msg_admin_ann_edit_save(
    message: Message,
    state: FSMContext,
    bot: Bot,
    announcement_service: AnnouncementService,
    storage_service: SupabaseStorageService,
) -> None:
    data = await state.get_data()
    ann_id = data["ann_id"]
    field = data["field"]
    await state.clear()
    actor_id = message.from_user.id  # type: ignore[union-attr]
    raw = (message.text or "").strip()

    try:
        if field == "media":
            if message.photo:
                fid = message.photo[-1].file_id
                await announcement_service.update_field(actor_id, ann_id, "media_type", "photo")
                await announcement_service.update_field(actor_id, ann_id, "media_file_id", fid)
                if storage_service.is_configured:
                    url = await storage_service.upload_telegram_file(
                        bot, fid, folder="announcements", filename="image.jpg", content_type="image/jpeg"
                    )
                    await announcement_service.update_field(actor_id, ann_id, "media_url", url)
            elif message.video:
                fid = message.video.file_id
                await announcement_service.update_field(actor_id, ann_id, "media_type", "video")
                await announcement_service.update_field(actor_id, ann_id, "media_file_id", fid)
                if storage_service.is_configured:
                    url = await storage_service.upload_telegram_file(
                        bot, fid, folder="announcements", filename="video.mp4", content_type="video/mp4"
                    )
                    await announcement_service.update_field(actor_id, ann_id, "media_url", url)
            elif message.document:
                fid = message.document.file_id
                await announcement_service.update_field(actor_id, ann_id, "media_type", "document")
                await announcement_service.update_field(actor_id, ann_id, "media_file_id", fid)
                if storage_service.is_configured:
                    fname = message.document.file_name or "file.bin"
                    mime = message.document.mime_type or "application/octet-stream"
                    url = await storage_service.upload_telegram_file(
                        bot, fid, folder="announcements", filename=fname, content_type=mime
                    )
                    await announcement_service.update_field(actor_id, ann_id, "media_url", url)
            elif raw.lower() == "clear":
                await announcement_service.update_field(actor_id, ann_id, "media_type", None)
                await announcement_service.update_field(actor_id, ann_id, "media_file_id", None)
                await announcement_service.update_field(actor_id, ann_id, "media_url", None)
        else:
            if not raw:
                await message.answer("Value cannot be empty.")
                return
            await announcement_service.update_field(actor_id, ann_id, field, raw)
    except PermissionDeniedError:
        await message.answer("⛔ Permission denied.")
        return

    ann = await announcement_service.get_announcement(ann_id)
    if ann:
        await message.answer(
            f"✅ Updated!\n\n{_format_admin_ann(ann)}",
            parse_mode="HTML",
            reply_markup=announcements_admin_detail_kb(ann, 0),
        )


@router.callback_query(F.data.startswith("a:ann_del:"))
async def cb_admin_ann_delete(
    callback: CallbackQuery,
    announcement_service: AnnouncementService,
) -> None:
    parts = callback.data.split(":")
    ann_id = int(parts[2])
    page = int(parts[3]) if len(parts) > 3 else 0
    try:
        await announcement_service.delete_announcement(callback.from_user.id, ann_id)
    except PermissionDeniedError:
        await callback.answer("⛔ Permission denied.", show_alert=True)
        return

    items, total = await announcement_service.list_for_admin(
        callback.from_user.id, page=page, per_page=6
    )
    total_pages = max(1, math.ceil(total / 6))
    if callback.message is not None:
        await callback.message.edit_text(
            f"🗑️ Announcement deleted.\nTotal: <b>{total}</b>",
            parse_mode="HTML",
            reply_markup=announcements_admin_list_kb(items, page, total_pages),
        )
    await callback.answer("Deleted.")
