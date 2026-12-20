"""User-facing inline keyboards for VAULT STORE – Official Hub."""

from typing import Any, Dict, List

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup
from aiogram.utils.keyboard import InlineKeyboardBuilder

from utils.formatting import truncate


def main_menu_kb(is_admin: bool = False) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.row(
        InlineKeyboardButton(text="🚀 Explore All", callback_data="u:explore"),
        InlineKeyboardButton(text="💬 Talk to Admin", callback_data="u:support"),
    )
    builder.row(
        InlineKeyboardButton(text="📢 Announcements", callback_data="u:ann:0"),
        InlineKeyboardButton(text="ℹ️ About Vault", callback_data="u:about"),
    )
    if is_admin:
        builder.row(
            InlineKeyboardButton(text="🛡️ Admin Panel", callback_data="a:home"),
        )
    return builder.as_markup()


def back_home_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[[InlineKeyboardButton(text="🏠 Main Menu", callback_data="u:home")]]
    )


def explore_menu_kb(categories: List[Dict[str, Any]]) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.row(
        InlineKeyboardButton(text="🤖 Bots", callback_data="u:cat:bots:0"),
        InlineKeyboardButton(text="🌐 Websites", callback_data="u:cat:websites:0"),
    )
    for cat in categories:
        icon = cat.get("icon", "📁")
        builder.row(
            InlineKeyboardButton(
                text=f"{icon} {cat['name']}",
                callback_data=f"u:cat:{cat['id']}:0",
            )
        )
    builder.row(
        InlineKeyboardButton(text="📋 All Projects", callback_data="u:cat:all:0"),
        InlineKeyboardButton(text="🔍 Search Projects", callback_data="u:proj_search"),
    )
    builder.row(InlineKeyboardButton(text="🏠 Main Menu", callback_data="u:home"))
    return builder.as_markup()


def project_list_kb(
    projects: List[Dict[str, Any]],
    category_key: str,
    page: int,
    total_pages: int,
) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    for proj in projects:
        icon = proj.get("category_icon", "📦")
        builder.row(
            InlineKeyboardButton(
                text=f"{icon} {truncate(proj['name'], 36)}",
                callback_data=f"u:proj:{proj['id']}:{category_key}:{page}",
            )
        )

    nav_buttons: List[InlineKeyboardButton] = []
    if page > 0:
        nav_buttons.append(
            InlineKeyboardButton(text="⬅️ Prev", callback_data=f"u:cat:{category_key}:{page - 1}")
        )
    if page + 1 < total_pages:
        nav_buttons.append(
            InlineKeyboardButton(text="Next ➡️", callback_data=f"u:cat:{category_key}:{page + 1}")
        )
    if nav_buttons:
        builder.row(*nav_buttons)

    builder.row(
        InlineKeyboardButton(text="🔙 Categories", callback_data="u:explore"),
        InlineKeyboardButton(text="🏠 Main Menu", callback_data="u:home"),
    )
    return builder.as_markup()


def project_detail_kb(project: Dict[str, Any], back_cb: str) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    primary_links: List[InlineKeyboardButton] = []
    if project.get("bot_url"):
        primary_links.append(InlineKeyboardButton(text="🤖 Open Bot", url=project["bot_url"]))
    if project.get("website_url"):
        primary_links.append(
            InlineKeyboardButton(text="🌐 Visit Website", url=project["website_url"])
        )
    if primary_links:
        builder.row(*primary_links)

    for link in project.get("custom_links") or []:
        label = link.get("label") or "🔗 Open Link"
        url = link.get("url")
        if url:
            builder.row(InlineKeyboardButton(text=label, url=url))

    builder.row(
        InlineKeyboardButton(text="🛠️ Report Issue", callback_data=f"u:issue:{project['id']}"),
    )
    builder.row(
        InlineKeyboardButton(text="🔙 Back", callback_data=back_cb),
        InlineKeyboardButton(text="🏠 Main Menu", callback_data="u:home"),
    )
    return builder.as_markup()


def support_active_kb() -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.row(
        InlineKeyboardButton(text="🔴 Close Ticket", callback_data="u:tkt_close"),
        InlineKeyboardButton(text="🏠 Main Menu", callback_data="u:home"),
    )
    return builder.as_markup()


def announcements_list_kb(
    announcements: List[Dict[str, Any]],
    page: int,
    total_pages: int,
) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    for ann in announcements:
        pin_prefix = "📌 " if ann.get("is_pinned") else "📢 "
        builder.row(
            InlineKeyboardButton(
                text=f"{pin_prefix}{truncate(ann['title'], 38)}",
                callback_data=f"u:ann_view:{ann['id']}:{page}",
            )
        )

    nav: List[InlineKeyboardButton] = []
    if page > 0:
        nav.append(InlineKeyboardButton(text="⬅️ Prev", callback_data=f"u:ann:{page - 1}"))
    if page + 1 < total_pages:
        nav.append(InlineKeyboardButton(text="Next ➡️", callback_data=f"u:ann:{page + 1}"))
    if nav:
        builder.row(*nav)

    builder.row(InlineKeyboardButton(text="🏠 Main Menu", callback_data="u:home"))
    return builder.as_markup()


def announcement_detail_kb(page: int) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.row(
        InlineKeyboardButton(text="🔙 All Announcements", callback_data=f"u:ann:{page}"),
        InlineKeyboardButton(text="🏠 Main Menu", callback_data="u:home"),
    )
    return builder.as_markup()
