"""Sliding-window rate limiting and anti-spam middleware."""

from collections import defaultdict, deque
import time
from typing import Any, Awaitable, Callable, Deque, Dict

from aiogram import BaseMiddleware
from aiogram.types import CallbackQuery, Message, TelegramObject, User


class ThrottleMiddleware(BaseMiddleware):
    """Limits message/callback frequency per non-admin user."""

    def __init__(self, max_messages: int = 12, window_seconds: int = 10) -> None:
        self.max_messages = max_messages
        self.window_seconds = window_seconds
        self._buckets: Dict[int, Deque[float]] = defaultdict(deque)
        self._warned_until: Dict[int, float] = {}

    async def __call__(
        self,
        handler: Callable[[TelegramObject, Dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: Dict[str, Any],
    ) -> Any:
        tg_user: User | None = data.get("event_from_user")
        if tg_user is None or tg_user.is_bot:
            return await handler(event, data)

        # Exempt admins and owner from user rate limit
        if data.get("is_admin"):
            return await handler(event, data)

        # Do not drop media group items (albums send multiple messages at once)
        if isinstance(event, Message) and event.media_group_id:
            return await handler(event, data)

        now = time.monotonic()
        bucket = self._buckets[tg_user.id]
        cutoff = now - self.window_seconds
        while bucket and bucket[0] < cutoff:
            bucket.popleft()

        if len(bucket) >= self.max_messages:
            warned_until = self._warned_until.get(tg_user.id, 0.0)
            if now > warned_until:
                self._warned_until[tg_user.id] = now + self.window_seconds
                if isinstance(event, CallbackQuery):
                    await event.answer("⏳ Too many requests. Please slow down.", show_alert=True)
                elif isinstance(event, Message) and event.chat.type == "private":
                    await event.answer(
                        "⏳ <b>Slow down</b> — you are sending messages too quickly. "
                        "Please wait a few seconds.",
                        parse_mode="HTML",
                    )
            return None

        bucket.append(now)
        return await handler(event, data)
