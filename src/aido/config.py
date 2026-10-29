"""Configuration loading with platform-independent paths and safe defaults.

Precedence (lowest to highest): built-in defaults, ``config.yaml`` in the
AIDO config directory, ``AIDO_*`` environment variables.

Loading is side-effect free: no directories or files are created here.
"""

from __future__ import annotations

import ipaddress
import os
import re
import sys
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import yaml
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StrictBool,
    ValidationError,
    field_validator,
)

APP_DIR_NAME = "AIDO"
CONFIG_FILE_NAME = "config.yaml"
DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8000

# Built-in test commands; config.yaml may add more under ``test_commands``. Projects
# reference them by id, so no command line can ever come from a web request.
BUILTIN_TEST_COMMANDS: dict[str, tuple[str, ...]] = {
    "python-unittest": ("python", "-m", "unittest", "discover", "-v"),
    "python-pytest": ("python", "-m", "pytest", "-q"),
    "npm-test": ("npm", "test"),
}
_COMMAND_ID = re.compile(r"[a-z0-9][a-z0-9_\-]{0,39}")

AIDO_PYTHON = "{aido_python}"
ENV_HOME = "AIDO_HOME"
ENV_HOST = "AIDO_HOST"
ENV_PORT = "AIDO_PORT"


class ConfigError(Exception):
    """Raised when the configuration file or environment is invalid."""


class _StrictBoolLoader(yaml.SafeLoader):
    """SafeLoader that resolves only ``true``/``false`` as booleans (YAML 1.2 style).

    PyYAML follows YAML 1.1, where ``yes``/``no``/``on``/``off`` silently become
    booleans. Here they stay strings, so strict validation rejects them.
    """


_StrictBoolLoader.yaml_implicit_resolvers = {
    first: [(tag, regexp) for tag, regexp in resolvers if tag != "tag:yaml.org,2002:bool"]
    for first, resolvers in yaml.SafeLoader.yaml_implicit_resolvers.items()
}
_StrictBoolLoader.add_implicit_resolver(
    "tag:yaml.org,2002:bool",
    re.compile(r"^(?:true|True|TRUE|false|False|FALSE)$"),
    list("tTfF"),
)


class AidoPaths(BaseModel):
    """Per-user locations for AIDO configuration and runtime data."""

    model_config = ConfigDict(frozen=True)

    config_dir: Path
    data_dir: Path

    @property
    def config_file(self) -> Path:
        return self.config_dir / CONFIG_FILE_NAME


class OllamaProfile(BaseModel):
    """Generation options of one Ollama profile (the "effort" of the Ollama provider)."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    num_ctx: int = Field(ge=2048, le=262144)
    temperature: float | None = Field(default=None, ge=0.0, le=2.0)
    top_p: float | None = Field(default=None, gt=0.0, le=1.0)
    # None: the model's own default; models without a thinking mode ignore it.
    think: StrictBool | None = None
    num_predict: int | None = Field(default=None, ge=256, le=262144)


DEFAULT_OLLAMA_PROFILES: dict[str, OllamaProfile] = {
    # Comparable to benchmark profile A: fixed sampling, no extended reasoning.
    "standard": OllamaProfile(num_ctx=16384, temperature=0.2, top_p=0.9, think=False),
    "long": OllamaProfile(num_ctx=32768, temperature=0.2, top_p=0.9, think=False),
    # Comparable to benchmark profile B: the model's own sampling, reasoning on.
    "reasoning": OllamaProfile(num_ctx=32768, think=True),
}


class OllamaConfig(BaseModel):
    """Local models on an Ollama server in the home network (docs/ollama/)."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    # Empty: Ollama is not configured. Only here, never through the GUI or the web API.
    endpoint: str = ""
    connect_timeout_seconds: float = Field(default=5.0, ge=1.0, le=60.0)
    request_timeout_seconds: float = Field(default=1800.0, ge=30.0, le=7200.0)
    keep_alive: str = Field(default="30m", pattern=r"^[0-9]{1,4}[smh]$")
    # Overrides of the built-in profiles "standard", "long", "reasoning".
    profiles: dict[str, OllamaProfile] = Field(default_factory=dict)
    # How long a run waits for an unreachable Ollama server before it asks the user
    # (0 = until the user cancels).
    max_wait_minutes: int = Field(default=180, ge=0, le=10080)

    @field_validator("endpoint")
    @classmethod
    def _valid_endpoint(cls, value: str) -> str:
        if not value:
            return value
        from aido.agents.ollama.client import validate_endpoint

        return validate_endpoint(value)

    @field_validator("profiles")
    @classmethod
    def _known_profiles(cls, value: dict[str, OllamaProfile]) -> dict[str, OllamaProfile]:
        unknown = sorted(set(value) - set(DEFAULT_OLLAMA_PROFILES))
        if unknown:
            raise ValueError(f"unknown Ollama profile(s) {unknown}; use standard/long/reasoning")
        return value

    def profile(self, name: str) -> OllamaProfile:
        return self.profiles.get(name) or DEFAULT_OLLAMA_PROFILES[name]


class AidoConfig(BaseModel):
    """Validated AIDO settings."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    host: str = DEFAULT_HOST
    port: int = Field(default=DEFAULT_PORT, ge=1, le=65535)
    # Real Claude/Codex calls stay disabled unless the user opts in explicitly.
    allow_real_agent_calls: StrictBool = False
    # Additional allowlisted test commands: id -> argument list (no shell).
    test_commands: dict[str, list[str]] = Field(default_factory=dict)
    # Run the background scheduler inside ``aido serve``.
    scheduler_enabled: StrictBool = True
    # Additional model names per CLI ("claude-code", "codex-cli"); usable after a check.
    extra_models: dict[str, list[str]] = Field(default_factory=dict)
    # Extra read-only directories for sandboxed tests (e.g. a toolchain outside PATH).
    sandbox_read_roots: list[str] = Field(default_factory=list)
    # Keep Windows from sleeping while a run is active (released when idle).
    keep_awake: StrictBool = True
    # Strength tier per model for the automatic choice (0 light, 1 standard, 2 strongest), for
    # models whose tier AIDO cannot tell from the CLI's description.
    model_tiers: dict[str, int] = Field(default_factory=dict)
    # Updates of the stable installation (docs/UPDATER.md). Empty: the source recorded at
    # installation. Only https URLs or local paths; changed here, never through the GUI.
    update_source: str = ""
    update_branch: str = ""
    # Additionally require `git verify-tag` to succeed with the user's configured keys.
    update_require_signature: StrictBool = False
    ollama: OllamaConfig = Field(default_factory=OllamaConfig)

    @field_validator("extra_models")
    @classmethod
    def _valid_extra_models(cls, value: dict[str, list[str]]) -> dict[str, list[str]]:
        for harness, models in value.items():
            if harness not in ("claude-code", "codex-cli"):
                raise ValueError(f"unknown CLI {harness!r} (use claude-code or codex-cli)")
            for model in models:
                if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._:\-\[\]]{0,63}", model):
                    raise ValueError(f"invalid model name {model!r}")
        return value

    @field_validator("model_tiers")
    @classmethod
    def _valid_tiers(cls, value: dict[str, int]) -> dict[str, int]:
        for model, tier in value.items():
            if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._:\-\[\]]{0,63}", model):
                raise ValueError(f"invalid model name {model!r}")
            if tier not in (0, 1, 2):
                raise ValueError(f"model tier of {model!r} must be 0, 1 or 2")
        return value

    @field_validator("sandbox_read_roots")
    @classmethod
    def _valid_roots(cls, value: list[str]) -> list[str]:
        for root in value:
            if not Path(root).is_absolute():
                raise ValueError(f"sandbox_read_roots entries must be absolute paths: {root!r}")
        return value

    @field_validator("test_commands")
    @classmethod
    def _valid_test_commands(cls, value: dict[str, list[str]]) -> dict[str, list[str]]:
        for command_id, argv in value.items():
            if not _COMMAND_ID.fullmatch(command_id):
                raise ValueError(f"invalid test command id {command_id!r}")
            if not argv or not all(isinstance(a, str) and a and "\x00" not in a for a in argv):
                raise ValueError(f"test command {command_id!r} must be a non-empty argument list")
        return value

    def allowed_test_commands(self) -> dict[str, tuple[str, ...]]:
        merged = dict(BUILTIN_TEST_COMMANDS)
        # "{aido_python}" = the interpreter of the running AIDO (its venv has pytest and ruff);
        # stays valid across updates, where every version has its own venv.
        merged.update(
            {
                k: tuple(sys.executable if a == AIDO_PYTHON else a for a in v)
                for k, v in self.test_commands.items()
            }
        )
        return merged

    @field_validator("host")
    @classmethod
    def _host_must_be_loopback(cls, value: str) -> str:
        if not is_loopback_host(value):
            raise ValueError(
                f"host {value!r} is not a loopback address; network exposure "
                "requires a separate security design and authentication"
            )
        return value


def is_loopback_host(host: str) -> bool:
    """Return True for ``localhost`` and loopback IPv4/IPv6 literals."""
    if host.strip().lower() == "localhost":
        return True
    try:
        return ipaddress.ip_address(host.strip()).is_loopback
    except ValueError:
        return False


def default_paths(
    platform: str | None = None,
    env: Mapping[str, str] | None = None,
    home: Path | None = None,
) -> AidoPaths:
    """Resolve per-user AIDO directories for the given platform.

    ``AIDO_HOME`` overrides everything and places config and data in one
    directory; it must be an absolute path (``~`` is expanded) and is never
    resolved against the current working directory. Otherwise the platform
    convention is used:

    * Windows: ``%APPDATA%\\AIDO`` (config) and ``%LOCALAPPDATA%\\AIDO`` (data)
    * macOS: ``~/Library/Application Support/AIDO`` for both
    * other: ``$XDG_CONFIG_HOME/aido`` and ``$XDG_DATA_HOME/aido``
    """
    platform = sys.platform if platform is None else platform
    env = os.environ if env is None else env
    home = Path.home() if home is None else home

    if override := env.get(ENV_HOME):
        try:
            base = Path(override).expanduser()
        except RuntimeError as exc:
            raise ConfigError(f"{ENV_HOME} cannot be expanded: {override!r}") from exc
        if not base.is_absolute():
            raise ConfigError(f"{ENV_HOME} must be an absolute path, got {override!r}")
        return AidoPaths(config_dir=base, data_dir=base)

    if platform.startswith("win"):
        roaming = Path(env.get("APPDATA") or home / "AppData" / "Roaming")
        local = Path(env.get("LOCALAPPDATA") or home / "AppData" / "Local")
        return AidoPaths(config_dir=roaming / APP_DIR_NAME, data_dir=local / APP_DIR_NAME)

    if platform == "darwin":
        base = home / "Library" / "Application Support" / APP_DIR_NAME
        return AidoPaths(config_dir=base, data_dir=base)

    config_home = Path(env.get("XDG_CONFIG_HOME") or home / ".config")
    data_home = Path(env.get("XDG_DATA_HOME") or home / ".local" / "share")
    return AidoPaths(config_dir=config_home / "aido", data_dir=data_home / "aido")


def load_config(
    config_file: Path | None = None,
    env: Mapping[str, str] | None = None,
) -> AidoConfig:
    """Load settings from defaults, an optional YAML file and the environment.

    A missing config file is not an error; the safe defaults apply.
    """
    env = os.environ if env is None else env
    if config_file is None:
        config_file = default_paths(env=env).config_file

    values: dict[str, Any] = _read_config_file(config_file)
    values.update(_read_env_overrides(env))

    try:
        return AidoConfig.model_validate(values)
    except ValidationError as exc:
        problems = "; ".join(
            f"{'.'.join(str(part) for part in err['loc']) or 'config'}: {err['msg']}"
            for err in exc.errors()
        )
        raise ConfigError(f"invalid configuration: {problems}") from exc


def _read_config_file(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return {}
    try:
        data = yaml.load(path.read_text(encoding="utf-8"), Loader=_StrictBoolLoader)  # noqa: S506 - SafeLoader subclass
    except (OSError, UnicodeDecodeError, yaml.YAMLError) as exc:
        raise ConfigError(f"cannot read config file {path}: {exc}") from exc
    if data is None:
        return {}
    if not isinstance(data, dict):
        raise ConfigError(f"config file {path} must contain a mapping at the top level")
    return data


def _read_env_overrides(env: Mapping[str, str]) -> dict[str, Any]:
    overrides: dict[str, Any] = {}
    if host := env.get(ENV_HOST):
        overrides["host"] = host
    if port := env.get(ENV_PORT):
        overrides["port"] = port
    return overrides
