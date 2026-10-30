import pytest

from taskhub.api import create_task, list_events
from taskhub.models import Status
from taskhub.store import Store


@pytest.fixture
def store(tmp_path):
    s = Store(tmp_path / "t.db")
    create_task(s, {"id": "a", "title": "A"})
    create_task(s, {"id": "b", "title": "B"})
    s.transition("a", Status.QUEUED, Status.RUNNING)
    s.transition("a", Status.RUNNING, Status.FAILED, error="boom")
    s.transition("b", Status.QUEUED, Status.CANCELLED)
    return s


def kinds(body):
    return [(e["task_id"], e["kind"]) for e in body["events"]]


def test_all_events_oldest_first(store):
    code, body = list_events(store)
    assert code == 200
    assert kinds(body) == [
        ("a", "created"), ("b", "created"), ("a", "status:running"),
        ("a", "status:failed"), ("b", "status:cancelled"),
    ]
    assert body["events"][3]["detail"] == "boom"
    assert body["next_since"] == body["events"][-1]["id"]


def test_since_and_limit_walk_the_feed_exactly_once(store):
    seen, since = [], 0
    for _ in range(10):
        code, body = list_events(store, since=since, limit=2)
        assert code == 200 and len(body["events"]) <= 2
        if not body["events"]:
            assert body["next_since"] == since
            break
        seen += kinds(body)
        since = body["next_since"]
    assert len(seen) == 5 and len(set(seen)) == 5


def test_kind_filter_exact_and_prefix(store):
    assert kinds(list_events(store, kind="created")[1]) == [("a", "created"), ("b", "created")]
    prefixed = kinds(list_events(store, kind="status:")[1])
    assert [k for _, k in prefixed] == ["status:running", "status:failed", "status:cancelled"]
    assert list_events(store, kind="status")[1]["events"] == []


@pytest.mark.parametrize("kind", ["STATUS:", "Status:", "stat_s:", "stat%:", "%", "_reated"])
def test_the_prefix_is_compared_literally_and_case_sensitively(store, kind):
    code, body = list_events(store, kind=kind)
    assert code == 200 and body["events"] == []


def test_new_events_appear_after_the_last_position(store):
    since = list_events(store)[1]["next_since"]
    create_task(store, {"id": "c", "title": "C"})
    assert kinds(list_events(store, since=since)[1]) == [("c", "created")]


def test_the_selection_happens_in_the_database(store, tmp_path, monkeypatch):
    # Behaviour, not SQL text (reviews W5/W6). The events table becomes a view of the same
    # name whose ``detail`` column is computed by a counting SQL function. SQLite evaluates
    # it only for rows it hands to the caller - whatever the query text, cursor, fetch method
    # or row factory - so filtering in the database counts only the delivered events, while
    # loading events to filter them in Python counts every loaded one. The function exists
    # only on connections from Store._connect(); other connections cannot read the view.
    import sqlite3

    for n in range(300):
        create_task(store, {"id": f"bulk{n}", "title": "Bulk"})  # 300 non-status events
    create_task(store, {"id": "late", "title": "Late"})
    store.transition("late", Status.QUEUED, Status.CANCELLED)
    raw = sqlite3.connect(tmp_path / "t.db")
    raw.executescript(
        """
        ALTER TABLE events RENAME TO events_data;
        CREATE VIEW events AS
            SELECT id, task_id, kind, feed_probe(id, detail) AS detail FROM events_data;
        CREATE TRIGGER events_insert INSTEAD OF INSERT ON events BEGIN
            INSERT INTO events_data (task_id, kind, detail)
            VALUES (NEW.task_id, NEW.kind, NEW.detail);
        END;
        """
    )
    raw.close()
    delivered = set()
    original = Store._connect

    def traced(self):
        conn = original(self)

        def probe(event_id, detail):
            delivered.add(event_id)
            return detail

        conn.create_function("feed_probe", 2, probe)
        return conn

    monkeypatch.setattr(Store, "_connect", traced)
    cases = [
        ({"since": 5, "kind": "status:", "limit": 1}, [("late", "status:cancelled")]),
        ({"since": 306, "limit": 1}, [("late", "status:cancelled")]),
        ({"since": 0, "kind": "deleted", "limit": 1}, []),
        ({"since": 0, "kind": "created", "limit": 1}, [("a", "created")]),  # 303 would match
    ]
    for kwargs, expected in cases:
        delivered.clear()
        code, body = list_events(store, **kwargs)
        assert code == 200 and kinds(body) == expected, (kwargs, body)
        # The delivered events plus at most one look-ahead row.
        assert len(delivered) <= kwargs["limit"] + 1, (kwargs, len(delivered))
    delivered.clear()
    list_events(store, since=0, limit=2)
    assert len(delivered) >= 2, "events were not read through Store._connect()"


@pytest.mark.parametrize(
    "kwargs",
    [{"since": -1}, {"since": "0"}, {"since": True}, {"limit": 0}, {"limit": 501},
     {"limit": 1.5}, {"kind": ""}, {"kind": "x" * 41}],
)
def test_invalid_parameters_are_client_errors(store, kwargs):
    code, body = list_events(store, **kwargs)
    assert code == 400 and body["error"]
