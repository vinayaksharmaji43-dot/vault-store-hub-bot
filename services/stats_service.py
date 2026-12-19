"""Real-time statistics and activity log service."""

from typing import Any, Dict, List, Optional

from database.repositories import Repository
from services.admin_service import AdminService


class StatsService:
    """Provides real-database statistics and audit log queries."""

    def __init__(self, repo: Repository, admin_service: AdminService) -> None:
        self.repo = repo
        self.admin_service = admin_service

    async def get_dashboard_stats(self, actor_id: int) -> Dict[str, Any]:
        await self.admin_service.require_permission(actor_id, "view_stats")
        return await self.repo.get_dashboard_stats()

    async def list_logs(
        self,
        actor_id: int,
        target_admin_id: Optional[int] = None,
        page: int = 0,
        per_page: int = 12,
    ) -> List[Dict[str, Any]]:
        await self.admin_service.require_permission(actor_id, "view_logs")
        return await self.repo.list_activity_logs(
            admin_id=target_admin_id, offset=page * per_page, limit=per_page
        )
