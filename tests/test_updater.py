"""Updater: which tags count as released, and how the launcher switches and rolls back."""

from __future__ import annotations

import json
import socket
import sqlite3
import subprocess
import sys
import threading
from contextlib import closing
from pathlib import Path

import pytest

from aido.updater.install import Installation
from aido.updater.launcher import Launcher, read_json
from aido.updater.releases import GATE_LINE, Mirror, SourceError, check_source

from engine_helpers import git


def _source(tmp: Path) -> Path:
    repo = tmp / "source"
    (repo / "src" / "aido").mkdir(parents=True)
    git(repo.parent, "init", "-q", "-b", "main", str(repo))
    git(repo, "config", "user.name", "T")
    git(repo, "config", "user.email", "t@example.invalid")
    return repo


def _release(
    repo: Path,
    version: str,
    *,
    gates: bool = True,
    annotated: bool = True,
    code_version: str | None = None,
) -> str:
    (repo / "src" / "aido" / "__init__.py").write_text(
        f'__version__ = "{code_version or version}"\n', encoding="utf-8"
    )
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", f"version {version}")
    sha = git(repo, "rev-parse", "HEAD")
    if annotated:
        message = f"AIDO {version}\n\nNotes for {version}\n"
        if gates:
            message += f"\n{GATE_LINE} commit={sha} A=ok B=ok lint=ok format=ok\n"
        git(repo, "tag", "-a", f"v{version}", "-m", message)
    else:
        git(repo, "tag", f"v{version}")
    return sha


pytestmark_git = pytest.mark.git_transport


@pytest.mark.git_transport
def test_only_gated_annotated_tags_on_the_release_branch_are_offered(tmp_path: Path) -> None:
    repo = _source(tmp_path)
    _release(repo, "0.5.0")
    _release(repo, "0.5.1")
    _release(repo, "0.5.2", gates=False)
    _release(repo, "0.5.3", annotated=False)
    _release(repo, "0.5.4", code_version="0.5.9")
    git(repo, "checkout", "-q", "-b", "side")
    _release(repo, "0.6.0")  # gated, but not merged into main
    git(repo, "checkout", "-q", "main")
    mirror = Mirror(tmp_path / "mirror.git", str(repo))
    mirror.fetch()
    releases = {r.tag: r for r in mirror.releases("0.5.0")}
    assert releases["v0.5.1"].trusted
    assert "nicht neuer" in " ".join(releases["v0.5.0"].problems)
    assert "Release-Gate" in " ".join(releases["v0.5.2"].problems)
    assert "annotiert" in " ".join(releases["v0.5.3"].problems)
    assert "Versionsnummer" in " ".join(releases["v0.5.4"].problems)
    assert "Freigabe-Branch" in " ".join(releases["v0.6.0"].problems)
    assert releases["v0.5.1"].notes.startswith("AIDO 0.5.1")
    assert GATE_LINE not in releases["v0.5.1"].notes
    # A gate line for another commit does not count.
    other = releases["v0.5.1"].commit
    git(repo, "tag", "-a", "v0.7.0", "-m", f"x\n{GATE_LINE} commit={other}")
    mirror.fetch()
    assert not next(r for r in mirror.releases("0.5.0") if r.tag == "v0.7.0").trusted


def test_sources_are_restricted() -> None:
    assert check_source("https://github.com/owner/aido.git")
    assert check_source("C:\\Users\\me\\AIDO")
    for bad in ("ext::sh -c evil", "ssh://host/repo", "git@github.com:x/y.git", "file::x", ""):
        with pytest.raises(SourceError):
            check_source(bad)


# --- launcher -----------------------------------------------------------------------------

_FAKE_AIDO = """
import json, os, sys
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

version = Path(__file__).with_name("VERSION").read_text().strip()
if version == "broken":
    sys.exit(3)
port = int(os.environ["FAKE_PORT"])

class H(BaseHTTPRequestHandler):
    def do_GET(self):
        body = json.dumps({"status": "ok", "version": version}).encode()
        self.send_response(200); self.end_headers(); self.wfile.write(body)
        if Path(os.environ["FAKE_STOP"]).exists():
            raise SystemExit
    def log_message(self, *a):
        pass

server = HTTPServer(("127.0.0.1", port), H)
server.timeout = 0.5
while not Path(os.environ["FAKE_STOP"]).exists():
    server.handle_request()
"""


def _fake_version(root: Path, tag: str, answer: str) -> None:
    """A minimal 'installed version': a venv whose `python -m aido` serves /api/health."""
    venv = root / "versions" / tag / "venv"
    subprocess.run([sys.executable, "-m", "venv", "--without-pip", str(venv)], check=True)  # noqa: S603
    site = next(venv.rglob("site-packages"))
    pkg = site / "aido"
    pkg.mkdir()
    (pkg / "__init__.py").write_text("", encoding="utf-8")
    (pkg / "__main__.py").write_text(_FAKE_AIDO, encoding="utf-8")
    (pkg / "VERSION").write_text(answer, encoding="utf-8")
    (root / "versions" / tag / "aido-version.json").write_text(
        json.dumps({"tag": tag}), encoding="utf-8"
    )


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


@pytest.mark.loopback
def test_launcher_switches_and_rolls_back_with_the_data_snapshot(tmp_path: Path) -> None:
    root, data = tmp_path / "install", tmp_path / "data"
    data.mkdir()
    db = data / "aido.db"
    with closing(sqlite3.connect(db)) as conn, conn:
        conn.execute("CREATE TABLE t (v TEXT)")
        conn.execute("INSERT INTO t VALUES ('before update')")
    _fake_version(root, "v1.0.0", "1.0.0")
    _fake_version(root, "v1.1.0", "1.1.0")
    _fake_version(root, "v1.2.0", "broken")
    inst = Installation(root)
    inst.save({"current": "v1.0.0", "versions": {}})
    port = _free_port()
    stop = tmp_path / "stop"
    env = {**__import__("os").environ, "FAKE_PORT": str(port), "FAKE_STOP": str(stop)}
    launcher = Launcher(root, env=env)

    inst.request_switch("v1.1.0", kind="update", data_dir=data, config_file=None, port=port)
    process = launcher.switch()
    assert process is not None
    state = read_json(root / "update-state.json")
    assert state["result"] == "succeeded" and inst.data()["current"] == "v1.1.0"
    assert inst.data()["previous"] == "v1.0.0"
    assert Path(state["backup"], "aido.db").is_file()
    stop.touch()
    _poke(port)
    process.wait(10)
    stop.unlink()

    # The new version changes data, then the next version fails: back to v1.1.0 and its data.
    with closing(sqlite3.connect(db)) as conn, conn:
        conn.execute("INSERT INTO t VALUES ('made with 1.1.0')")
    inst.request_switch("v1.2.0", kind="update", data_dir=data, config_file=None, port=port)
    process = launcher.switch()
    assert process is not None
    state = read_json(root / "update-state.json")
    assert state["result"] == "rolled_back" and "exit code 3" in state["reason"]
    assert inst.data()["current"] == "v1.1.0" and inst.data()["failed"] == "v1.2.0"
    assert inst.data()["previous"] == "v1.0.0"  # never the failed version
    with closing(sqlite3.connect(db)) as conn, conn:
        rows = [r[0] for r in conn.execute("SELECT v FROM t")]
    assert rows == ["before update", "made with 1.1.0"]
    stop.touch()
    _poke(port)
    process.wait(10)


def _poke(port: int) -> None:
    import urllib.request

    threading.Thread(
        target=lambda: urllib.request.urlopen(f"http://127.0.0.1:{port}/api/health", timeout=2),  # noqa: S310
        daemon=True,
    ).start()


def test_switch_needs_a_complete_version(tmp_path: Path) -> None:
    inst = Installation(tmp_path)
    (tmp_path / "versions" / "v2.0.0").mkdir(parents=True)  # no aido-version.json
    with pytest.raises(SourceError):
        inst.request_switch("v2.0.0", kind="update", data_dir=tmp_path, config_file=None, port=1)


def test_update_api_refuses_outside_the_stable_installation(make_client) -> None:  # noqa: ANN001
    client = make_client()
    status = client.get("/api/update").json()
    assert status["managed"] is False and "Entwicklungsordner" in status["managed_problem"]
    assert client.post("/api/update/check").status_code == 409
    refused = client.post("/api/update/install", json={"tag": "v9.9.9", "confirm": True})
    assert refused.status_code == 409
    assert (
        client.post("/api/update/install", json={"tag": "main", "confirm": True}).status_code == 422
    )
    assert client.post("/api/update/rollback", json={"confirm": False}).status_code == 422
