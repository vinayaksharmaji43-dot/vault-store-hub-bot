"""Tests for Supergroup Forum Support System: 2-way sync, all media types, reply mapping, close/reopen, and restart persistence."""

import asyncio
from types import SimpleNamespace

import pytest

from services.admin_service import DEFAULT_ROLE_PERMISSIONS, AdminService
from services.support_service import SupportService
from tests.conftest import FakeBot


def _make_msg(
    message_id: int,
    chat_id: int,
    user_id: int,
    is_bot: bool = False,
    thread_id: int | None = None,
    reply_to_id: int | None = None,
    text: str | None = None,
    caption: str | None = None,
    photo_id: str | None = None,
    video_id: str | None = None,
    document_id: str | None = None,
    audio_id: str | None = None,
    voice_id: str | None = None,
    video_note_id: str | None = None,
    sticker_id: str | None = None,
    animation_id: str | None = None,
    location: tuple[float, float] | None = None,
    contact: tuple[str, str] | None = None,
    media_group_id: str | None = None,
):
    reply_to = SimpleNamespace(message_id=reply_to_id) if reply_to_id else None
    replies = []

    async def _reply(msg_text, **kwargs):
        replies.append(msg_text)
        return SimpleNamespace(message_id=9999)

    return SimpleNamespace(
        message_id=message_id,
        chat=SimpleNamespace(id=chat_id),
        from_user=SimpleNamespace(id=user_id, is_bot=is_bot),
        message_thread_id=thread_id,
        reply_to_message=reply_to,
        text=text,
        caption=caption,
        html_text=text or caption,
        photo=[SimpleNamespace(file_id=photo_id)] if photo_id else None,
        video=SimpleNamespace(file_id=video_id) if video_id else None,
        document=SimpleNamespace(file_id=document_id) if document_id else None,
        audio=SimpleNamespace(file_id=audio_id) if audio_id else None,
        voice=SimpleNamespace(file_id=voice_id) if voice_id else None,
        video_note=SimpleNamespace(file_id=video_note_id) if video_note_id else None,
        sticker=SimpleNamespace(file_id=sticker_id) if sticker_id else None,
        animation=SimpleNamespace(file_id=animation_id) if animation_id else None,
        venue=None,
        location=(
            SimpleNamespace(latitude=location[0], longitude=location[1], horizontal_accuracy=None)
            if location
            else None
        ),
        contact=(
            SimpleNamespace(phone_number=contact[0], first_name=contact[1], last_name=None, vcard=None)
            if contact
            else None
        ),
        media_group_id=media_group_id,
        reply=_reply,
        _replies=replies,
    )


@pytest.mark.asyncio
async def test_ticket_creation_no_duplicates_and_multi_customer(repo, owner_id, forum_group_id):
    admin_svc = AdminService(repo, owner_id)
    await admin_svc.bootstrap_owner()
    sup_svc = SupportService(repo, admin_svc, forum_group_id)
    bot = FakeBot()

    u1 = await repo.upsert_user(5001, "alice", "Alice", None, "en")
    u2 = await repo.upsert_user(5002, "bob", "Bob", None, "en")

    t1, created1 = await sup_svc.get_or_create_ticket(bot, u1)
    assert created1 is True
    assert t1["ticket_code"] == "TKT-1001"

    # Calling again does not create duplicate ticket
    t1_again, created1_again = await sup_svc.get_or_create_ticket(bot, u1)
    assert created1_again is False
    assert t1_again["id"] == t1["id"]

    # Second customer gets separate topic and ticket
    t2, created2 = await sup_svc.get_or_create_ticket(bot, u2)
    assert created2 is True
    assert t2["ticket_code"] == "TKT-1002"
    assert t2["forum_thread_id"] != t1["forum_thread_id"]


@pytest.mark.asyncio
async def test_two_way_all_media_reply_mapping_and_restart_persistence(repo, owner_id, forum_group_id):
    admin_svc = AdminService(repo, owner_id)
    await admin_svc.bootstrap_owner()
    support_admin_id = 6001
    await admin_svc.add_or_update_admin(
        owner_id, support_admin_id, "support_admin", DEFAULT_ROLE_PERMISSIONS["support_admin"]
    )

    sup_svc = SupportService(repo, admin_svc, forum_group_id)
    bot = FakeBot()
    user = await repo.upsert_user(5010, "charlie", "Charlie", None, "en")

    # Customer sends all supported message types
    test_messages = [
        _make_msg(1, 5010, 5010, text="<b>Hello support!</b>"),
        _make_msg(2, 5010, 5010, photo_id="photo_1", caption="Screenshot"),
        _make_msg(3, 5010, 5010, video_id="video_1", caption="Clip"),
        _make_msg(4, 5010, 5010, document_id="doc_1", caption="Invoice.pdf"),
        _make_msg(5, 5010, 5010, audio_id="audio_1"),
        _make_msg(6, 5010, 5010, voice_id="voice_1"),
        _make_msg(7, 5010, 5010, video_note_id="vnote_1"),
        _make_msg(8, 5010, 5010, sticker_id="sticker_1"),
        _make_msg(9, 5010, 5010, animation_id="gif_1"),
        _make_msg(10, 5010, 5010, location=(37.7749, -122.4194)),
        _make_msg(11, 5010, 5010, contact=("+15551234567", "Charlie")),
    ]

    ticket = None
    for m in test_messages:
        ticket = await sup_svc.forward_user_message(bot, m, user)
    assert ticket is not None

    # Duplicate message ID must not be forwarded again
    dup_res = await sup_svc.forward_user_message(bot, test_messages[0], user)
    assert dup_res is None

    # Media album forwarding
    alb1 = _make_msg(12, 5010, 5010, photo_id="alb_p1", caption="Album cap", media_group_id="grp1")
    alb2 = _make_msg(13, 5010, 5010, photo_id="alb_p2", media_group_id="grp1")
    await sup_svc.forward_user_message(bot, alb1, user)
    await sup_svc.forward_user_message(bot, alb2, user)
    await asyncio.sleep(0.95)
    assert any(c["method"] == "send_media_group" and c["count"] == 2 for c in bot.calls)

    # Simulate bot restart by creating a fresh SupportService with same repo
    restarted_svc = SupportService(repo, admin_svc, forum_group_id)

    # Find forum message ID corresponding to user's message #1
    m1_map = await repo.get_mapping_by_user_msg(5010, 1)
    assert m1_map is not None

    # Authorized Support Admin replies to that older message
    admin_reply = _make_msg(
        message_id=700,
        chat_id=forum_group_id,
        user_id=support_admin_id,
        thread_id=ticket["forum_thread_id"],
        reply_to_id=m1_map["forum_message_id"],
        text="We received your message!",
    )
    delivered = await restarted_svc.forward_admin_reply(bot, admin_reply, support_admin_id)
    assert delivered is True

    # Verify reply_to_message_id mapped back to user_message_id=1
    last_send = [c for c in bot.calls if c["method"] == "send_message" and c["chat_id"] == 5010][-1]
    assert last_send["reply_to_message_id"] == 1

    # Unauthorized user in group topic is NOT forwarded
    intruder_msg = _make_msg(
        message_id=701,
        chat_id=forum_group_id,
        user_id=99999,
        thread_id=ticket["forum_thread_id"],
        text="Random group chatter",
    )
    assert await restarted_svc.forward_admin_reply(bot, intruder_msg, 99999) is False

    # Unrelated topic in group is NOT forwarded
    general_msg = _make_msg(
        message_id=702,
        chat_id=forum_group_id,
        user_id=owner_id,
        thread_id=999999,
        text="Internal staff chat",
    )
    assert await restarted_svc.forward_admin_reply(bot, general_msg, owner_id) is False


@pytest.mark.asyncio
async def test_closed_ticket_blocks_replies_until_reopened(repo, owner_id, forum_group_id):
    admin_svc = AdminService(repo, owner_id)
    await admin_svc.bootstrap_owner()
    sup_svc = SupportService(repo, admin_svc, forum_group_id)
    bot = FakeBot()
    user = await repo.upsert_user(5020, "dana", "Dana", None, "en")

    ticket, _ = await sup_svc.get_or_create_ticket(bot, user)
    await sup_svc.change_ticket_status(bot, ticket["id"], "closed", actor_id=owner_id)

    # Reply while closed -> blocked
    closed_reply = _make_msg(
        message_id=800,
        chat_id=forum_group_id,
        user_id=owner_id,
        thread_id=ticket["forum_thread_id"],
        text="Should not send",
    )
    assert await sup_svc.forward_admin_reply(bot, closed_reply, owner_id) is False
    assert len(closed_reply._replies) == 1
    assert "Closed" in closed_reply._replies[0]

    # Reopen -> reply succeeds
    await sup_svc.change_ticket_status(bot, ticket["id"], "open", actor_id=owner_id)
    open_reply = _make_msg(
        message_id=801,
        chat_id=forum_group_id,
        user_id=owner_id,
        thread_id=ticket["forum_thread_id"],
        text="Ticket is open again!",
    )
    assert await sup_svc.forward_admin_reply(bot, open_reply, owner_id) is True
