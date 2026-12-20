"""Tests for environment configuration aliases and validation."""

from config import Settings


def test_settings_accepts_support_group_id_alias(monkeypatch) -> None:
    monkeypatch.setenv("BOT_TOKEN", "test-token")
    monkeypatch.setenv("OWNER_ID", "123456")
    monkeypatch.setenv("SUPPORT_GROUP_ID", "-1001234567890")
    monkeypatch.setenv("DATABASE_URL", "postgresql://postgres:pass@localhost:5432/postgres")

    settings = Settings(_env_file=None)
    assert settings.support_forum_group_id == -1001234567890


def test_settings_accepts_support_forum_group_id(monkeypatch) -> None:
    monkeypatch.setenv("BOT_TOKEN", "test-token")
    monkeypatch.setenv("OWNER_ID", "123456")
    monkeypatch.setenv("SUPPORT_FORUM_GROUP_ID", "-1009876543210")
    monkeypatch.setenv("DATABASE_URL", "postgresql://postgres:pass@localhost:5432/postgres")

    settings = Settings(_env_file=None)
    assert settings.support_forum_group_id == -1009876543210
