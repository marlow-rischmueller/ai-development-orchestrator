"""Settings of a taskhub installation."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

DEFAULTS: dict[str, Any] = {
    "workers": 2,
    "timeout_seconds": 30.0,
    "retry_limit": 3,
    "db_path": "taskhub.db",
    "verbose": False,
}
ENV_PREFIX = "TASKHUB_"
_TRUE = {"1", "true", "yes", "on"}
_FALSE = {"0", "false", "no", "off"}


class ConfigError(ValueError):
    """The settings are invalid; the message names the setting."""


def _convert(name: str, raw: str, default: Any) -> Any:
    text = raw.strip()
    if isinstance(default, bool):  # before int: bool is a subclass of int
        if text.lower() in _TRUE:
            return True
        if text.lower() in _FALSE:
            return False
        raise ConfigError(f"{name}: expected a boolean, got {raw!r}")
    if isinstance(default, int):
        try:
            return int(text)
        except ValueError as exc:
            raise ConfigError(f"{name}: expected an integer, got {raw!r}") from exc
    if isinstance(default, float):
        try:
            return float(text)
        except ValueError as exc:
            raise ConfigError(f"{name}: expected a number, got {raw!r}") from exc
    return raw


def load(data: dict[str, Any], env: Mapping[str, str] | None = None) -> dict[str, Any]:
    """Defaults, updated with ``data``, updated with ``TASKHUB_*`` values from ``env``."""
    unknown = sorted(set(data) - set(DEFAULTS))
    if unknown:
        raise ConfigError(f"unknown setting(s): {', '.join(unknown)}")
    result = {**DEFAULTS, **data}
    for key, default in DEFAULTS.items():
        name = ENV_PREFIX + key.upper()
        if env is not None and name in env:
            result[key] = _convert(name, env[name], default)
    return result
