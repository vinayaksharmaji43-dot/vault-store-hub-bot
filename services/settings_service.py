"""Bot settings and About Vault content management service."""

from typing import Dict

from database.repositories import Repository
from services.admin_service import AdminService


class SettingsService:
    """Reads and updates dynamic bot settings & About Vault fields."""

    def __init__(self, repo: Repository, admin_service: AdminService) -> None:
        self.repo = repo
        self.admin_service = admin_service

    async def get_all(self) -> Dict[str, str]:
        return await self.repo.get_all_settings()

    async def get(self, key: str, default: str = "") -> str:
        return await self.repo.get_setting(key, default)

    async def update_setting(self, actor_id: int, key: str, value: str) -> None:
        await self.admin_service.require_permission(actor_id, "manage_settings")
        await self.repo.set_setting(key, value, updated_by=actor_id)
        await self.repo.log_activity(
            admin_id=actor_id,
            action="bot_settings_updated",
            target_type="setting",
            target_id=key,
            details={"key": key},
        )
