"""Role-Based Access Control (RBAC) and admin management service."""

from typing import Any, Dict, List, Optional

from database.repositories import Repository

ALL_PERMISSIONS = [
    "manage_projects",
    "manage_announcements",
    "manage_tickets",
    "view_customer_details",
    "manage_users",
    "view_stats",
    "view_logs",
    "manage_settings",
    "manage_admins",
]

PERMISSION_LABELS: Dict[str, str] = {
    "manage_projects": "Manage Projects",
    "manage_announcements": "Manage Announcements",
    "manage_tickets": "Manage & Reply Tickets",
    "view_customer_details": "View Customer Details",
    "manage_users": "Manage Users (Block/Search)",
    "view_stats": "View Statistics",
    "view_logs": "View Activity Logs",
    "manage_settings": "Edit Bot & About Settings",
    "manage_admins": "Manage Admins (Owner Only)",
}

DEFAULT_ROLE_PERMISSIONS: Dict[str, Dict[str, bool]] = {
    "owner": {p: True for p in ALL_PERMISSIONS},
    "main_admin": {
        "manage_projects": True,
        "manage_announcements": True,
        "manage_tickets": True,
        "view_customer_details": True,
        "manage_users": True,
        "view_stats": True,
        "view_logs": True,
        "manage_settings": True,
        "manage_admins": False,
    },
    "support_admin": {
        "manage_projects": False,
        "manage_announcements": False,
        "manage_tickets": True,
        "view_customer_details": True,
        "manage_users": False,
        "view_stats": False,
        "view_logs": False,
        "manage_settings": False,
        "manage_admins": False,
    },
    "moderator": {
        "manage_projects": False,
        "manage_announcements": False,
        "manage_tickets": True,
        "view_customer_details": False,
        "manage_users": False,
        "view_stats": False,
        "view_logs": False,
        "manage_settings": False,
        "manage_admins": False,
    },
}


class PermissionDeniedError(Exception):
    """Raised when an actor attempts an unauthorized administrative action."""


class AdminService:
    """Handles server-side admin verification, role changes, and permissions."""

    def __init__(self, repo: Repository, owner_id: int) -> None:
        self.repo = repo
        self.owner_id = owner_id

    async def bootstrap_owner(self) -> None:
        """Ensure the configured OWNER_ID exists as owner in DB."""
        await self.repo.ensure_owner(self.owner_id)
        await self.repo.set_admin_permissions_bulk(
            self.owner_id, DEFAULT_ROLE_PERMISSIONS["owner"]
        )

    async def get_admin_with_permissions(self, user_id: int) -> Optional[Dict[str, Any]]:
        if user_id == self.owner_id:
            adm = await self.repo.get_admin(user_id)
            return {
                "user_id": user_id,
                "role": "owner",
                "is_active": True,
                "username": adm.get("username") if adm else None,
                "first_name": adm.get("first_name") if adm else "Owner",
                "permissions": dict(DEFAULT_ROLE_PERMISSIONS["owner"]),
            }

        adm = await self.repo.get_admin(user_id)
        if not adm:
            return None

        stored_perms = await self.repo.get_admin_permissions(user_id)
        role_defaults = DEFAULT_ROLE_PERMISSIONS.get(adm["role"], {})
        merged = {p: stored_perms.get(p, role_defaults.get(p, False)) for p in ALL_PERMISSIONS}
        merged["manage_admins"] = False  # Strictly Owner-only
        adm["permissions"] = merged
        return adm

    async def has_permission(self, user_id: int, permission: str) -> bool:
        if user_id == self.owner_id:
            return True
        adm = await self.get_admin_with_permissions(user_id)
        if not adm:
            return False
        if permission == "manage_admins":
            return False
        return bool(adm["permissions"].get(permission, False))

    async def require_permission(self, user_id: int, permission: str) -> Dict[str, Any]:
        """Server-side guard for every admin operation."""
        if user_id == self.owner_id:
            return await self.get_admin_with_permissions(user_id)  # type: ignore[return-value]
        adm = await self.get_admin_with_permissions(user_id)
        if not adm or permission == "manage_admins" or not adm["permissions"].get(permission, False):
            raise PermissionDeniedError(f"User {user_id} lacks permission '{permission}'")
        return adm

    async def require_owner(self, actor_id: int) -> None:
        if actor_id != self.owner_id:
            raise PermissionDeniedError("Only the Owner can perform this action.")

    async def list_admins(self) -> List[Dict[str, Any]]:
        return await self.repo.list_admins()

    async def add_or_update_admin(
        self,
        actor_id: int,
        target_user_id: int,
        role: str,
        permissions: Dict[str, bool],
    ) -> Dict[str, Any]:
        await self.require_owner(actor_id)
        if target_user_id == self.owner_id:
            raise PermissionDeniedError("Cannot modify or demote the Owner.")
        if role not in ("main_admin", "support_admin", "moderator"):
            raise ValueError(f"Invalid assignable role: {role}")

        sanitized = {p: bool(permissions.get(p, False)) for p in ALL_PERMISSIONS}
        sanitized["manage_admins"] = False

        adm = await self.repo.upsert_admin(target_user_id, role, added_by=actor_id)
        await self.repo.set_admin_permissions_bulk(target_user_id, sanitized)
        await self.repo.log_activity(
            admin_id=actor_id,
            action="admin_added_or_updated",
            target_type="admin",
            target_id=str(target_user_id),
            details={"role": role, "permissions": sanitized},
        )
        return adm

    async def change_role(self, actor_id: int, target_user_id: int, new_role: str) -> Dict[str, Any]:
        await self.require_owner(actor_id)
        if target_user_id == self.owner_id:
            raise PermissionDeniedError("Cannot change or demote the Owner.")
        if new_role not in ("main_admin", "support_admin", "moderator"):
            raise ValueError(f"Invalid role: {new_role}")

        adm = await self.repo.upsert_admin(target_user_id, new_role, added_by=actor_id)
        await self.repo.set_admin_permissions_bulk(
            target_user_id, DEFAULT_ROLE_PERMISSIONS[new_role]
        )
        await self.repo.log_activity(
            admin_id=actor_id,
            action="admin_role_changed",
            target_type="admin",
            target_id=str(target_user_id),
            details={"new_role": new_role},
        )
        return adm

    async def update_permissions(
        self, actor_id: int, target_user_id: int, permissions: Dict[str, bool]
    ) -> None:
        await self.require_owner(actor_id)
        if target_user_id == self.owner_id:
            raise PermissionDeniedError("Cannot modify Owner permissions.")
        sanitized = {p: bool(permissions.get(p, False)) for p in ALL_PERMISSIONS}
        sanitized["manage_admins"] = False
        await self.repo.set_admin_permissions_bulk(target_user_id, sanitized)
        await self.repo.log_activity(
            admin_id=actor_id,
            action="admin_permissions_updated",
            target_type="admin",
            target_id=str(target_user_id),
            details={"permissions": sanitized},
        )

    async def remove_admin(self, actor_id: int, target_user_id: int) -> bool:
        await self.require_owner(actor_id)
        if target_user_id == self.owner_id:
            raise PermissionDeniedError("Never allow removing the Owner.")
        removed = await self.repo.remove_admin(target_user_id)
        if removed:
            await self.repo.log_activity(
                admin_id=actor_id,
                action="admin_removed",
                target_type="admin",
                target_id=str(target_user_id),
            )
        return removed
