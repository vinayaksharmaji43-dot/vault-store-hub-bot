"""Unified Telegram media extraction and forwarding helpers across all message types."""

from typing import Any, Dict, List, Optional

from aiogram import Bot
from aiogram.types import (
    InputMediaAudio,
    InputMediaDocument,
    InputMediaPhoto,
    InputMediaVideo,
    Message,
)


def detect_message_type(message: Message) -> str:
    """Return canonical message type string for a Telegram Message."""
    if message.photo:
        return "photo"
    if message.video:
        return "video"
    if message.document:
        return "document"
    if message.audio:
        return "audio"
    if message.voice:
        return "voice"
    if message.video_note:
        return "video_note"
    if message.sticker:
        return "sticker"
    if message.animation:
        return "animation"
    if message.venue:
        return "venue"
    if message.location:
        return "location"
    if message.contact:
        return "contact"
    if message.text:
        return "text"
    return "unsupported"


def extract_preview_text(message: Message) -> str:
    """Extract a short text preview for logging and message mapping."""
    if message.text:
        return message.text[:200]
    if message.caption:
        return message.caption[:200]
    return f"[{detect_message_type(message)}]"


def _safe_html_content(message: Message) -> Optional[str]:
    """Return HTML-formatted text or caption if present."""
    if message.text:
        return message.html_text
    if message.caption:
        return message.html_text
    return None


def build_input_media(message: Message, override_caption: Optional[str] = None) -> Optional[Any]:
    """Convert a single album item Message into an aiogram InputMedia object."""
    caption = override_caption if override_caption is not None else (message.html_text if message.caption else None)
    parse_mode = "HTML" if caption else None

    if message.photo:
        return InputMediaPhoto(
            media=message.photo[-1].file_id,
            caption=caption,
            parse_mode=parse_mode,
        )
    if message.video:
        return InputMediaVideo(
            media=message.video.file_id,
            caption=caption,
            parse_mode=parse_mode,
        )
    if message.document:
        return InputMediaDocument(
            media=message.document.file_id,
            caption=caption,
            parse_mode=parse_mode,
        )
    if message.audio:
        return InputMediaAudio(
            media=message.audio.file_id,
            caption=caption,
            parse_mode=parse_mode,
        )
    return None


async def relay_single_message(
    bot: Bot,
    source: Message,
    target_chat_id: int,
    message_thread_id: Optional[int] = None,
    reply_to_message_id: Optional[int] = None,
    prefix_html: str = "",
) -> Message:
    """
    Send a single Telegram message (any supported type) to target_chat_id
    preserving captions, formatting, and reply threading.
    """
    html_content = _safe_html_content(source)
    msg_type = detect_message_type(source)

    def _combine_text(base: Optional[str]) -> Optional[str]:
        if prefix_html and base:
            return f"{prefix_html}\n{base}"
        if prefix_html:
            return prefix_html
        return base

    kwargs: Dict[str, Any] = {
        "chat_id": target_chat_id,
    }
    if message_thread_id is not None:
        kwargs["message_thread_id"] = message_thread_id
    if reply_to_message_id is not None:
        kwargs["reply_to_message_id"] = reply_to_message_id

    if msg_type == "text":
        return await bot.send_message(
            text=_combine_text(html_content) or "",
            parse_mode="HTML",
            disable_web_page_preview=True,
            **kwargs,
        )
    if msg_type == "photo" and source.photo:
        cap = _combine_text(html_content)
        return await bot.send_photo(
            photo=source.photo[-1].file_id,
            caption=cap,
            parse_mode="HTML" if cap else None,
            **kwargs,
        )
    if msg_type == "video" and source.video:
        cap = _combine_text(html_content)
        return await bot.send_video(
            video=source.video.file_id,
            caption=cap,
            parse_mode="HTML" if cap else None,
            **kwargs,
        )
    if msg_type == "document" and source.document:
        cap = _combine_text(html_content)
        return await bot.send_document(
            document=source.document.file_id,
            caption=cap,
            parse_mode="HTML" if cap else None,
            **kwargs,
        )
    if msg_type == "audio" and source.audio:
        cap = _combine_text(html_content)
        return await bot.send_audio(
            audio=source.audio.file_id,
            caption=cap,
            parse_mode="HTML" if cap else None,
            **kwargs,
        )
    if msg_type == "voice" and source.voice:
        cap = _combine_text(html_content)
        return await bot.send_voice(
            voice=source.voice.file_id,
            caption=cap,
            parse_mode="HTML" if cap else None,
            **kwargs,
        )
    if msg_type == "video_note" and source.video_note:
        return await bot.send_video_note(
            video_note=source.video_note.file_id,
            **kwargs,
        )
    if msg_type == "sticker" and source.sticker:
        return await bot.send_sticker(
            sticker=source.sticker.file_id,
            **kwargs,
        )
    if msg_type == "animation" and source.animation:
        cap = _combine_text(html_content)
        return await bot.send_animation(
            animation=source.animation.file_id,
            caption=cap,
            parse_mode="HTML" if cap else None,
            **kwargs,
        )
    if msg_type == "venue" and source.venue:
        return await bot.send_venue(
            latitude=source.venue.location.latitude,
            longitude=source.venue.location.longitude,
            title=source.venue.title,
            address=source.venue.address,
            foursquare_id=source.venue.foursquare_id,
            foursquare_type=source.venue.foursquare_type,
            **kwargs,
        )
    if msg_type == "location" and source.location:
        return await bot.send_location(
            latitude=source.location.latitude,
            longitude=source.location.longitude,
            horizontal_accuracy=source.location.horizontal_accuracy,
            **kwargs,
        )
    if msg_type == "contact" and source.contact:
        return await bot.send_contact(
            phone_number=source.contact.phone_number,
            first_name=source.contact.first_name,
            last_name=source.contact.last_name,
            vcard=source.contact.vcard,
            **kwargs,
        )

    # Fallback: copy_message for any other Telegram-supported content
    return await bot.copy_message(
        chat_id=target_chat_id,
        from_chat_id=source.chat.id,
        message_id=source.message_id,
        message_thread_id=message_thread_id,
        reply_to_message_id=reply_to_message_id,
    )  # type: ignore[return-value]


async def relay_media_group(
    bot: Bot,
    messages: List[Message],
    target_chat_id: int,
    message_thread_id: Optional[int] = None,
    reply_to_message_id: Optional[int] = None,
    prefix_html: str = "",
) -> List[Message]:
    """Send a buffered media album as a single media group."""
    media_items: List[Any] = []
    for idx, msg in enumerate(messages):
        cap = None
        if idx == 0:
            base_cap = msg.html_text if msg.caption else None
            if prefix_html and base_cap:
                cap = f"{prefix_html}\n{base_cap}"
            elif prefix_html:
                cap = prefix_html
            elif base_cap:
                cap = base_cap
        item = build_input_media(msg, override_caption=cap)
        if item is not None:
            media_items.append(item)

    if not media_items:
        sent: List[Message] = []
        for msg in messages:
            sent.append(
                await relay_single_message(
                    bot=bot,
                    source=msg,
                    target_chat_id=target_chat_id,
                    message_thread_id=message_thread_id,
                    reply_to_message_id=reply_to_message_id,
                    prefix_html=prefix_html,
                )
            )
        return sent

    kwargs: Dict[str, Any] = {
        "chat_id": target_chat_id,
        "media": media_items,
    }
    if message_thread_id is not None:
        kwargs["message_thread_id"] = message_thread_id
    if reply_to_message_id is not None:
        kwargs["reply_to_message_id"] = reply_to_message_id

    return await bot.send_media_group(**kwargs)
