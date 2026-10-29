import pytest

from minitask.textutil import slugify


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Hello, World!", "hello-world"),
        ("Größe ändern", "groesse-aendern"),
        ("ÄRGER über Öl", "aerger-ueber-oel"),
        ("Café Niño", "cafe-nino"),
        ("  --a__b  c--  ", "a-b-c"),
        ("Version 2.0 (beta)", "version-2-0-beta"),
        ("日本語", "task"),
        ("!!!", "task"),
        ("", "task"),
    ],
)
def test_rules(text: str, expected: str) -> None:
    assert slugify(text) == expected


def test_length_limit_without_trailing_hyphen() -> None:
    assert slugify("aaa bbb", max_length=4) == "aaa"
    assert slugify("abcdef", max_length=3) == "abc"
    assert len(slugify("x" * 100)) == 40


def test_only_allowed_characters() -> None:
    result = slugify("Tab\tNewline\nÜmlaut#1")
    assert result == "tab-newline-uemlaut-1"
    assert set(result) <= set("abcdefghijklmnopqrstuvwxyz0123456789-")
