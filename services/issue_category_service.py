"""Issue category management service for customer ticket raising."""

import re
from typing import Any, Dict, List, Optional

from database.repositories import Repository
from services.admin_service import AdminService


def _slugify(name: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "_", name.strip().lower()).strip("_")
    return slug or "issue_category"


class IssueCategoryService:
    """Admin-managed issue categories for ticket creation."""

    def __init__(self, repo: Repository, admin_service: AdminService) -> None:
        self.repo = repo
        self.admin_service = admin_service

    async def list_categories(self, active_only: bool = True) -> List[Dict[str, Any]]:
        return await self.repo.list_issue_categories(active_only=active_only)

    async def get_category(self, category_id: int) -> Optional[Dict[str, Any]]:
        return await self.repo.get_issue_category(category_id)

    async def create_category(
        self,
        actor_id: int,
        name: str,
        icon: str = "🛠️",
        description: Optional[str] = None,
    ) -> Dict[str, Any]:
        await self.admin_service.require_permission(actor_id, "manage_tickets")
        existing = await self.repo.list_issue_categories(active_only=False)
        base_slug = _slugify(name)
        slug = base_slug
        taken = {c["slug"] for c in existing}
        idx = 2
        while slug in taken:
            slug = f"{base_slug}_{idx}"
            idx += 1
        cat = await self.repo.create_issue_category(
            slug=slug,
            name=name.strip(),
            icon=icon.strip() or "🛠️",
            description=description.strip() if description else None,
            sort_order=len(existing) + 1,
        )
        await self.repo.log_activity(
            admin_id=actor_id,
            action="issue_category_created",
            target_type="issue_category",
            target_id=str(cat["id"]),
            details={"name": cat["name"]},
        )
        return cat

    async def update_category(
        self, actor_id: int, category_id: int, fields: Dict[str, Any]
    ) -> Optional[Dict[str, Any]]:
        await self.admin_service.require_permission(actor_id, "manage_tickets")
        updated = await self.repo.update_issue_category(category_id, fields)
        if updated:
            await self.repo.log_activity(
                admin_id=actor_id,
                action="issue_category_updated",
                target_type="issue_category",
                target_id=str(category_id),
                details=fields,
            )
        return updated

    async def toggle_category(self, actor_id: int, category_id: int) -> Optional[Dict[str, Any]]:
        await self.admin_service.require_permission(actor_id, "manage_tickets")
        cat = await self.repo.get_issue_category(category_id)
        if not cat:
            return None
        return await self.update_category(
            actor_id, category_id, {"is_active": not cat.get("is_active", True)}
        )

    async def delete_category(self, actor_id: int, category_id: int) -> bool:
        await self.admin_service.require_permission(actor_id, "manage_tickets")
        ok = await self.repo.delete_issue_category(category_id)
        if ok:
            await self.repo.log_activity(
                admin_id=actor_id,
                action="issue_category_deleted",
                target_type="issue_category",
                target_id=str(category_id),
            )
        return ok
