"""Tests for Explore All Project Directory CRUD, filtering, search, and enable/disable."""

import pytest

from services.admin_service import DEFAULT_ROLE_PERMISSIONS, AdminService, PermissionDeniedError
from services.project_service import ProjectService


@pytest.mark.asyncio
async def test_project_crud_enable_disable_and_search(repo, owner_id):
    admin_svc = AdminService(repo, owner_id)
    await admin_svc.bootstrap_owner()
    proj_svc = ProjectService(repo, admin_svc)

    regular_user = 300001
    with pytest.raises(PermissionDeniedError):
        await proj_svc.create_project(
            actor_id=regular_user,
            category_id=1,
            name="Unauthorized",
            short_desc="Should fail",
            detailed_info="",
            features=[],
        )

    # Owner creates two projects in different categories
    p1 = await proj_svc.create_project(
        actor_id=owner_id,
        category_id=1,
        name="Vault AutoPay Bot",
        short_desc="Automated crypto payments in Telegram",
        detailed_info="Supports USDT & TON.",
        features=["Instant checkout", "Webhook alerts"],
        bot_url="https://t.me/VaultPayBot",
        custom_links=[{"label": "Docs", "url": "https://docs.vault.store"}],
    )
    p2 = await proj_svc.create_project(
        actor_id=owner_id,
        category_id=2,
        name="Vault Cloud Dashboard",
        short_desc="Web portal for analytics",
        detailed_info="Real-time metrics.",
        features=["OAuth", "Export CSV"],
        website_url="https://vault.store",
    )

    # User directory shows both
    all_enabled, total = await proj_svc.list_projects(enabled_only=True)
    assert total == 2

    # Category filter
    bots_only, bots_total = await proj_svc.list_projects(category_id=1, enabled_only=True)
    assert bots_total == 1
    assert bots_only[0]["name"] == "Vault AutoPay Bot"

    # Search
    hits = await proj_svc.search_projects("TON", enabled_only=True)
    assert len(hits) == 1
    assert hits[0]["id"] == p1["id"]

    # Disable p1 -> hidden from users, visible to admin
    await proj_svc.toggle_project(owner_id, p1["id"])
    enabled_after, total_after = await proj_svc.list_projects(enabled_only=True)
    assert total_after == 1
    assert enabled_after[0]["id"] == p2["id"]

    all_admin, admin_total = await proj_svc.list_projects(enabled_only=False)
    assert admin_total == 2

    # Edit p2 name
    await proj_svc.update_project_field(owner_id, p2["id"], "name", "Vault Cloud Pro")
    updated = await proj_svc.get_project(p2["id"])
    assert updated["name"] == "Vault Cloud Pro"

    # Delete p1
    assert await proj_svc.delete_project(owner_id, p1["id"]) is True
    assert await proj_svc.get_project(p1["id"]) is None
