"""Unit tests for .env resolution across CWDs and APP_DB_USER role configuration."""

from pathlib import Path

import pytest

from app.core.config import (
    ROOT_ENV_FILE,
    Settings,
    resolve_app_db_user,
    validate_pg_identifier,
)


def test_resolve_app_db_user_defaults_to_mizan_app(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("APP_DB_USER", raising=False)
    empty_env = tmp_path / ".env"
    empty_env.write_text("APP_ENV=test\n", encoding="utf-8")

    assert resolve_app_db_user(env_file=empty_env) == "mizan_app"


def test_resolve_app_db_user_reads_custom_role_from_env_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("APP_DB_USER", raising=False)
    custom_env = tmp_path / ".env"
    custom_env.write_text("APP_DB_USER=custom_mizan_reader\n", encoding="utf-8")

    assert resolve_app_db_user(env_file=custom_env) == "custom_mizan_reader"


def test_resolve_app_db_user_prefers_process_env_over_dotenv(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    custom_env = tmp_path / ".env"
    custom_env.write_text("APP_DB_USER=dotenv_role\n", encoding="utf-8")
    monkeypatch.setenv("APP_DB_USER", "env_override_role")

    assert resolve_app_db_user(env_file=custom_env) == "env_override_role"


def test_validate_pg_identifier_rejects_unsafe_role_names() -> None:
    with pytest.raises(ValueError, match="Invalid PostgreSQL identifier"):
        validate_pg_identifier("bad-role; DROP TABLE users")

    with pytest.raises(ValueError, match="Invalid PostgreSQL identifier"):
        validate_pg_identifier("1starts_with_digit")


def test_settings_resolves_root_env_regardless_of_cwd(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("APP_DB_USER", raising=False)
    monkeypatch.chdir(tmp_path)

    settings = Settings()
    assert ROOT_ENV_FILE.name == ".env"
    assert settings.app_db_user == "mizan_app"
    if ROOT_ENV_FILE.exists():
        assert settings.database_url is not None
