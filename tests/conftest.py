"""Shared in-memory Repository and Mock Bot fixtures for end-to-end testing."""

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from typing import Any, Dict, List, Optional

from aiogram.exceptions import TelegramForbiddenError
from aiogram.methods import SendMessage
import pytest


class FakeRepository:
    """In-memory implementation of Repository matching PostgreSQL semantics."""

    def __init__(self) -> None:
        self.users: Dict[int, Dict[str, Any]] = {}
        self.categories: Dict[int, Dict[str, Any]] = {
            1: {"id": 1, "slug": "telegram_bots", "name": "Telegram Bots", "icon": "🤖", "sort_order": 1, "is_active": True},
            2: {"id": 2, "slug": "websites_platforms", "name": "Websites & Platforms", "icon": "🌐", "sort_order": 2, "is_active": True},
            3: {"id": 3, "slug": "other_projects", "name": "Other Projects", "icon": "📦", "sort_order": 3, "is_active": True},
        }
        self.projects: Dict[int, Dict[str, Any]] = {}
        self._proj_seq = 0
        self.admins: Dict[int, Dict[str, Any]] = {}
        self.admin_permissions: Dict[int, Dict[str, bool]] = {}
        self.tickets: Dict[int, Dict[str, Any]] = {}
        self._tkt_seq = 0
        self._tkt_code_seq = 1000
        self.support_messages: List[Dict[str, Any]] = []
        self.announcements: Dict[int, Dict[str, Any]] = {}
        self._ann_seq = 0
        self.activity_logs: List[Dict[str, Any]] = []
        self.bot_settings: Dict[str, str] = {
            "welcome_title": "VAULT STORE – Official Hub",
            "welcome_subtitle": "Central hub",
            "about_vault": "About text",
        }

    # Users
    async def upsert_user(self, user_id, username, first_name, last_name, language_code):
        now = datetime.now(timezone.utc)
        existing = self.users.get(user_id)
        if existing:
            existing.update({
                "username": username,
                "first_name": first_name,
                "last_name": last_name,
                "language_code": language_code,
                "last_active_at": now,
            })
            return dict(existing)
        rec = {
            "user_id": user_id,
            "username": username,
            "first_name": first_name,
            "last_name": last_name,
            "language_code": language_code,
            "is_blocked": False,
            "block_reason": None,
            "registered_at": now,
            "last_active_at": now,
        }
        self.users[user_id] = rec
        return dict(rec)

    async def get_user(self, user_id: int):
        return dict(self.users[user_id]) if user_id in self.users else None

    async def search_users(self, query_text: str, limit: int = 20):
        clean = query_text.strip().lstrip("@").lower()
        if clean.isdigit():
            u = self.users.get(int(clean))
            return [dict(u)] if u else []
        return [
            dict(u)
            for u in self.users.values()
            if clean in (u.get("username") or "").lower()
            or clean in (u.get("first_name") or "").lower()
        ][:limit]

    async def list_users(self, offset: int = 0, limit: int = 10):
        vals = sorted(self.users.values(), key=lambda x: x["last_active_at"], reverse=True)
        return [dict(u) for u in vals[offset : offset + limit]]

    async def count_users(self) -> int:
        return len(self.users)

    async def set_user_blocked(self, user_id: int, is_blocked: bool, reason: Optional[str] = None):
        if user_id not in self.users:
            return None
        self.users[user_id]["is_blocked"] = is_blocked
        self.users[user_id]["block_reason"] = reason if is_blocked else None
        return dict(self.users[user_id])

    async def list_active_user_ids(self) -> List[int]:
        return [uid for uid, u in sorted(self.users.items()) if not u["is_blocked"]]

    # Categories & Projects
    async def list_categories(self, active_only: bool = True):
        return [dict(c) for c in self.categories.values() if not active_only or c["is_active"]]

    async def get_category(self, category_id: int):
        return dict(self.categories[category_id]) if category_id in self.categories else None

    def _enrich_project(self, p: Dict[str, Any]) -> Dict[str, Any]:
        cat = self.categories.get(p["category_id"], {})
        out = dict(p)
        out["category_name"] = cat.get("name", "")
        out["category_icon"] = cat.get("icon", "📦")
        out["category_slug"] = cat.get("slug", "")
        return out

    @staticmethod
    def _matches_project(p, category_id=None, enabled_only=True, project_type=None) -> bool:
        if category_id is not None and p["category_id"] != category_id:
            return False
        if enabled_only and not p["is_enabled"]:
            return False
        if project_type == "bot" and not (p.get("bot_url") or "").strip():
            return False
        if project_type == "website" and not (p.get("website_url") or "").strip():
            return False
        return True

    async def list_projects(
        self, category_id=None, enabled_only=True, project_type=None, offset=0, limit=10
    ):
        items = [
            self._enrich_project(p)
            for p in self.projects.values()
            if self._matches_project(p, category_id, enabled_only, project_type)
        ]
        items.sort(key=lambda x: (x["sort_order"], -x["id"]))
        return items[offset : offset + limit]

    async def count_projects(
        self, category_id=None, enabled_only=True, project_type=None
    ) -> int:
        return sum(
            1
            for p in self.projects.values()
            if self._matches_project(p, category_id, enabled_only, project_type)
        )

    async def search_projects(self, keyword: str, enabled_only: bool = True, limit: int = 20):
        kw = keyword.strip().lower()
        res = []
        for p in self.projects.values():
            if enabled_only and not p["is_enabled"]:
                continue
            blob = f"{p['name']} {p['short_desc']} {p['detailed_info']} {' '.join(p['features'])}".lower()
            if kw in blob:
                res.append(self._enrich_project(p))
        return res[:limit]

    async def get_project(self, project_id: int):
        p = self.projects.get(project_id)
        return self._enrich_project(p) if p else None

    async def create_project(self, **kwargs):
        self._proj_seq += 1
        now = datetime.now(timezone.utc)
        rec = {
            "id": self._proj_seq,
            "category_id": kwargs["category_id"],
            "name": kwargs["name"],
            "short_desc": kwargs["short_desc"],
            "detailed_info": kwargs.get("detailed_info", ""),
            "features": list(kwargs.get("features") or []),
            "image_file_id": kwargs.get("image_file_id"),
            "image_url": kwargs.get("image_url"),
            "bot_url": kwargs.get("bot_url"),
            "website_url": kwargs.get("website_url"),
            "custom_links": list(kwargs.get("custom_links") or []),
            "is_enabled": True,
            "sort_order": 0,
            "created_by": kwargs.get("created_by"),
            "created_at": now,
            "updated_at": now,
        }
        self.projects[rec["id"]] = rec
        return dict(rec)

    async def update_project_field(self, project_id: int, field: str, value: Any):
        if project_id not in self.projects:
            return None
        self.projects[project_id][field] = value
        self.projects[project_id]["updated_at"] = datetime.now(timezone.utc)
        return dict(self.projects[project_id])

    async def delete_project(self, project_id: int) -> bool:
        return self.projects.pop(project_id, None) is not None

    # Admins
    async def ensure_owner(self, owner_id: int) -> None:
        self.admins[owner_id] = {
            "user_id": owner_id,
            "role": "owner",
            "is_active": True,
            "added_by": owner_id,
            "created_at": datetime.now(timezone.utc),
        }

    async def get_admin(self, user_id: int):
        adm = self.admins.get(user_id)
        if not adm or not adm.get("is_active"):
            return None
        out = dict(adm)
        u = self.users.get(user_id)
        if u:
            out["username"] = u.get("username")
            out["first_name"] = u.get("first_name")
        return out

    async def list_admins(self):
        return [dict(a) for a in self.admins.values() if a.get("is_active")]

    async def upsert_admin(self, user_id: int, role: str, added_by: int):
        rec = {
            "user_id": user_id,
            "role": role,
            "is_active": True,
            "added_by": added_by,
            "created_at": datetime.now(timezone.utc),
        }
        self.admins[user_id] = rec
        return dict(rec)

    async def remove_admin(self, user_id: int) -> bool:
        self.admin_permissions.pop(user_id, None)
        return self.admins.pop(user_id, None) is not None

    async def get_admin_permissions(self, user_id: int) -> Dict[str, bool]:
        return dict(self.admin_permissions.get(user_id, {}))

    async def set_admin_permissions_bulk(self, user_id: int, permissions: Dict[str, bool]) -> None:
        self.admin_permissions[user_id] = dict(permissions)

    # Support Tickets & Messages
    async def get_active_ticket_for_user(self, user_id: int):
        matches = [
            t for t in self.tickets.values()
            if t["user_id"] == user_id and t["status"] in ("open", "pending")
        ]
        matches.sort(key=lambda x: x["id"], reverse=True)
        return dict(matches[0]) if matches else None

    async def get_ticket_by_id(self, ticket_id: int):
        return dict(self.tickets[ticket_id]) if ticket_id in self.tickets else None

    async def get_ticket_by_thread(self, forum_chat_id: int, forum_thread_id: int):
        for t in self.tickets.values():
            if t["forum_chat_id"] == forum_chat_id and t["forum_thread_id"] == forum_thread_id:
                return dict(t)
        return None

    async def list_user_tickets(self, user_id: int, limit: int = 10):
        res = [dict(t) for t in self.tickets.values() if t["user_id"] == user_id]
        res.sort(key=lambda x: x["id"], reverse=True)
        return res[:limit]

    async def next_ticket_code(self) -> str:
        self._tkt_code_seq += 1
        return f"TKT-{self._tkt_code_seq:04d}"

    async def create_ticket(self, ticket_code, user_id, forum_chat_id, forum_thread_id, info_message_id=None):
        self._tkt_seq += 1
        now = datetime.now(timezone.utc)
        rec = {
            "id": self._tkt_seq,
            "ticket_code": ticket_code,
            "user_id": user_id,
            "forum_chat_id": forum_chat_id,
            "forum_thread_id": forum_thread_id,
            "info_message_id": info_message_id,
            "status": "open",
            "closed_by": None,
            "closed_at": None,
            "created_at": now,
            "updated_at": now,
        }
        self.tickets[rec["id"]] = rec
        return dict(rec)

    async def update_ticket_info_message(self, ticket_id: int, info_message_id: int) -> None:
        if ticket_id in self.tickets:
            self.tickets[ticket_id]["info_message_id"] = info_message_id

    async def update_ticket_status(self, ticket_id: int, status: str, actor_id=None):
        if ticket_id not in self.tickets:
            return None
        self.tickets[ticket_id]["status"] = status
        self.tickets[ticket_id]["updated_at"] = datetime.now(timezone.utc)
        if status == "closed":
            self.tickets[ticket_id]["closed_by"] = actor_id
            self.tickets[ticket_id]["closed_at"] = datetime.now(timezone.utc)
        else:
            self.tickets[ticket_id]["closed_by"] = None
            self.tickets[ticket_id]["closed_at"] = None
        return dict(self.tickets[ticket_id])

    async def save_support_message(self, **kwargs):
        for m in self.support_messages:
            if (m["user_chat_id"] == kwargs["user_chat_id"] and m["user_message_id"] == kwargs["user_message_id"]) or (
                m["forum_chat_id"] == kwargs["forum_chat_id"] and m["forum_message_id"] == kwargs["forum_message_id"]
            ):
                return None
        rec = dict(kwargs)
        rec["id"] = len(self.support_messages) + 1
        rec["created_at"] = datetime.now(timezone.utc)
        self.support_messages.append(rec)
        return dict(rec)

    async def get_mapping_by_user_msg(self, user_chat_id: int, user_message_id: int):
        for m in self.support_messages:
            if m["user_chat_id"] == user_chat_id and m["user_message_id"] == user_message_id:
                return dict(m)
        return None

    async def get_mapping_by_forum_msg(self, forum_chat_id: int, forum_message_id: int):
        for m in self.support_messages:
            if m["forum_chat_id"] == forum_chat_id and m["forum_message_id"] == forum_message_id:
                return dict(m)
        return None

    # Announcements
    async def create_announcement(self, **kwargs):
        self._ann_seq += 1
        now = datetime.now(timezone.utc)
        rec = {
            "id": self._ann_seq,
            "title": kwargs["title"],
            "body": kwargs["body"],
            "media_type": kwargs.get("media_type"),
            "media_file_id": kwargs.get("media_file_id"),
            "is_pinned": kwargs.get("is_pinned", False),
            "status": kwargs.get("status", "draft"),
            "scheduled_at": kwargs.get("scheduled_at"),
            "published_at": None,
            "total_targets": 0,
            "sent_count": 0,
            "failed_count": 0,
            "blocked_count": 0,
            "created_by": kwargs.get("created_by"),
            "created_at": now,
            "updated_at": now,
        }
        self.announcements[rec["id"]] = rec
        return dict(rec)

    async def update_announcement_field(self, announcement_id: int, field: str, value: Any):
        if announcement_id not in self.announcements:
            return None
        self.announcements[announcement_id][field] = value
        self.announcements[announcement_id]["updated_at"] = datetime.now(timezone.utc)
        return dict(self.announcements[announcement_id])

    async def delete_announcement(self, announcement_id: int) -> bool:
        return self.announcements.pop(announcement_id, None) is not None

    async def get_announcement(self, announcement_id: int):
        return dict(self.announcements[announcement_id]) if announcement_id in self.announcements else None

    async def list_announcements(self, published_only=True, offset=0, limit=10):
        items = [
            dict(a)
            for a in self.announcements.values()
            if not published_only or a["status"] == "published"
        ]
        items.sort(key=lambda x: (x["is_pinned"], x["id"]), reverse=True)
        return items[offset : offset + limit]

    async def count_announcements(self, published_only=True) -> int:
        return sum(1 for a in self.announcements.values() if not published_only or a["status"] == "published")

    async def list_due_scheduled_announcements(self):
        now = datetime.now(timezone.utc)
        return [
            dict(a)
            for a in self.announcements.values()
            if a["status"] == "scheduled" and a["scheduled_at"] and a["scheduled_at"] <= now
        ]

    async def mark_announcement_published(self, announcement_id, total_targets, sent_count, failed_count, blocked_count):
        if announcement_id not in self.announcements:
            return None
        ann = self.announcements[announcement_id]
        ann.update({
            "status": "published",
            "published_at": datetime.now(timezone.utc),
            "total_targets": total_targets,
            "sent_count": sent_count,
            "failed_count": failed_count,
            "blocked_count": blocked_count,
        })
        return dict(ann)

    # Activity logs & Settings & Stats
    async def log_activity(self, admin_id, action, target_type=None, target_id=None, details=None):
        self.activity_logs.append({
            "id": len(self.activity_logs) + 1,
            "admin_id": admin_id,
            "action": action,
            "target_type": target_type,
            "target_id": target_id,
            "details": details or {},
            "created_at": datetime.now(timezone.utc),
        })

    async def list_activity_logs(self, admin_id=None, offset=0, limit=15):
        logs = [
            dict(l)
            for l in reversed(self.activity_logs)
            if admin_id is None or l["admin_id"] == admin_id
        ]
        return logs[offset : offset + limit]

    async def get_setting(self, key: str, default: str = "") -> str:
        return self.bot_settings.get(key, default)

    async def get_all_settings(self) -> Dict[str, str]:
        return dict(self.bot_settings)

    async def set_setting(self, key: str, value: str, updated_by=None) -> None:
        self.bot_settings[key] = value

    async def get_dashboard_stats(self) -> Dict[str, Any]:
        cutoff = datetime.now(timezone.utc) - timedelta(days=30)
        return {
            "total_users": len(self.users),
            "active_users": sum(
                1 for u in self.users.values() if not u["is_blocked"] and u["last_active_at"] >= cutoff
            ),
            "blocked_users": sum(1 for u in self.users.values() if u["is_blocked"]),
            "total_projects": len(self.projects),
            "enabled_projects": sum(1 for p in self.projects.values() if p["is_enabled"]),
            "total_tickets": len(self.tickets),
            "open_tickets": sum(1 for t in self.tickets.values() if t["status"] == "open"),
            "pending_tickets": sum(1 for t in self.tickets.values() if t["status"] == "pending"),
            "closed_tickets": sum(1 for t in self.tickets.values() if t["status"] == "closed"),
            "total_admins": sum(1 for a in self.admins.values() if a["is_active"]),
            "published_announcements": sum(
                1 for a in self.announcements.values() if a["status"] == "published"
            ),
            "recent_activity": list(reversed(self.activity_logs[-5:])),
        }


class FakeBot:
    """Mock aiogram Bot that records all API calls and returns realistic message objects."""

    def __init__(self, blocked_user_ids: Optional[set[int]] = None) -> None:
        self._msg_id = 100
        self._thread_id = 5000
        self.calls: List[Dict[str, Any]] = []
        self.blocked_user_ids: set[int] = blocked_user_ids or set()

    def _next_msg(self, chat_id: int) -> SimpleNamespace:
        self._msg_id += 1
        return SimpleNamespace(message_id=self._msg_id, chat=SimpleNamespace(id=chat_id))

    def _check_blocked(self, chat_id: int) -> None:
        if chat_id in self.blocked_user_ids:
            raise TelegramForbiddenError(
                method=SendMessage(chat_id=chat_id, text="x"),
                message="Forbidden: bot was blocked by the user",
            )

    async def create_forum_topic(self, chat_id: int, name: str):
        self._thread_id += 1
        self.calls.append({"method": "create_forum_topic", "chat_id": chat_id, "name": name})
        return SimpleNamespace(message_thread_id=self._thread_id, name=name)

    async def send_message(self, chat_id: int, text: str, **kwargs):
        self._check_blocked(chat_id)
        self.calls.append({"method": "send_message", "chat_id": chat_id, "text": text, **kwargs})
        return self._next_msg(chat_id)

    async def send_photo(self, chat_id: int, photo: str, **kwargs):
        self._check_blocked(chat_id)
        self.calls.append({"method": "send_photo", "chat_id": chat_id, "photo": photo, **kwargs})
        return self._next_msg(chat_id)

    async def send_video(self, chat_id: int, video: str, **kwargs):
        self._check_blocked(chat_id)
        self.calls.append({"method": "send_video", "chat_id": chat_id, "video": video, **kwargs})
        return self._next_msg(chat_id)

    async def send_document(self, chat_id: int, document: str, **kwargs):
        self._check_blocked(chat_id)
        self.calls.append({"method": "send_document", "chat_id": chat_id, "document": document, **kwargs})
        return self._next_msg(chat_id)

    async def send_audio(self, chat_id: int, audio: str, **kwargs):
        self._check_blocked(chat_id)
        self.calls.append({"method": "send_audio", "chat_id": chat_id, "audio": audio, **kwargs})
        return self._next_msg(chat_id)

    async def send_voice(self, chat_id: int, voice: str, **kwargs):
        self._check_blocked(chat_id)
        self.calls.append({"method": "send_voice", "chat_id": chat_id, "voice": voice, **kwargs})
        return self._next_msg(chat_id)

    async def send_video_note(self, chat_id: int, video_note: str, **kwargs):
        self._check_blocked(chat_id)
        self.calls.append({"method": "send_video_note", "chat_id": chat_id, "video_note": video_note, **kwargs})
        return self._next_msg(chat_id)

    async def send_sticker(self, chat_id: int, sticker: str, **kwargs):
        self._check_blocked(chat_id)
        self.calls.append({"method": "send_sticker", "chat_id": chat_id, "sticker": sticker, **kwargs})
        return self._next_msg(chat_id)

    async def send_animation(self, chat_id: int, animation: str, **kwargs):
        self._check_blocked(chat_id)
        self.calls.append({"method": "send_animation", "chat_id": chat_id, "animation": animation, **kwargs})
        return self._next_msg(chat_id)

    async def send_location(self, chat_id: int, latitude: float, longitude: float, **kwargs):
        self._check_blocked(chat_id)
        self.calls.append({"method": "send_location", "chat_id": chat_id, "latitude": latitude, "longitude": longitude, **kwargs})
        return self._next_msg(chat_id)

    async def send_venue(self, chat_id: int, latitude: float, longitude: float, title: str, address: str, **kwargs):
        self._check_blocked(chat_id)
        self.calls.append({"method": "send_venue", "chat_id": chat_id, "title": title, **kwargs})
        return self._next_msg(chat_id)

    async def send_contact(self, chat_id: int, phone_number: str, first_name: str, **kwargs):
        self._check_blocked(chat_id)
        self.calls.append({"method": "send_contact", "chat_id": chat_id, "phone_number": phone_number, **kwargs})
        return self._next_msg(chat_id)

    async def send_media_group(self, chat_id: int, media: List[Any], **kwargs):
        self._check_blocked(chat_id)
        self.calls.append({"method": "send_media_group", "chat_id": chat_id, "count": len(media), **kwargs})
        return [self._next_msg(chat_id) for _ in media]

    async def edit_message_text(self, chat_id: int, message_id: int, text: str, **kwargs):
        self.calls.append({"method": "edit_message_text", "chat_id": chat_id, "message_id": message_id, **kwargs})
        return self._next_msg(chat_id)

    async def pin_chat_message(self, chat_id: int, message_id: int, **kwargs):
        self.calls.append({"method": "pin_chat_message", "chat_id": chat_id, "message_id": message_id})

    async def close_forum_topic(self, chat_id: int, message_thread_id: int):
        self.calls.append({"method": "close_forum_topic", "chat_id": chat_id, "message_thread_id": message_thread_id})

    async def reopen_forum_topic(self, chat_id: int, message_thread_id: int):
        self.calls.append({"method": "reopen_forum_topic", "chat_id": chat_id, "message_thread_id": message_thread_id})


@pytest.fixture
def repo() -> FakeRepository:
    return FakeRepository()


@pytest.fixture
def owner_id() -> int:
    return 100001


@pytest.fixture
def forum_group_id() -> int:
    return -100999888777
