"""User /start, Main Menu, and About Vault handlers."""

from typing import Optional

from aiogram import F, Router
from aiogram.exceptions import TelegramBadRequest
from aiogram.filters import Command, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from keyboards.user_kb import back_home_kb, main_menu_kb
from services.settings_service import SettingsService
from utils.formatting import esc

router = Router(name="start")


async def _render_home_text(settings_service: SettingsService, first_name: str) -> str:
    cfg = await settings_service.get_all()
    title = cfg.get("welcome_title") or "VAULT STORE – Official Hub"
    subtitle = cfg.get("welcome_subtitle") or (
        "Your central gateway to all Vault Store Telegram bots, platforms, and priority support."
    )
    return (
        f"🏛️ <b>{esc(title)}</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━\n"
        f"Welcome, <b>{esc(first_name)}</b>!\n\n"
        f"{esc(subtitle)}\n\n"
        f"Choose an option below to get started:"
    )


async def _safe_edit_or_send(
    callback: CallbackQuery,
    text: str,
    reply_markup,
) -> None:
    if callback.message is None:
        return
    try:
        if callback.message.photo or callback.message.video or callback.message.document:
            await callback.message.delete()
            await callback.message.answer(
                text=text,
                parse_mode="HTML",
                reply_markup=reply_markup,
                disable_web_page_preview=True,
            )
        else:
            await callback.message.edit_text(
                text=text,
                parse_mode="HTML",
                reply_markup=reply_markup,
                disable_web_page_preview=True,
            )
    except TelegramBadRequest:
        await callback.message.answer(
            text=text,
            parse_mode="HTML",
            reply_markup=reply_markup,
            disable_web_page_preview=True,
        )


@router.message(CommandStart(), F.chat.type == "private")
async def cmd_start(
    message: Message,
    state: FSMContext,
    settings_service: SettingsService,
    is_admin: bool = False,
) -> None:
    await state.clear()
    first_name = message.from_user.first_name if message.from_user else "there"
    text = await _render_home_text(settings_service, first_name)
    await message.answer(
        text=text,
        parse_mode="HTML",
        reply_markup=main_menu_kb(is_admin=is_admin),
        disable_web_page_preview=True,
    )


@router.message(Command("help"), F.chat.type == "private")
async def cmd_help(
    message: Message,
    state: FSMContext,
    is_admin: bool = False,
) -> None:
    await state.clear()
    admin_line = "\n• 🛡️ <b>Admin Panel</b> — Manage projects, users & admins" if is_admin else ""
    help_text = (
        "❓ <b>VAULT STORE — Help &amp; Guide</b>\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        "<b>Commands:</b>\n"
        "• /start — Open the Main Menu\n"
        "• /help — Show this help guide\n"
        "• /cancel — Cancel current action\n\n"
        "<b>Menu Options:</b>\n"
        "• 🚀 <b>Explore All</b> — Browse projects &amp; bots\n"
        "• 💬 <b>Talk to Admin</b> — Create a support ticket\n"
        "• 📢 <b>Announcements</b> — View latest updates\n"
        "• ℹ️ <b>About Vault</b> — Official links &amp; info"
        f"{admin_line}"
    )
    await message.answer(
        text=help_text,
        parse_mode="HTML",
        reply_markup=main_menu_kb(is_admin=is_admin),
        disable_web_page_preview=True,
    )


@router.message(Command("cancel"), F.chat.type == "private")
async def cmd_cancel(
    message: Message,
    state: FSMContext,
    settings_service: SettingsService,
    is_admin: bool = False,
) -> None:
    await state.clear()
    first_name = message.from_user.first_name if message.from_user else "there"
    text = await _render_home_text(settings_service, first_name)
    await message.answer(
        text=f"✅ Action cancelled.\n\n{text}",
        parse_mode="HTML",
        reply_markup=main_menu_kb(is_admin=is_admin),
        disable_web_page_preview=True,
    )


@router.callback_query(F.data == "u:home")
async def cb_home(
    callback: CallbackQuery,
    state: FSMContext,
    settings_service: SettingsService,
    is_admin: bool = False,
) -> None:
    await state.clear()
    first_name = callback.from_user.first_name if callback.from_user else "there"
    text = await _render_home_text(settings_service, first_name)
    await _safe_edit_or_send(callback, text, main_menu_kb(is_admin=is_admin))
    await callback.answer()


@router.callback_query(F.data == "u:about")
async def cb_about_vault(
    callback: CallbackQuery,
    settings_service: SettingsService,
) -> None:
    cfg = await settings_service.get_all()
    about_text = (
        "ℹ️ <b>About VAULT STORE</b>\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        f"{esc(cfg.get('about_vault', ''))}\n\n"
        f"👑 <b>Owner:</b> {esc(cfg.get('owner_info', 'N/A'))}\n"
        f"📣 <b>Official Channel:</b> {esc(cfg.get('official_channel', 'N/A'))}\n"
        f"🎧 <b>Official Support:</b> {esc(cfg.get('official_support_info', 'N/A'))}\n\n"
        f"🌐 <b>Social Media:</b>\n{esc(cfg.get('social_links', 'N/A'))}\n\n"
        f"📞 <b>Important Contacts:</b>\n{esc(cfg.get('contact_links', 'N/A'))}"
    )
    await _safe_edit_or_send(callback, about_text, back_home_kb())
    await callback.answer()
