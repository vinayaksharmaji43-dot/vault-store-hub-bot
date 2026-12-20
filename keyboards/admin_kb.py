"""Admin-facing and Forum Ticket inline keyboards."""

from typing import Any, Dict, List

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup
from aiogram.utils.keyboard import InlineKeyboardBuilder

from utils.formatting import role_badge, truncate


def admin_home_kb(perms: Dict[str, bool], is_owner: bool) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    row1: List[InlineKeyboardButton] = []
    if is_owner or perms.get("manage_projects"):
        row1.append(InlineKeyboardButton(text="📦 Projects", callback_data="a:proj:0"))
    if is_owner or perms.get("manage_announcements"):
        row1.append(InlineKeyboardButton(text="📢 Announcements", callback_data="a:ann:0"))
    if row1:
        builder.row(*row1)

    row2: List[InlineKeyboardButton] = []
    if is_owner or perms.get("manage_users"):
        row2.append(InlineKeyboardButton(text="👥 Users", callback_data="a:users:0"))
    if is_owner or perms.get("manage_admins"):
        row2.append(InlineKeyboardButton(text="🛡️ Admins", callback_data="a:admins"))
    if row2:
        builder.row(*row2)

    row3: List[InlineKeyboardButton] = []
    if is_owner or perms.get("view_stats"):
        row3.append(InlineKeyboardButton(text="📊 Statistics", callback_data="a:stats"))
    if is_owner or perms.get("view_logs"):
        row3.append(InlineKeyboardButton(text="📜 Activity Logs", callback_data="a:logs:0"))
    if row3:
        builder.row(*row3)

    if is_owner or perms.get("manage_tickets") or perms.get("manage_projects"):
        builder.row(InlineKeyboardButton(text="🏷️ Issue Categories", callback_data="a:icat:0"))

    if is_owner or perms.get("manage_settings"):
        builder.row(InlineKeyboardButton(text="⚙️ Bot & About Settings", callback_data="a:settings"))

    builder.row(InlineKeyboardButton(text="🏠 Exit to User Menu", callback_data="u:home"))
    return builder.as_markup()


def admin_cancel_kb(back_cb: str = "a:home") -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[[InlineKeyboardButton(text="❌ Cancel", callback_data=back_cb)]]
    )


# ------------------------------------------------------------------
# Projects Management
# ------------------------------------------------------------------
def projects_admin_list_kb(
    projects: List[Dict[str, Any]],
    page: int,
    total_pages: int,
) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(text="➕ Add New Project", callback_data="a:proj_add"))

    for proj in projects:
        state = "✅" if proj.get("is_enabled") else "⛔"
        builder.row(
            InlineKeyboardButton(
                text=f"{state} {truncate(proj['name'], 34)}",
                callback_data=f"a:proj_view:{proj['id']}:{page}",
            )
        )

    nav: List[InlineKeyboardButton] = []
    if page > 0:
        nav.append(InlineKeyboardButton(text="⬅️ Prev", callback_data=f"a:proj:{page - 1}"))
    if page + 1 < total_pages:
        nav.append(InlineKeyboardButton(text="Next ➡️", callback_data=f"a:proj:{page + 1}"))
    if nav:
        builder.row(*nav)

    builder.row(InlineKeyboardButton(text="🔙 Admin Panel", callback_data="a:home"))
    return builder.as_markup()


def project_admin_detail_kb(project: Dict[str, Any], page: int) -> InlineKeyboardMarkup:
    pid = project["id"]
    toggle_label = "⛔ Disable" if project.get("is_enabled") else "✅ Enable"
    builder = InlineKeyboardBuilder()
    builder.row(
        InlineKeyboardButton(text=toggle_label, callback_data=f"a:proj_toggle:{pid}:{page}"),
        InlineKeyboardButton(text="🗑️ Delete", callback_data=f"a:proj_del_cfm:{pid}:{page}"),
    )
    builder.row(
        InlineKeyboardButton(text="✏️ Name", callback_data=f"a:proj_edit:{pid}:name"),
        InlineKeyboardButton(text="📝 Short Desc", callback_data=f"a:proj_edit:{pid}:short_desc"),
    )
    builder.row(
        InlineKeyboardButton(text="📄 Details", callback_data=f"a:proj_edit:{pid}:detailed_info"),
        InlineKeyboardButton(text="✨ Features", callback_data=f"a:proj_edit:{pid}:features"),
    )
    builder.row(
        InlineKeyboardButton(text="🖼️ Logo/Image", callback_data=f"a:proj_edit:{pid}:image"),
        InlineKeyboardButton(text="📁 Category", callback_data=f"a:proj_edit_cat:{pid}"),
    )
    builder.row(
        InlineKeyboardButton(text="🤖 Bot URL", callback_data=f"a:proj_edit:{pid}:bot_url"),
        InlineKeyboardButton(text="🌐 Web URL", callback_data=f"a:proj_edit:{pid}:website_url"),
    )
    builder.row(
        InlineKeyboardButton(text="🔗 Custom Links", callback_data=f"a:proj_edit:{pid}:custom_links"),
    )
    builder.row(InlineKeyboardButton(text="🔙 Back to Projects", callback_data=f"a:proj:{page}"))
    return builder.as_markup()


# ------------------------------------------------------------------
# Support Ticket Forum Topic Controls
# ------------------------------------------------------------------
def ticket_topic_kb(ticket_id: int, status: str) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    row1: List[InlineKeyboardButton] = []
    if status != "resolved":
        row1.append(
            InlineKeyboardButton(text="✅ Mark as Resolved", callback_data=f"tkt:resolve:{ticket_id}")
        )
    if status in ("resolved", "closed"):
        row1.append(
            InlineKeyboardButton(text="🔄 Reopen Ticket", callback_data=f"tkt:reopen:{ticket_id}")
        )
    if status != "pending":
        row1.append(
            InlineKeyboardButton(text="🟡 Mark as Pending", callback_data=f"tkt:pending:{ticket_id}")
        )
    if row1:
        builder.row(*row1)

    row2: List[InlineKeyboardButton] = []
    if status != "in_progress":
        row2.append(
            InlineKeyboardButton(
                text="🔵 In Progress", callback_data=f"tkt:in_progress:{ticket_id}"
            )
        )
    if status != "closed":
        row2.append(
            InlineKeyboardButton(text="🔒 Close Ticket", callback_data=f"tkt:close:{ticket_id}")
        )
    if row2:
        builder.row(*row2)

    builder.row(
        InlineKeyboardButton(text="👤 Assign Admin", callback_data=f"tkt:assign:{ticket_id}"),
        InlineKeyboardButton(
            text="📋 View Ticket Details", callback_data=f"tkt:details:{ticket_id}"
        ),
    )
    builder.row(
        InlineKeyboardButton(
            text="📜 Ticket History", callback_data=f"tkt:history:{ticket_id}"
        ),
    )
    return builder.as_markup()


# ------------------------------------------------------------------
# Admin Management (Owner Only)
# ------------------------------------------------------------------
def admin_list_kb(admins: List[Dict[str, Any]]) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(text="➕ Add Admin", callback_data="a:adm_add"))
    for adm in admins:
        name = adm.get("first_name") or str(adm["user_id"])
        builder.row(
            InlineKeyboardButton(
                text=f"{role_badge(adm['role'])} • {truncate(name, 20)}",
                callback_data=f"a:adm_view:{adm['user_id']}",
            )
        )
    builder.row(InlineKeyboardButton(text="🔙 Admin Panel", callback_data="a:home"))
    return builder.as_markup()


def admin_detail_kb(target_user_id: int, target_role: str) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    if target_role != "owner":
        builder.row(
            InlineKeyboardButton(
                text="🔄 Change Role", callback_data=f"a:adm_role:{target_user_id}"
            ),
            InlineKeyboardButton(
                text="🔑 Edit Permissions", callback_data=f"a:adm_perms:{target_user_id}"
            ),
        )
        builder.row(
            InlineKeyboardButton(
                text="🗑️ Remove Admin", callback_data=f"a:adm_del_cfm:{target_user_id}"
            ),
        )
    builder.row(
        InlineKeyboardButton(
            text="📜 View Admin Activity", callback_data=f"a:adm_act:{target_user_id}:0"
        )
    )
    builder.row(InlineKeyboardButton(text="🔙 Back to Admins", callback_data="a:admins"))
    return builder.as_markup()


def admin_role_select_kb(prefix: str = "a:adm_setrole") -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.row(
        InlineKeyboardButton(text="🛡️ Main Admin", callback_data=f"{prefix}:main_admin")
    )
    builder.row(
        InlineKeyboardButton(text="🎧 Support Admin", callback_data=f"{prefix}:support_admin")
    )
    builder.row(
        InlineKeyboardButton(text="🔧 Moderator", callback_data=f"{prefix}:moderator")
    )
    builder.row(InlineKeyboardButton(text="❌ Cancel", callback_data="a:admins"))
    return builder.as_markup()


def admin_perms_kb(
    perms: Dict[str, bool],
    perm_labels: Dict[str, str],
    toggle_prefix: str,
    done_cb: str,
    cancel_cb: str = "a:admins",
) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    for key, label in perm_labels.items():
        mark = "✅" if perms.get(key) else "⬜"
        builder.row(
            InlineKeyboardButton(text=f"{mark} {label}", callback_data=f"{toggle_prefix}:{key}")
        )
    builder.row(
        InlineKeyboardButton(text="💾 Save / Continue", callback_data=done_cb),
        InlineKeyboardButton(text="❌ Cancel", callback_data=cancel_cb),
    )
    return builder.as_markup()


def admin_confirm_add_kb() -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.row(
        InlineKeyboardButton(text="✅ Confirm Add Admin", callback_data="a:adm_add_confirm"),
        InlineKeyboardButton(text="❌ Cancel", callback_data="a:admins"),
    )
    return builder.as_markup()


# ------------------------------------------------------------------
# Announcements Management
# ------------------------------------------------------------------
def announcements_admin_list_kb(
    announcements: List[Dict[str, Any]], page: int, total_pages: int
) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(text="➕ Create Announcement", callback_data="a:ann_add"))

    for ann in announcements:
        pin = "📌" if ann.get("is_pinned") else ""
        st = {"draft": "📝", "scheduled": "⏰", "published": "📢", "cancelled": "🚫"}.get(
            ann["status"], ""
        )
        builder.row(
            InlineKeyboardButton(
                text=f"{st}{pin} {truncate(ann['title'], 32)}",
                callback_data=f"a:ann_view:{ann['id']}:{page}",
            )
        )

    nav: List[InlineKeyboardButton] = []
    if page > 0:
        nav.append(InlineKeyboardButton(text="⬅️ Prev", callback_data=f"a:ann:{page - 1}"))
    if page + 1 < total_pages:
        nav.append(InlineKeyboardButton(text="Next ➡️", callback_data=f"a:ann:{page + 1}"))
    if nav:
        builder.row(*nav)

    builder.row(InlineKeyboardButton(text="🔙 Admin Panel", callback_data="a:home"))
    return builder.as_markup()


def announcements_admin_detail_kb(ann: Dict[str, Any], page: int) -> InlineKeyboardMarkup:
    aid = ann["id"]
    pin_text = "📍 Unpin" if ann.get("is_pinned") else "📌 Pin"
    builder = InlineKeyboardBuilder()
    builder.row(
        InlineKeyboardButton(text="📣 Broadcast Now", callback_data=f"a:ann_send:{aid}:{page}"),
        InlineKeyboardButton(text="⏰ Schedule", callback_data=f"a:ann_sched:{aid}"),
    )
    builder.row(
        InlineKeyboardButton(text="✏️ Edit Title", callback_data=f"a:ann_edit:{aid}:title"),
        InlineKeyboardButton(text="📝 Edit Body", callback_data=f"a:ann_edit:{aid}:body"),
    )
    builder.row(
        InlineKeyboardButton(text="🖼️ Media", callback_data=f"a:ann_edit:{aid}:media"),
        InlineKeyboardButton(text=pin_text, callback_data=f"a:ann_pin:{aid}:{page}"),
    )
    builder.row(
        InlineKeyboardButton(text="🗑️ Delete", callback_data=f"a:ann_del:{aid}:{page}"),
    )
    builder.row(InlineKeyboardButton(text="🔙 Announcements", callback_data=f"a:ann:{page}"))
    return builder.as_markup()


# ------------------------------------------------------------------
# User Management
# ------------------------------------------------------------------
def users_admin_list_kb(
    users: List[Dict[str, Any]], page: int, total_pages: int
) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(text="🔍 Search User (ID / @username)", callback_data="a:user_search"))

    for u in users:
        state = "🚫" if u.get("is_blocked") else "👤"
        label = u.get("username") and f"@{u['username']}" or u.get("first_name") or str(u["user_id"])
        builder.row(
            InlineKeyboardButton(
                text=f"{state} {truncate(label, 28)} ({u['user_id']})",
                callback_data=f"a:user_view:{u['user_id']}:{page}",
            )
        )

    nav: List[InlineKeyboardButton] = []
    if page > 0:
        nav.append(InlineKeyboardButton(text="⬅️ Prev", callback_data=f"a:users:{page - 1}"))
    if page + 1 < total_pages:
        nav.append(InlineKeyboardButton(text="Next ➡️", callback_data=f"a:users:{page + 1}"))
    if nav:
        builder.row(*nav)

    builder.row(InlineKeyboardButton(text="🔙 Admin Panel", callback_data="a:home"))
    return builder.as_markup()


def user_admin_detail_kb(user: Dict[str, Any], page: int) -> InlineKeyboardMarkup:
    uid = user["user_id"]
    block_btn = (
        InlineKeyboardButton(text="✅ Unblock User", callback_data=f"a:user_unblock:{uid}:{page}")
        if user.get("is_blocked")
        else InlineKeyboardButton(text="🚫 Block User", callback_data=f"a:user_block:{uid}:{page}")
    )
    builder = InlineKeyboardBuilder()
    builder.row(
        block_btn,
        InlineKeyboardButton(text="🎫 Ticket History", callback_data=f"a:user_tkts:{uid}:{page}"),
    )
    builder.row(InlineKeyboardButton(text="🔙 Users List", callback_data=f"a:users:{page}"))
    return builder.as_markup()


# ------------------------------------------------------------------
# Settings & About Vault
# ------------------------------------------------------------------
def settings_admin_kb() -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    fields = [
        ("about_vault", "ℹ️ About Vault Store"),
        ("owner_info", "👑 Owner Info"),
        ("official_channel", "📣 Official Channel"),
        ("official_support_info", "🎧 Support Info"),
        ("social_links", "🌐 Social Media Links"),
        ("contact_links", "📞 Contact Links"),
        ("welcome_title", "🏷️ Welcome Title"),
        ("welcome_subtitle", "💬 Welcome Subtitle"),
    ]
    for i in range(0, len(fields), 2):
        row = [
            InlineKeyboardButton(text=label, callback_data=f"a:set_edit:{key}")
            for key, label in fields[i : i + 2]
        ]
        builder.row(*row)
    builder.row(InlineKeyboardButton(text="🔙 Admin Panel", callback_data="a:home"))
    return builder.as_markup()
