import pytest

from minitask.textutil import parse_duration


@pytest.mark.parametrize(
    ("text", "seconds"),
    [("90s", 90), ("1s", 1), ("2m", 120), ("2h", 7200), ("1h1m1s", 3661), (" 1H30M ", 5400)],
)
def test_valid(text: str, seconds: int) -> None:
    assert parse_duration(text) == seconds


@pytest.mark.parametrize("text", ["", "   ", "10", "5x", "h1", "1h 30m", "1.5h", "-1m"])
def test_invalid(text: str) -> None:
    with pytest.raises(ValueError):
        parse_duration(text)
