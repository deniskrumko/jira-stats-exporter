from pathlib import Path

from app.config import CONFIG_ENV_VAR, AppConfig, resolve_config_path


def test_load_optional_jira_allowed_labels(tmp_path: Path) -> None:
    """Load allowed labels while accepting configs without the Jira section."""
    path = tmp_path / "config.toml"
    path.write_text('[jira]\nallowed_labels = ["ml-docs", "ml-research"]\n')

    assert AppConfig.load(path).jira.allowed_labels == ["ml-docs", "ml-research"]
    path.write_text("")
    assert AppConfig.load(path).jira.allowed_labels is None


def test_resolve_config_path_prefers_explicit_path(tmp_path: Path) -> None:
    """Resolve explicit config path before other sources."""
    path = tmp_path / "config.toml"

    assert resolve_config_path(path) == path


def test_resolve_config_path_reads_env_var(tmp_path: Path, monkeypatch) -> None:
    """Resolve config path from environment variable."""
    path = tmp_path / "env-config.toml"
    monkeypatch.setenv(CONFIG_ENV_VAR, str(path))

    assert resolve_config_path() == path
