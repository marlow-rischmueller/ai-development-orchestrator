import pytest

from taskhub.retry import backoff


def test_first_retry_waits_the_base_delay():
    assert backoff(1) == 1.0
    assert backoff(1, base=0.5) == 0.5


def test_each_retry_waits_factor_times_longer():
    assert [backoff(n) for n in (1, 2, 3, 4)] == [1.0, 2.0, 4.0, 8.0]
    assert backoff(3, base=2.0, factor=3.0) == 18.0


def test_the_cap_is_never_exceeded():
    assert backoff(7) == 60.0
    assert backoff(3, cap=3.0) == 3.0
    assert backoff(2, base=10.0, factor=10.0, cap=50.0) == 50.0


def test_very_large_attempt_numbers_return_the_cap():
    assert backoff(5000) == 60.0


@pytest.mark.parametrize("attempt", [0, -1])
def test_attempts_start_at_one(attempt):
    with pytest.raises(ValueError):
        backoff(attempt)
