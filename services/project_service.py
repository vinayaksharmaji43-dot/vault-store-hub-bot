"""Project directory and category management service."""

from typing import Any, Dict, List, Optional

from database.repositories import Repository
from services.admin_service import AdminService


class ProjectService:
    """Handles project directory queries and admin CRUD with logging."""

    def __init__(self, repo: Repository, admin_service: AdminService) -> None:
        self.repo = repo
        self.admin_service = admin_service

    async def list_categories(self) -> List[Dict[str, Any]]:
        return await self.repo.list_categories(active_only=True)

    async def get_category(self, category_id: int) -> Optional[Dict[str, Any]]:
        return await self.repo.get_category(category_id)

    async def list_projects(
        self,
        category_id: Optional[int] = None,
        enabled_only: bool = True,
        project_type: Optional[str] = None,
        page: int = 0,
        per_page: int = 8,
    ) -> tuple[List[Dict[str, Any]], int]:
        total = await self.repo.count_projects(
            category_id=category_id, enabled_only=enabled_only, project_type=project_type
        )
        items = await self.repo.list_projects(
            category_id=category_id,
            enabled_only=enabled_only,
            project_type=project_type,
            offset=page * per_page,
            limit=per_page,
        )
        return items, total

    async def search_projects(self, keyword: str, enabled_only: bool = True) -> List[Dict[str, Any]]:
        return await self.repo.search_projects(keyword=keyword, enabled_only=enabled_only)

    async def get_project(self, project_id: int) -> Optional[Dict[str, Any]]:
        return await self.repo.get_project(project_id)

    async def create_project(
        self,
        actor_id: int,
        category_id: int,
        name: str,
        short_desc: str,
        detailed_info: str,
        features: List[str],
        image_file_id: Optional[str] = None,
        image_url: Optional[str] = None,
        bot_url: Optional[str] = None,
        website_url: Optional[str] = None,
        custom_links: Optional[List[Dict[str, str]]] = None,
    ) -> Dict[str, Any]:
        await self.admin_service.require_permission(actor_id, "manage_projects")
        proj = await self.repo.create_project(
            category_id=category_id,
            name=name,
            short_desc=short_desc,
            detailed_info=detailed_info,
            features=features,
            image_file_id=image_file_id,
            image_url=image_url,
            bot_url=bot_url,
            website_url=website_url,
            custom_links=custom_links,
            created_by=actor_id,
        )
        await self.repo.log_activity(
            admin_id=actor_id,
            action="project_created",
            target_type="project",
            target_id=str(proj["id"]),
            details={"name": name},
        )
        return proj

    async def update_project_field(
        self, actor_id: int, project_id: int, field: str, value: Any
    ) -> Optional[Dict[str, Any]]:
        await self.admin_service.require_permission(actor_id, "manage_projects")
        proj = await self.repo.update_project_field(project_id, field, value)
        if proj:
            await self.repo.log_activity(
                admin_id=actor_id,
                action="project_updated",
                target_type="project",
                target_id=str(project_id),
                details={"field": field},
            )
        return proj

    async def toggle_project(self, actor_id: int, project_id: int) -> Optional[Dict[str, Any]]:
        await self.admin_service.require_permission(actor_id, "manage_projects")
        proj = await self.repo.get_project(project_id)
        if not proj:
            return None
        new_state = not bool(proj["is_enabled"])
        updated = await self.repo.update_project_field(project_id, "is_enabled", new_state)
        await self.repo.log_activity(
            admin_id=actor_id,
            action="project_toggled",
            target_type="project",
            target_id=str(project_id),
            details={"is_enabled": new_state},
        )
        return updated

    async def delete_project(self, actor_id: int, project_id: int) -> bool:
        await self.admin_service.require_permission(actor_id, "manage_projects")
        proj = await self.repo.get_project(project_id)
        deleted = await self.repo.delete_project(project_id)
        if deleted:
            await self.repo.log_activity(
                admin_id=actor_id,
                action="project_deleted",
                target_type="project",
                target_id=str(project_id),
                details={"name": proj["name"] if proj else ""},
            )
        return deleted
