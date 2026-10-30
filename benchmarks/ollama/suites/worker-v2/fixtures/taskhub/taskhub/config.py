"""Settings of a taskhub installation."""

from __future__ import annotations

from typing import Any

DEFAULTS: dict[str, Any] = {
    "workers": 2,
    "timeout_seconds": 30.0,
    "retry_limit": 3,
    "db_path": "taskhub.db",
    "verbose": False,
}


class ConfigError(ValueError):
    """The settings are invalid; the message names the setting."""


def load(data: dict[str, Any]) -> dict[str, Any]:
    """Defaults updated with ``data``; unknown settings are refused."""
    unknown = sorted(set(data) - set(DEFAULTS))
    if unknown:
        raise ConfigError(f"unknown setting(s): {', '.join(unknown)}")
    return {**DEFAULTS, **data}
