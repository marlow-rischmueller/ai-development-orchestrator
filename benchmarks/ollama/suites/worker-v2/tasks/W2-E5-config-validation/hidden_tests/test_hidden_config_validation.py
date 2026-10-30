import math

import pytest

from taskhub.config import DEFAULTS, ConfigError, load


def test_valid_values_are_accepted():
    cfg = load({"workers": 64, "retry_limit": 0, "timeout_seconds": 5, "db_path": "a.db",
                "verbose": True})
    assert cfg["workers"] == 64 and cfg["retry_limit"] == 0 and cfg["verbose"] is True
    assert cfg["timeout_seconds"] == 5.0 and isinstance(cfg["timeout_seconds"], float)
    assert load({}) == DEFAULTS


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("workers", 0), ("workers", 65), ("workers", "2"), ("workers", True), ("workers", 2.0),
        ("retry_limit", -1), ("retry_limit", 11), ("retry_limit", 1.5),
        ("timeout_seconds", 0), ("timeout_seconds", -3), ("timeout_seconds", "1"),
        ("timeout_seconds", False), ("timeout_seconds", math.nan),
        ("timeout_seconds", math.inf), ("timeout_seconds", -math.inf),
        ("db_path", ""), ("db_path", "   "), ("db_path", 5),
        ("verbose", "yes"), ("verbose", 1),
    ],
)
def test_invalid_values_are_refused_with_the_setting_named(key, value):
    with pytest.raises(ConfigError, match=key):
        load({key: value})


def test_unknown_settings_are_still_refused():
    with pytest.raises(ConfigError):
        load({"workerz": 2})


def test_the_defaults_are_not_changed():
    before = dict(DEFAULTS)
    load({"workers": 5})
    assert before == DEFAULTS
