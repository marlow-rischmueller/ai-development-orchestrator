import pytest

from taskhub.config import ConfigError, load


def test_env_overrides_data_and_defaults():
    cfg = load({"workers": 4}, env={"TASKHUB_WORKERS": "8", "TASKHUB_DB_PATH": "x.db"})
    assert cfg["workers"] == 8
    assert cfg["db_path"] == "x.db"
    assert cfg["retry_limit"] == 3


def test_values_get_the_type_of_the_default():
    cfg = load({}, env={"TASKHUB_TIMEOUT_SECONDS": "2.5", "TASKHUB_RETRY_LIMIT": " 5 "})
    assert cfg["timeout_seconds"] == 2.5 and isinstance(cfg["timeout_seconds"], float)
    assert cfg["retry_limit"] == 5 and isinstance(cfg["retry_limit"], int)


@pytest.mark.parametrize(
    ("raw", "expected"),
    [("1", True), ("true", True), ("YES", True), ("On", True),
     ("0", False), ("False", False), ("no", False), ("OFF", False)],
)
def test_boolean_spellings(raw, expected):
    assert load({}, env={"TASKHUB_VERBOSE": raw})["verbose"] is expected


@pytest.mark.parametrize(
    ("name", "raw"),
    [("TASKHUB_WORKERS", "abc"), ("TASKHUB_WORKERS", "3.5"), ("TASKHUB_VERBOSE", "maybe"),
     ("TASKHUB_TIMEOUT_SECONDS", "fast")],
)
def test_invalid_values_name_the_variable(name, raw):
    with pytest.raises(ConfigError, match=name):
        load({}, env={name: raw})


def test_other_variables_are_ignored():
    cfg = load({}, env={"TASKHUB_UNKNOWN": "1", "PATH": "x", "WORKERS": "9"})
    assert cfg["workers"] == 2


def test_the_process_environment_is_never_read(monkeypatch):
    monkeypatch.setenv("TASKHUB_WORKERS", "9")
    assert load({})["workers"] == 2
    assert load({}, env=None)["workers"] == 2


def test_unknown_settings_in_data_are_still_refused():
    with pytest.raises(ConfigError):
        load({"nope": 1}, env={})


def test_inputs_are_not_modified():
    data, env = {"workers": 3}, {"TASKHUB_WORKERS": "5"}
    load(data, env=env)
    assert data == {"workers": 3} and env == {"TASKHUB_WORKERS": "5"}
