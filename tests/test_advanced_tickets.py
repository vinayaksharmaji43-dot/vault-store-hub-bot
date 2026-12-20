"""Comprehensive tests for permanent topic mappings, ticket raising, admin controls, and analytics."""

import asyncio

import pytest

from services.admin_service import AdminService
from services.issue_category_service import IssueCategoryService
from services.project_service import ProjectService
from services.stats_service import StatsService
from services.support_service import SupportService
from tests.test_support_sync import _make_msg


@pytest.mark.asyncio
async def test_all_nine_permanent_topic_and_ticket_scenarios(repo, owner_id, forum_group_id):
    from tests.conftest import FakeBot

    admin_svc = AdminService(repo, owner_id)
    await admin_svc.bootstrap_owner()
    proj_svc = ProjectService(repo, admin_svc)
    icat_svc = IssueCategoryService(repo, admin_svc)
    sup_svc = SupportService(repo, admin_svc, forum_group_id)
    stats_svc = StatsService(repo, admin_svc)
    bot = FakeBot()

    site_a = await proj_svc.create_project(
        actor_id=owner_id,
        category_id=2,
        name="Vault Site A",
        short_desc="Website A",
        detailed_info="",
        features=[],
        website_url="https://a.vault.store",
    )
    site_b = await proj_svc.create_project(
        actor_id=owner_id,
        category_id=2,
        name="Vault Site B",
        short_desc="Website B",
        detailed_info="",
        features=[],
        website_url="https://b.vault.store",
    )
    cat = await icat_svc.get_category(1)
    user = await repo.upsert_user(7001, "alice", "Alice", None, "en")

    # 1. User raises the first ticket -> one topic is created
    t1 = await sup_svc.raise_ticket(
        bot=bot,
        user=user,
        product=site_a,
        issue_category=cat,
        description="Site A OTP not arriving",
        attachments=[{"file_id": "photo_otp_1", "file_type": "photo", "caption": "Screenshot"}],
    )
    topic_creations = [c for c in bot.calls if c["method"] == "create_forum_topic"]
    assert len(topic_creations) == 1
    thread_a = t1["forum_thread_id"]

    # 2. User raises another ticket for the same website -> existing topic is reused
    t2 = await sup_svc.raise_ticket(
        bot=bot,
        user=user,
        product=site_a,
        issue_category=cat,
        description="Second issue on Site A",
    )
    topic_creations = [c for c in bot.calls if c["method"] == "create_forum_topic"]
    assert len(topic_creations) == 1
    assert t2["forum_thread_id"] == thread_a
    assert t2["ticket_code"] != t1["ticket_code"]

    # 3. Admin closes the topic -> user raises another ticket -> existing topic is reopened & reused
    await sup_svc.change_ticket_status(bot, t2["id"], "closed", actor_id=owner_id)
    t3 = await sup_svc.raise_ticket(
        bot=bot,
        user=user,
        product=site_a,
        issue_category=cat,
        description="Third issue after topic closed",
    )
    assert t3["forum_thread_id"] == thread_a
    assert any(
        c["method"] == "reopen_forum_topic" and c["message_thread_id"] == thread_a
        for c in bot.calls
    )
    assert len([c for c in bot.calls if c["method"] == "create_forum_topic"]) == 1

    # 4. User raises a ticket for a different website -> a separate topic is created
    t4 = await sup_svc.raise_ticket(
        bot=bot,
        user=user,
        product=site_b,
        issue_category=cat,
        description="Issue on Site B",
    )
    assert t4["forum_thread_id"] != thread_a
    assert len([c for c in bot.calls if c["method"] == "create_forum_topic"]) == 2

    # 5. Two tickets submitted simultaneously for same new user+product -> no duplicate topic
    user2 = await repo.upsert_user(7002, "bob", "Bob", None, "en")
    conc_1, conc_2 = await asyncio.gather(
        sup_svc.raise_ticket(bot=bot, user=user2, product=site_a, issue_category=cat, description="Race 1"),
        sup_svc.raise_ticket(bot=bot, user=user2, product=site_a, issue_category=cat, description="Race 2"),
    )
    assert conc_1["forum_thread_id"] == conc_2["forum_thread_id"]
    assert conc_1["ticket_code"] != conc_2["ticket_code"]
    assert len([c for c in bot.calls if c["method"] == "create_forum_topic"]) == 3

    # 6. Admin replies in topic -> correct customer receives the message
    admin_reply = _make_msg(
        message_id=900,
        chat_id=forum_group_id,
        user_id=owner_id,
        thread_id=t4["forum_thread_id"],
        text="We are checking Site B for you.",
    )
    assert await sup_svc.forward_admin_reply(bot, admin_reply, owner_id) is True
    assert any(
        c["method"] == "send_message"
        and c["chat_id"] == user["user_id"]
        and "checking Site B" in (c.get("text") or "")
        for c in bot.calls
    )

    # 7. User replies -> message reaches the correct admin topic
    user_reply = _make_msg(
        message_id=901,
        chat_id=user["user_id"],
        user_id=user["user_id"],
        text="Thanks, here is more info!",
    )
    forwarded_tkt = await sup_svc.forward_user_message(bot, user_reply, user)
    assert forwarded_tkt is not None
    assert any(
        c["method"] == "send_message"
        and c["chat_id"] == forum_group_id
        and c["message_thread_id"] == forwarded_tkt["forum_thread_id"]
        and "more info" in (c.get("text") or "")
        for c in bot.calls
    )

    # 8. Admin resolves a ticket -> status updates correctly & history preserved
    resolved = await sup_svc.change_ticket_status(bot, t4["id"], "resolved", actor_id=owner_id)
    assert resolved is not None and resolved["status"] == "resolved"
    history = await repo.list_ticket_status_history(t4["id"])
    assert [h["new_status"] for h in history] == ["open", "resolved"]

    # 9. User raises a new issue after resolution -> new ticket ID, same permanent topic
    t5 = await sup_svc.raise_ticket(
        bot=bot,
        user=user,
        product=site_b,
        issue_category=cat,
        description="New issue on Site B after earlier ticket resolved",
    )
    assert t5["ticket_code"] != t4["ticket_code"]
    assert t5["forum_thread_id"] == t4["forum_thread_id"]
    # Old resolved ticket history is NOT deleted
    assert (await repo.get_ticket_by_id(t4["id"]))["status"] == "resolved"

    # Admin analytics check
    stats = await stats_svc.get_dashboard_stats(owner_id)
    assert stats["total_tickets"] >= 7
    assert stats["resolved_tickets"] >= 1
    assert stats["avg_resolution_seconds"] is not None
    assert len(stats["tickets_by_product"]) >= 2
    assert len(stats["tickets_by_category"]) >= 1


@pytest.mark.asyncio
async def test_issue_category_crud_and_admin_assignment(repo, owner_id, forum_group_id):
    from tests.conftest import FakeBot

    admin_svc = AdminService(repo, owner_id)
    await admin_svc.bootstrap_owner()
    icat_svc = IssueCategoryService(repo, admin_svc)
    sup_svc = SupportService(repo, admin_svc, forum_group_id)
    bot = FakeBot()

    created = await icat_svc.create_category(owner_id, "Refund Request", icon="💸")
    assert created["name"] == "Refund Request"
    updated = await icat_svc.update_category(owner_id, created["id"], {"name": "Refund & Billing"})
    assert updated is not None and updated["name"] == "Refund & Billing"
    toggled = await icat_svc.toggle_category(owner_id, created["id"])
    assert toggled is not None and toggled["is_active"] is False
    assert await icat_svc.delete_category(owner_id, created["id"]) is True

    # Admin assignment
    user = await repo.upsert_user(7010, "zoe", "Zoe", None, "en")
    tkt = await sup_svc.raise_ticket(bot=bot, user=user, description="Need help")
    assigned = await sup_svc.assign_admin(bot, tkt["id"], owner_id, actor_id=owner_id)
    assert assigned is not None and assigned["assigned_admin_id"] == owner_id
