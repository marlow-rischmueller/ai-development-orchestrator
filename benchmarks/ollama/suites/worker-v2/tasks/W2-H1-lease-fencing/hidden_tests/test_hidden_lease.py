import threading

import pytest

from taskhub.lease import LeaseStore


@pytest.fixture
def leases(tmp_path):
    return LeaseStore(tmp_path / "l.db")


def test_tokens_grow_with_every_new_holder(leases):
    first = leases.acquire("job", "w1", ttl=10, now=0)
    assert first and leases.holder("job", now=1) == "w1"
    assert leases.release("job", first) is True
    second = leases.acquire("job", "w2", ttl=10, now=2)
    assert second > first
    third = leases.acquire("job", "w3", ttl=10, now=20)  # w2 expired at 12
    assert third > second and leases.holder("job", now=21) == "w3"


def test_a_held_lease_blocks_others_until_it_expires(leases):
    assert leases.acquire("job", "w1", ttl=10, now=100)
    assert leases.acquire("job", "w2", ttl=10, now=109.9) is None
    assert leases.holder("job", now=105) == "w1"
    assert leases.holder("job", now=110) is None


def test_renew_only_for_the_current_unexpired_holder(leases):
    token = leases.acquire("job", "w1", ttl=10, now=0)
    assert leases.renew("job", token, ttl=10, now=5) is True
    assert leases.holder("job", now=14) == "w1"  # extended to 15
    assert leases.renew("job", token, ttl=10, now=16) is False  # expired at 15
    new = leases.acquire("job", "w2", ttl=10, now=16)
    assert leases.renew("job", token, ttl=10, now=17) is False
    assert leases.renew("job", new, ttl=10, now=17) is True


def test_a_stale_holder_cannot_release_the_new_lease(leases):
    old = leases.acquire("job", "w1", ttl=5, now=0)
    new = leases.acquire("job", "w2", ttl=5, now=6)
    assert leases.release("job", old) is False
    assert leases.holder("job", now=7) == "w2"
    assert leases.release("job", new) is True
    assert leases.holder("job", now=7) is None


def test_names_are_independent(leases):
    assert leases.acquire("a", "w1", ttl=5, now=0)
    assert leases.acquire("b", "w2", ttl=5, now=0)


@pytest.mark.parametrize("ttl", [0, -1])
def test_ttl_must_be_positive(leases, ttl):
    with pytest.raises(ValueError):
        leases.acquire("job", "w1", ttl=ttl, now=0)


def test_tokens_survive_reopening(tmp_path):
    first = LeaseStore(tmp_path / "l.db")
    token = first.acquire("job", "w1", ttl=5, now=0)
    first.release("job", token)
    assert LeaseStore(tmp_path / "l.db").acquire("job", "w2", ttl=5, now=1) > token


def test_concurrent_acquires_have_exactly_one_winner(tmp_path):
    LeaseStore(tmp_path / "l.db")
    barrier = threading.Barrier(12)
    results, errors = [], []

    def worker(n):
        store = LeaseStore(tmp_path / "l.db")
        barrier.wait()
        try:
            results.append(store.acquire("job", f"w{n}", ttl=60, now=1000))
        except Exception as exc:  # noqa: BLE001
            errors.append(exc)

    threads = [threading.Thread(target=worker, args=(n,)) for n in range(12)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(60)
    assert errors == []
    assert len([r for r in results if r]) == 1
