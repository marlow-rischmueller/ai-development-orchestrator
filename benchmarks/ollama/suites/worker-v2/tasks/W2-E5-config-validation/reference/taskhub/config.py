"""Settings of a taskhub installation."""

from __future__ import annotations

import math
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


def _integer(key: str, value: Any, low: int, high: int) -> int:
    if not isinstance(value, int) or isinstance(value, bool):
        raise ConfigError(f"{key}: expected an integer")
    if not low <= value <= high:
        raise ConfigError(f"{key}: must be between {low} and {high}")
    return value


def _validate(key: str, value: Any) -> Any:
    if key == "workers":
        return _integer(key, value, 1, 64)
    if key == "retry_limit":
        return _integer(key, value, 0, 10)
    if key == "timeout_seconds":
        if not isinstance(value, int | float) or isinstance(value, bool):
            raise ConfigError(f"{key}: expected a number")
        if not (math.isfinite(value) and value > 0):
            raise ConfigError(f"{key}: must be a finite number greater than 0")
        return float(value)
    if key == "db_path":
        if not isinstance(value, str) or not value.strip():
            raise ConfigError(f"{key}: expected a non-empty text")
        return value
    if not isinstance(value, bool):
        raise ConfigError(f"{key}: expected true or false")
    return value


def load(data: dict[str, Any]) -> dict[str, Any]:
    """Defaults updated with ``data``; unknown settings and invalid values are refused."""
    unknown = sorted(set(data) - set(DEFAULTS))
    if unknown:
        raise ConfigError(f"unknown setting(s): {', '.join(unknown)}")
    merged = {**DEFAULTS, **data}
    return {key: _validate(key, value) for key, value in merged.items()}
