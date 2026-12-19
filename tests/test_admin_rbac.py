"""Tests for Owner & Admin RBAC, server-side permission checks, and Owner protection."""

import pytest

from services.admin_service import DEFAULT_ROLE_PERMISSIONS, AdminService, PermissionDeniedError


@pytest.mark.asyncio
async def test_owner_bootstrap_and_full_permissions(repo, owner_id):
    svc = AdminService(repo, owner_id)
    await svc.bootstrap_owner()

    owner = await svc.get_admin_with_permissions(owner_id)
    assert owner is not None
    assert owner["role"] == "owner"
    assert await svc.has_permission(owner_id, "manage_admins") is True
    assert await svc.has_permission(owner_id, "manage_projects") is True
    assert await svc.has_permission(owner_id, "manage_tickets") is True


@pytest.mark.asyncio
async def test_only_owner_can_add_and_remove_admins(repo, owner_id):
    svc = AdminService(repo, owner_id)
    await svc.bootstrap_owner()

    main_admin_id = 200001
    support_admin_id = 200002

    # Owner adds Main Admin
    await svc.add_or_update_admin(
        actor_id=owner_id,
        target_user_id=main_admin_id,
        role="main_admin",
        permissions=DEFAULT_ROLE_PERMISSIONS["main_admin"],
    )
    assert await svc.has_permission(main_admin_id, "manage_projects") is True
    assert await svc.has_permission(main_admin_id, "manage_admins") is False

    # Main Admin CANNOT add another admin or remove Owner
    with pytest.raises(PermissionDeniedError):
        await svc.add_or_update_admin(
            actor_id=main_admin_id,
            target_user_id=support_admin_id,
            role="support_admin",
            permissions=DEFAULT_ROLE_PERMISSIONS["support_admin"],
        )

    with pytest.raises(PermissionDeniedError):
        await svc.remove_admin(actor_id=main_admin_id, target_user_id=owner_id)

    # Even Owner cannot remove or demote Owner
    with pytest.raises(PermissionDeniedError):
        await svc.remove_admin(actor_id=owner_id, target_user_id=owner_id)

    with pytest.raises(PermissionDeniedError):
        await svc.change_role(actor_id=owner_id, target_user_id=owner_id, new_role="moderator")

    # Owner can change role, update permissions, and remove admin
    await svc.change_role(actor_id=owner_id, target_user_id=main_admin_id, new_role="support_admin")
    assert await svc.has_permission(main_admin_id, "manage_projects") is False
    assert await svc.has_permission(main_admin_id, "manage_tickets") is True

    await svc.update_permissions(
        actor_id=owner_id,
        target_user_id=main_admin_id,
        permissions={"manage_tickets": True, "view_stats": True},
    )
    assert await svc.has_permission(main_admin_id, "view_stats") is True

    removed = await svc.remove_admin(actor_id=owner_id, target_user_id=main_admin_id)
    assert removed is True
    assert await svc.get_admin_with_permissions(main_admin_id) is None

    # Verify activity logs recorded
    logs = await repo.list_activity_logs()
    actions = [l["action"] for l in logs]
    assert "admin_added_or_updated" in actions
    assert "admin_role_changed" in actions
    assert "admin_permissions_updated" in actions
    assert "admin_removed" in actions
