import json
import zipfile

import pytest

from taskhub.archive import archive_done, read_archive
from taskhub.attachments import extract_zip
from taskhub.config import ConfigError, load
from taskhub.export import export_json, import_json
from taskhub.lease import LeaseStore
from taskhub.models import Status, Task
from taskhub.paths import UnsafePath, safe_join
from taskhub.retry import backoff
from taskhub.store import Store
from taskhub.workspace import Workspace


def test_config_defaults_and_unknown_keys():
    assert load({"workers": 4})["workers"] == 4
    with pytest.raises(ConfigError):
        load({"wokers": 4})


def test_backoff_grows():
    assert backoff(2) > backoff(1)


def test_safe_join_rejects_parent(tmp_path):
    assert safe_join(tmp_path, "a/b.txt") == tmp_path / "a" / "b.txt"
    with pytest.raises(UnsafePath):
        safe_join(tmp_path, "../x")


def test_workspace_roundtrip(tmp_path):
    ws = Workspace(tmp_path)
    ws.write_text("notes/a.txt", "hi")
    assert ws.read_text("notes/a.txt") == "hi"


def test_lease_blocks_others_until_expiry(tmp_path):
    leases = LeaseStore(tmp_path / "l.db")
    assert leases.acquire("job", "w1", ttl=10, now=100)
    assert not leases.acquire("job", "w2", ttl=10, now=105)
    assert leases.acquire("job", "w2", ttl=10, now=111)


def test_archive_moves_done_tasks(tmp_path, store):
    store.add(Task("a", "A", status=Status.DONE))
    store.add(Task("b", "B"))
    assert archive_done(store, tmp_path / "arch.jsonl") == 1
    assert [t.id for t in store.all()] == ["b"]
    assert [r["id"] for r in read_archive(tmp_path / "arch.jsonl")] == ["a"]


def test_export_import_roundtrip(tmp_path, store):
    store.add(Task("a", "A", priority=3))
    assert export_json(store, tmp_path / "out.json") == 1
    other = Store(tmp_path / "other.db")
    assert import_json(other, tmp_path / "out.json") == 1
    assert other.get("a").priority == 3
    assert json.loads((tmp_path / "out.json").read_text("utf-8"))["format"] == "taskhub-export"


def test_extract_zip(tmp_path):
    archive = tmp_path / "a.zip"
    with zipfile.ZipFile(archive, "w") as zf:
        zf.writestr("docs/readme.txt", "hello")
    assert extract_zip(archive, tmp_path / "out") == ["docs/readme.txt"]
    assert (tmp_path / "out" / "docs" / "readme.txt").read_text() == "hello"
