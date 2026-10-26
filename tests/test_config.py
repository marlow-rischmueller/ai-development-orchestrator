from __future__ import annotations

from pathlib import Path

import pytest
from pydantic import ValidationError

from aido.config import (
    DEFAULT_HOST,
    DEFAULT_PORT,
    AidoConfig,
    ConfigError,
    default_paths,
    is_loopback_host,
    load_config,
)

HOME = Path("/home/tester")


def test_defaults_are_safe() -> None:
    config = AidoConfig()
    assert config.host == DEFAULT_HOST == "127.0.0.1"
    assert config.port == DEFAULT_PORT == 8000
    assert config.allow_real_agent_calls is False


def test_missing_config_file_uses_defaults(tmp_path: Path) -> None:
    config = load_config(tmp_path / "does-not-exist.yaml", env={})
    assert config == AidoConfig()


def test_empty_config_file_uses_defaults(tmp_path: Path) -> None:
    config_file = tmp_path / "config.yaml"
    config_file.write_text("", encoding="utf-8")
    assert load_config(config_file, env={}) == AidoConfig()


def test_config_file_values_are_applied(tmp_path: Path) -> None:
    config_file = tmp_path / "config.yaml"
    config_file.write_text(
        "host: localhost\nport: 8123\nallow_real_agent_calls: true\n", encoding="utf-8"
    )
    config = load_config(config_file, env={})
    assert config.host == "localhost"
    assert config.port == 8123
    assert config.allow_real_agent_calls is True


def test_env_overrides_config_file(tmp_path: Path) -> None:
    config_file = tmp_path / "config.yaml"
    config_file.write_text("port: 8123\n", encoding="utf-8")
    config = load_config(config_file, env={"AIDO_HOST": "::1", "AIDO_PORT": "9001"})
    assert config.host == "::1"
    assert config.port == 9001


@pytest.mark.parametrize("host", ["0.0.0.0", "192.168.1.10", "example.com", "::"])  # noqa: S104
def test_non_loopback_host_is_rejected(tmp_path: Path, host: str) -> None:
    with pytest.raises(ConfigError, match="loopback"):
        load_config(tmp_path / "missing.yaml", env={"AIDO_HOST": host})


@pytest.mark.parametrize("port", ["0", "70000", "abc"])
def test_invalid_port_is_rejected(tmp_path: Path, port: str) -> None:
    with pytest.raises(ConfigError):
        load_config(tmp_path / "missing.yaml", env={"AIDO_PORT": port})


def test_unknown_keys_are_rejected(tmp_path: Path) -> None:
    config_file = tmp_path / "config.yaml"
    config_file.write_text("hots: 127.0.0.1\n", encoding="utf-8")
    with pytest.raises(ConfigError):
        load_config(config_file, env={})


@pytest.mark.parametrize("content", ["- a\n- b\n", "just a string\n"])
def test_non_mapping_config_is_rejected(tmp_path: Path, content: str) -> None:
    config_file = tmp_path / "config.yaml"
    config_file.write_text(content, encoding="utf-8")
    with pytest.raises(ConfigError, match="mapping"):
        load_config(config_file, env={})


def test_malformed_yaml_is_rejected(tmp_path: Path) -> None:
    config_file = tmp_path / "config.yaml"
    config_file.write_text("host: [unclosed\n", encoding="utf-8")
    with pytest.raises(ConfigError, match="cannot read"):
        load_config(config_file, env={})


def test_yaml_tags_are_not_executed(tmp_path: Path) -> None:
    config_file = tmp_path / "config.yaml"
    config_file.write_text("host: !!python/object/apply:os.getcwd []\n", encoding="utf-8")
    with pytest.raises(ConfigError):
        load_config(config_file, env={})


def test_load_config_defaults_to_aido_home(isolated_aido_env: Path) -> None:
    isolated_aido_env.mkdir(parents=True)
    (isolated_aido_env / "config.yaml").write_text("port: 8555\n", encoding="utf-8")
    assert load_config().port == 8555


@pytest.mark.parametrize(
    ("host", "expected"),
    [
        ("127.0.0.1", True),
        ("127.0.0.2", True),
        ("::1", True),
        ("localhost", True),
        ("LOCALHOST", True),
        ("0.0.0.0", False),  # noqa: S104
        ("10.0.0.1", False),
        ("localhost.example.com", False),
        ("", False),
    ],
)
def test_is_loopback_host(host: str, expected: bool) -> None:
    assert is_loopback_host(host) is expected


def test_paths_macos() -> None:
    paths = default_paths(platform="darwin", env={}, home=HOME)
    expected = HOME / "Library" / "Application Support" / "AIDO"
    assert paths.config_dir == expected
    assert paths.data_dir == expected
    assert paths.config_file == expected / "config.yaml"


def test_paths_windows_uses_appdata() -> None:
    env = {"APPDATA": "C:/Users/t/AppData/Roaming", "LOCALAPPDATA": "C:/Users/t/AppData/Local"}
    paths = default_paths(platform="win32", env=env, home=HOME)
    assert paths.config_dir == Path("C:/Users/t/AppData/Roaming") / "AIDO"
    assert paths.data_dir == Path("C:/Users/t/AppData/Local") / "AIDO"


def test_paths_windows_falls_back_to_home() -> None:
    paths = default_paths(platform="win32", env={}, home=HOME)
    assert paths.config_dir == HOME / "AppData" / "Roaming" / "AIDO"
    assert paths.data_dir == HOME / "AppData" / "Local" / "AIDO"


def test_paths_linux_xdg() -> None:
    paths = default_paths(platform="linux", env={}, home=HOME)
    assert paths.config_dir == HOME / ".config" / "aido"
    assert paths.data_dir == HOME / ".local" / "share" / "aido"


@pytest.mark.parametrize("platform", ["darwin", "win32", "linux"])
def test_aido_home_overrides_platform(platform: str, tmp_path: Path) -> None:
    paths = default_paths(platform=platform, env={"AIDO_HOME": str(tmp_path)}, home=HOME)
    assert paths.config_dir == tmp_path
    assert paths.data_dir == tmp_path


def test_load_config_has_no_side_effects(isolated_aido_env: Path) -> None:
    load_config()
    assert not isolated_aido_env.exists()


@pytest.mark.parametrize(("raw", "expected"), [("true", True), ("false", False)])
def test_allow_real_agent_calls_accepts_yaml_booleans(
    tmp_path: Path, raw: str, expected: bool
) -> None:
    config_file = tmp_path / "config.yaml"
    config_file.write_text(f"allow_real_agent_calls: {raw}\n", encoding="utf-8")
    assert load_config(config_file, env={}).allow_real_agent_calls is expected


@pytest.mark.parametrize(
    "raw", ['"true"', "'false'", "yes", "no", "on", "off", '"yes"', "1", "0", "null"]
)
def test_allow_real_agent_calls_rejects_non_booleans(tmp_path: Path, raw: str) -> None:
    config_file = tmp_path / "config.yaml"
    config_file.write_text(f"allow_real_agent_calls: {raw}\n", encoding="utf-8")
    with pytest.raises(ConfigError, match="allow_real_agent_calls"):
        load_config(config_file, env={})


@pytest.mark.parametrize("value", ["true", "yes", 1, 0])
def test_allow_real_agent_calls_model_is_strict(value: object) -> None:
    with pytest.raises(ValidationError):
        AidoConfig.model_validate({"allow_real_agent_calls": value})


@pytest.mark.parametrize("value", ["aido-home", "./aido", "../aido", "relative/dir"])
def test_relative_aido_home_is_rejected(value: str) -> None:
    with pytest.raises(ConfigError, match="AIDO_HOME must be an absolute path"):
        default_paths(env={"AIDO_HOME": value}, home=HOME)
    with pytest.raises(ConfigError, match="AIDO_HOME must be an absolute path"):
        load_config(env={"AIDO_HOME": value})


def test_aido_home_with_tilde_is_expanded(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    paths = default_paths(env={"AIDO_HOME": "~/aido"}, home=HOME)
    assert paths.data_dir == tmp_path / "aido"


def test_aido_python_placeholder_resolves_to_the_running_interpreter() -> None:
    import sys

    config = AidoConfig(test_commands={"own": ["{aido_python}", "-m", "pytest"]})
    assert config.allowed_test_commands()["own"] == (sys.executable, "-m", "pytest")
