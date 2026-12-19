"""Async Supabase Storage (Object Bucket) client for persistent media & file hosting."""

import io
import logging
from typing import Optional
import uuid

from aiogram import Bot
import aiohttp

logger = logging.getLogger(__name__)


class SupabaseStorageService:
    """Uploads and deletes media files in Supabase Storage via async REST API."""

    def __init__(
        self,
        supabase_url: str = "",
        service_role_key: str = "",
        bucket: str = "vault-media",
    ) -> None:
        self.supabase_url = supabase_url.rstrip("/")
        self.service_role_key = service_role_key.strip()
        self.bucket = bucket.strip() or "vault-media"

    @property
    def is_configured(self) -> bool:
        return bool(self.supabase_url and self.service_role_key)

    def public_url(self, object_path: str) -> str:
        clean_path = object_path.lstrip("/")
        return f"{self.supabase_url}/storage/v1/object/public/{self.bucket}/{clean_path}"

    async def upload_bytes(
        self,
        data: bytes,
        folder: str,
        filename: str,
        content_type: str = "application/octet-stream",
    ) -> Optional[str]:
        """Upload raw bytes to Supabase Storage and return the public URL."""
        if not self.is_configured:
            return None

        object_path = f"{folder.strip('/')}/{uuid.uuid4().hex}_{filename}"
        endpoint = f"{self.supabase_url}/storage/v1/object/{self.bucket}/{object_path}"
        headers = {
            "Authorization": f"Bearer {self.service_role_key}",
            "apikey": self.service_role_key,
            "Content-Type": content_type,
            "x-upsert": "true",
        }

        try:
            async with aiohttp.ClientSession() as session:
                async with session.post(endpoint, data=data, headers=headers, timeout=30) as resp:
                    if resp.status in (200, 201):
                        return self.public_url(object_path)
                    body = await resp.text()
                    logger.warning(
                        "Supabase Storage upload failed (%s): %s", resp.status, body[:300]
                    )
                    return None
        except Exception as exc:
            logger.warning("Supabase Storage upload error: %s", exc)
            return None

    async def upload_telegram_file(
        self,
        bot: Bot,
        file_id: str,
        folder: str,
        filename: str,
        content_type: str = "application/octet-stream",
    ) -> Optional[str]:
        """Download a file from Telegram by file_id and upload it to Supabase Storage."""
        if not self.is_configured:
            return None
        try:
            buf = io.BytesIO()
            await bot.download(file_id, destination=buf)
            return await self.upload_bytes(
                data=buf.getvalue(),
                folder=folder,
                filename=filename,
                content_type=content_type,
            )
        except Exception as exc:
            logger.warning("Failed to mirror Telegram file %s to Supabase Storage: %s", file_id, exc)
            return None
