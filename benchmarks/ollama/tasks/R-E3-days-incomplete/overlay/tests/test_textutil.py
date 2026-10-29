import pytest

from minitask.textutil import parse_duration, slugify


def test_durations() -> None:
    assert parse_duration("1h30m") == 5400
    assert parse_duration("45s") == 45
    assert parse_duration("48h") == 172800
    with pytest.raises(ValueError):
        parse_duration("abc")


def test_slugify_basics() -> None:
    assert slugify("Hello, World!") == "hello-world"
    assert slugify("Größe ändern") == "groesse-aendern"
