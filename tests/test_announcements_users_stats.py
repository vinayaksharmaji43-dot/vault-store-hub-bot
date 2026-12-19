"""Tests for Announcements, User Management, Live Statistics, and Secret Redaction."""

from datetime import datetime, timedelta, timezone
import logging

import pytest

from services.admin_service import AdminService, PermissionDeniedError
from services.announcement_service import AnnouncementService
from services.stats_service import StatsService
from services.user_service import UserService
from tests.conftest import FakeBot
from utils.logging_setup import SecretRedactingFilter


@pytest.mark.asyncio
async def test_announcements_broadcast_stats_and_scheduler(repo, owner_id):
    admin_svc = AdminService(repo, owner_id)
    await admin_svc.bootstrap_owner()
    ann_svc = AnnouncementService(repo, admin_svc)

    await repo.upsert_user(7001, "u1", "U1", None, "en")
    await repo.upsert_user(7002, "u2", "U2", None, "en")
    await repo.upsert_user(7003, "u3", "U3", None, "en")

    # User 7003 blocked the bot in Telegram
    bot = FakeBot(blocked_user_ids={7003})

    ann = await ann_svc.create_announcement(
        actor_id=owner_id,
        title="Launch Day",
        body="Welcome to VAULT STORE!",
        is_pinned=True,
    )
    stats = await ann_svc.broadcast_announcement(bot, owner_id, ann["id"])
    assert stats["total_targets"] == 3
    assert stats["sent_count"] == 2
    assert stats["blocked_count"] == 1
    assert stats["failed_count"] == 0

    # Scheduled announcement due in the past
    sched = await ann_svc.create_announcement(
        actor_id=owner_id,
        title="Scheduled Update",
        body="Auto-delivered!",
    )
    await ann_svc.schedule_announcement(
        owner_id, sched["id"], datetime.now(timezone.utc) - timedelta(minutes=1)
    )
    processed = await ann_svc.process_due_scheduled(bot, owner_id)
    assert processed == 1


@pytest.mark.asyncio
async def test_user_management_and_real_statistics(repo, owner_id):
    admin_svc = AdminService(repo, owner_id)
    await admin_svc.bootstrap_owner()
    user_svc = UserService(repo, admin_svc, owner_id)
    stats_svc = StatsService(repo, admin_svc)

    await repo.upsert_user(8001, "alpha_user", "Alpha", None, "en")
    await repo.upsert_user(8002, "beta_user", "Beta", None, "en")

    # Search by username and ID
    by_name = await user_svc.search_users(owner_id, "@alpha_user")
    assert len(by_name) == 1 and by_name[0]["user_id"] == 8001

    by_id = await user_svc.search_users(owner_id, "8002")
    assert len(by_id) == 1 and by_id[0]["username"] == "beta_user"

    # Block user
    await user_svc.set_blocked(owner_id, 8002, is_blocked=True, reason="Spam")
    # Cannot block owner
    with pytest.raises(PermissionDeniedError):
        await user_svc.set_blocked(owner_id, owner_id, is_blocked=True)

    # Real database statistics
    s = await stats_svc.get_dashboard_stats(owner_id)
    assert s["total_users"] == 2
    assert s["active_users"] == 1
    assert s["blocked_users"] == 1
    assert s["total_admins"] == 1


def test_secret_redacting_log_filter():
    flt = SecretRedactingFilter()
    rec = logging.LogRecord(
        name="test",
        level=logging.INFO,
        pathname=__file__,
        lineno=1,
        msg="Token 123456789:ABCDEFGHIJKLMNOPQRSTUVWXYZ123456789 and postgresql://postgres:SuperSecretPass@db.supabase.co:5432/postgres",
        args=(),
        exc_info=None,
    )
    flt.filter(rec)
    assert "SuperSecretPass" not in rec.msg
    assert "ABCDEFGHIJKLMNOPQRSTUVWXYZ123456789" not in rec.msg
    assert "[REDACTED_BOT_TOKEN]" in rec.msg
    assert "[REDACTED_PASSWORD]" in rec.msg
