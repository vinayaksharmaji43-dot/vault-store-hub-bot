"""Admin Statistics Dashboard and Activity Logs handlers."""

from aiogram import F, Router
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup

from services.admin_service import PermissionDeniedError
from services.stats_service import StatsService
from utils.formatting import esc, fmt_dt, fmt_duration

router = Router(name="admin_stats_logs")


@router.callback_query(F.data == "a:stats")
async def cb_admin_stats(
    callback: CallbackQuery,
    stats_service: StatsService,
) -> None:
    try:
        s = await stats_service.get_dashboard_stats(callback.from_user.id)
    except PermissionDeniedError:
        await callback.answer("⛔ Permission denied.", show_alert=True)
        return

    recent = s.get("recent_activity") or []
    recent_lines = "\n".join(
        f"• <code>{fmt_dt(r.get('created_at'))}</code> — <b>{esc(r['action'])}</b> (by {esc(r.get('first_name') or r['admin_id'])})"
        for r in recent
    ) or "• No recent activity"

    by_product = s.get("tickets_by_product") or []
    prod_lines = "\n".join(
        f"• {esc(r['name'])}: <b>{r['count']}</b>" for r in by_product[:6]
    ) or "• No tickets yet"

    by_cat = s.get("tickets_by_category") or []
    cat_lines = "\n".join(
        f"• {esc(r['name'])}: <b>{r['count']}</b>" for r in by_cat[:6]
    ) or "• No tickets yet"

    avg_res = fmt_duration(s.get("avg_resolution_seconds"))

    text = (
        "📊 <b>VAULT STORE — Live Statistics</b>\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        f"👥 <b>Total Users:</b> {s.get('total_users', 0)}\n"
        f"🟢 <b>Active Users (30d):</b> {s.get('active_users', 0)}\n"
        f"🚫 <b>Blocked Users:</b> {s.get('blocked_users', 0)}\n\n"
        f"📦 <b>Total Projects:</b> {s.get('total_projects', 0)} "
        f"({s.get('enabled_projects', 0)} enabled)\n"
        f"📢 <b>Published Announcements:</b> {s.get('published_announcements', 0)}\n"
        f"🛡️ <b>Total Administrators:</b> {s.get('total_admins', 0)}\n\n"
        f"🎫 <b>Support Tickets:</b> {s.get('total_tickets', 0)}\n"
        f"• 🟢 Open: {s.get('open_tickets', 0)} | 🔵 In Progress: {s.get('in_progress_tickets', 0)}\n"
        f"• 🟡 Pending: {s.get('pending_tickets', 0)} | ✅ Resolved: {s.get('resolved_tickets', 0)}\n"
        f"• 🔴 Closed: {s.get('closed_tickets', 0)} | 🔄 Reopened: {s.get('reopened_tickets', 0)}\n"
        f"• ⏱️ <b>Avg Resolution Time:</b> {avg_res}\n\n"
        f"<b>📦 Tickets by Bot/Website:</b>\n{prod_lines}\n\n"
        f"<b>🏷️ Tickets by Issue Category:</b>\n{cat_lines}\n\n"
        f"🕒 <b>Recent Activity:</b>\n{recent_lines}"
    )
    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="🔄 Refresh", callback_data="a:stats")],
            [InlineKeyboardButton(text="🔙 Admin Panel", callback_data="a:home")],
        ]
    )
    if callback.message is not None:
        await callback.message.edit_text(text, parse_mode="HTML", reply_markup=kb)
    await callback.answer()


@router.callback_query(F.data.startswith("a:logs:"))
async def cb_admin_logs(
    callback: CallbackQuery,
    stats_service: StatsService,
) -> None:
    page = int(callback.data.split(":")[2])
    per_page = 12
    try:
        logs = await stats_service.list_logs(
            actor_id=callback.from_user.id, page=page, per_page=per_page
        )
    except PermissionDeniedError:
        await callback.answer("⛔ Permission denied.", show_alert=True)
        return

    lines = [
        f"• <code>{fmt_dt(l.get('created_at'))}</code>\n"
        f"  <b>{esc(l['action'])}</b> — Admin: <code>{l['admin_id']}</code>"
        + (f" ({esc(l['target_type'])}:{esc(l['target_id'])})" if l.get("target_id") else "")
        for l in logs
    ]
    text = (
        f"📜 <b>Activity Logs (Page {page + 1})</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━\n"
        + ("\n".join(lines) if lines else "No activity logs recorded.")
    )

    nav = []
    if page > 0:
        nav.append(InlineKeyboardButton(text="⬅️ Prev", callback_data=f"a:logs:{page - 1}"))
    if len(logs) == per_page:
        nav.append(InlineKeyboardButton(text="Next ➡️", callback_data=f"a:logs:{page + 1}"))
    rows = [nav] if nav else []
    rows.append([InlineKeyboardButton(text="🔙 Admin Panel", callback_data="a:home")])

    if callback.message is not None:
        await callback.message.edit_text(
            text, parse_mode="HTML", reply_markup=InlineKeyboardMarkup(inline_keyboard=rows)
        )
    await callback.answer()
