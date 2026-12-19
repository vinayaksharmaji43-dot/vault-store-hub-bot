"""User management service for admins."""

from typing import Any, Dict, List, Optional, Tuple

from database.repositories import Repository
from services.admin_service import AdminService, PermissionDeniedError


class UserService:
    """Handles user search, profiles, blocking/unblocking, and ticket history."""

    def __init__(self, repo: Repository, admin_service: AdminService, owner_id: int) -> None:
        self.repo = repo
        self.admin_service = admin_service
        self.owner_id = owner_id

    async def list_users(
        self, actor_id: int, page: int = 0, per_page: int = 8
    ) -> Tuple[List[Dict[str, Any]], int]:
        await self.admin_service.require_permission(actor_id, "manage_users")
        total = await self.repo.count_users()
        users = await self.repo.list_users(offset=page * per_page, limit=per_page)
        return users, total

    async def search_users(self, actor_id: int, query_text: str) -> List[Dict[str, Any]]:
        await self.admin_service.require_permission(actor_id, "manage_users")
        return await self.repo.search_users(query_text)

    async def get_user_profile(
        self, actor_id: int, target_user_id: int
    ) -> Optional[Dict[str, Any]]:
        await self.admin_service.require_permission(actor_id, "manage_users")
        return await self.repo.get_user(target_user_id)

    async def get_user_tickets(
        self, actor_id: int, target_user_id: int
    ) -> List[Dict[str, Any]]:
        await self.admin_service.require_permission(actor_id, "view_customer_details")
        return await self.repo.list_user_tickets(target_user_id)

    async def set_blocked(
        self, actor_id: int, target_user_id: int, is_blocked: bool, reason: Optional[str] = None
    ) -> Optional[Dict[str, Any]]:
        await self.admin_service.require_permission(actor_id, "manage_users")
        if target_user_id == self.owner_id:
            raise PermissionDeniedError("Cannot block the Owner.")
        target_admin = await self.repo.get_admin(target_user_id)
        if target_admin and actor_id != self.owner_id:
            raise PermissionDeniedError("Only the Owner can block an administrator.")

        updated = await self.repo.set_user_blocked(target_user_id, is_blocked, reason=reason)
        if updated:
            await self.repo.log_activity(
                admin_id=actor_id,
                action="user_blocked" if is_blocked else "user_unblocked",
                target_type="user",
                target_id=str(target_user_id),
                details={"reason": reason} if is_blocked else {},
            )
        return updated
