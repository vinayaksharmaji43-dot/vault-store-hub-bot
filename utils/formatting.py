"""HTML escaping, datetime formatting, and text pagination helpers."""

from datetime import datetime, timezone
import html
from typing import Optional


def esc(value: Optional[object]) -> str:
    """Safely escape any value for Telegram HTML parse mode."""
    if value is None:
        return ""
    return html.escape(str(value), quote=False)


def fmt_dt(dt: Optional[datetime]) -> str:
    """Format a datetime in a clean UTC readable string."""
    if dt is None:
        return "N/A"
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")


def truncate(text: str, limit: int = 120) -> str:
    """Truncate text cleanly with ellipsis."""
    if not text:
        return ""
    if len(text) <= limit:
        return text
    return text[: limit - 1].rstrip() + "…"


def format_username(username: Optional[str]) -> str:
    """Format Telegram username with @ or fallback."""
    if not username:
        return "Not set"
    clean = username.lstrip("@")
    return f"@{esc(clean)}"


def status_badge(status: str) -> str:
    """Return human-readable badge for ticket or announcement status."""
    mapping = {
        "open": "🟢 Open",
        "in_progress": "🔵 In Progress",
        "pending": "🟡 Pending",
        "resolved": "✅ Resolved",
        "closed": "🔴 Closed",
        "reopened": "🔄 Reopened",
        "draft": "📝 Draft",
        "scheduled": "⏰ Scheduled",
        "published": "📢 Published",
        "cancelled": "🚫 Cancelled",
    }
    return mapping.get(status, esc(status))


def fmt_duration(seconds: Optional[float]) -> str:
    """Format a duration in seconds into a compact human-readable string."""
    if seconds is None:
        return "N/A"
    total = max(0, int(seconds))
    days, rem = divmod(total, 86400)
    hours, rem = divmod(rem, 3600)
    minutes, secs = divmod(rem, 60)
    if days > 0:
        return f"{days}d {hours}h"
    if hours > 0:
        return f"{hours}h {minutes}m"
    if minutes > 0:
        return f"{minutes}m"
    return f"{secs}s"


def role_badge(role: str) -> str:
    """Return human-readable badge for admin roles."""
    mapping = {
        "owner": "👑 Owner",
        "main_admin": "🛡️ Main Admin",
        "support_admin": "🎧 Support Admin",
        "moderator": "🔧 Moderator",
    }
    return mapping.get(role, esc(role))
