"""Real end-to-end test of the GUI update: two released test versions from Git, a broken
third release (automatic rollback) and a manual rollback - all through the dashboard.

Everything lives under C:\\aidoupd (source repo, install root, AIDO data); the user's real AIDO
data and the development checkout are not touched. Gate lines in the test tags are written by
this script (the release-gate tool itself is exercised separately).
"""

import json
import os
import shutil
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

from playwright.sync_api import sync_playwright

DEV = Path(r"C:\Users\Darts\Projects\AIDO")
BASE = Path(r"C:\aidoupd")
SOURCE, ROOT, HOME = BASE / "source", BASE / "install", BASE / "home"
SHOTS = Path(sys.argv[1])
PORT = 8791
URL = f"http://127.0.0.1:{PORT}"
LOG = []


def say(msg: str) -> None:
    line = f"{time.strftime('%H:%M:%S')} {msg}"
    LOG.append(line)
    print(line, flush=True)


def git(repo: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True,
                          check=True, timeout=120).stdout.strip()


def release(version: str, mutate=None, note: str = "") -> None:
    init = SOURCE / "src" / "aido" / "__init__.py"
    text = init.read_text(encoding="utf-8")
    import re
    init.write_text(re.sub(r'__version__ = "[^"]+"', f'__version__ = "{version}"', text), encoding="utf-8")
    if mutate:
        mutate()
    git(SOURCE, "add", "-A")
    git(SOURCE, "commit", "-qm", f"test release {version}")
    sha = git(SOURCE, "rev-parse", "HEAD")
    message = (f"AIDO {version} (Testversion)\n\n{note}\n\n"
               f"AIDO-Release-Gates: passed commit={sha} A=ok B=ok lint=ok format=ok (Testversion: Gate-Zeile vom Testskript)\n")
    subprocess.run(["git", "-C", str(SOURCE), "tag", "-a", f"v{version}", "-F", "-"], input=message,
                   text=True, check=True)
    say(f"released v{version} at {sha[:10]}")


def add_migration(name: str) -> None:
    """Append a migration to the test version (schema +1)."""
    import re
    db = SOURCE / "src" / "aido" / "storage" / "database.py"
    text = db.read_text(encoding="utf-8")
    new, count = re.subn(
        r"\)(\r?\n)SCHEMA_VERSION = len\(MIGRATIONS\)",
        lambda m: f'    ("CREATE TABLE {name} (x INTEGER)",),{m.group(1)}){m.group(1)}SCHEMA_VERSION = len(MIGRATIONS)',
        text,
    )
    assert count == 1
    db.write_text(new, encoding="utf-8")


def health() -> str | None:
    try:
        with urllib.request.urlopen(f"{URL}/api/health", timeout=2) as r:
            return json.loads(r.read())["version"]
    except Exception:
        return None


def wait_version(version: str, timeout: float = 600) -> None:
    deadline = time.time() + timeout
    while time.time() < deadline:
        if health() == version:
            say(f"server answers with version {version}")
            return
        time.sleep(2)
    raise SystemExit(f"timeout waiting for {version}")


def api(path: str, payload=None, method=None):
    data = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(f"{URL}{path}", data=data, method=method or ("POST" if data else "GET"),
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read())


def main() -> None:
    SHOTS.mkdir(parents=True, exist_ok=True)
    if BASE.exists():
        shutil.rmtree(BASE, onexc=lambda f, p, e: (os.chmod(p, 0o700), f(p)))
    BASE.mkdir()
    subprocess.run(["git", "clone", "-q", "--no-hardlinks", str(DEV), str(SOURCE)], check=True)
    git(SOURCE, "checkout", "-q", "-B", "main", "HEAD")
    git(SOURCE, "config", "user.name", "AIDO Test")
    git(SOURCE, "config", "user.email", "test@example.invalid")
    release("0.5.0", note="Erste stabile Testversion.")
    release("0.5.1", lambda: add_migration("e2e_marker_v051"), note="Zweite Testversion mit Datenbank-Migration.")
    HOME.mkdir()
    (HOME / "config.yaml").write_text(f"port: {PORT}\n", encoding="utf-8")
    env = {**os.environ, "AIDO_HOME": str(HOME)}
    env.pop("PYTHONPATH", None)
    say("install-stable v0.5.0")
    out = subprocess.run([str(DEV / ".venv" / "Scripts" / "aido.exe"), "install-stable", "--source", str(SOURCE),
                          "--tag", "v0.5.0", "--root", str(ROOT)], env=env, capture_output=True, text=True)
    say(out.stdout.strip().splitlines()[-1] if out.stdout else out.stderr)
    assert out.returncode == 0, out.stderr
    base_python = Path(getattr(sys, "_base_executable", sys.executable))
    launcher_log = open(BASE / "launcher.log", "w", encoding="utf-8")
    launcher = subprocess.Popen([str(base_python), str(ROOT / "launcher.py")], env=env,
                                stdout=launcher_log, stderr=subprocess.STDOUT)
    try:
        wait_version("0.5.0", 120)
        demo = BASE / "demo"
        subprocess.run(["git", "init", "-q", "-b", "main", str(demo)], check=True)
        (demo / "README.md").write_text("demo\n", encoding="utf-8")
        git(demo, "-c", "user.name=t", "-c", "user.email=t@e.invalid", "add", "-A")
        git(demo, "-c", "user.name=t", "-c", "user.email=t@e.invalid", "commit", "-qm", "init")
        project = api("/api/projects", {"path": str(demo), "name": "demo"})
        api(f"/api/projects/{project['id']}/tasks", {"title": "Daten bleiben erhalten", "acceptance": "- x"})
        say("project and task created in v0.5.0")

        with sync_playwright() as p:
            browser = p.chromium.launch(channel="msedge")
            page = browser.new_page(viewport={"width": 1300, "height": 1100})
            page.on("dialog", lambda d: d.accept())

            def open_system():
                page.goto(f"{URL}/#system")
                page.reload()  # a hash-only goto would keep a card rendered before the restart
                page.wait_for_selector("#update-card h2")
                page.wait_for_timeout(800)

            def click_update(version: str):
                open_system()
                page.get_by_role("button", name="Nach Updates suchen").click()
                page.wait_for_selector(f"text=Update verfügbar", timeout=60000)
                page.locator("#update-card").screenshot(path=str(SHOTS / f"offer-{version}.png"))
                page.get_by_role("button", name=f"Auf {version} aktualisieren").click()
                page.get_by_role("button", name="Jetzt aktualisieren").click()
                say(f"clicked update to {version} in the GUI")

            # 1. regular update 0.5.0 -> 0.5.1
            click_update("0.5.1")
            wait_version("0.5.1", 600)
            page.wait_for_timeout(6000)
            open_system()
            page.locator("#update-card").screenshot(path=str(SHOTS / "after-0.5.1.png"))
            state = json.loads((ROOT / "update-state.json").read_text(encoding="utf-8"))
            say(f"update-state: {state.get('result')} backup={state.get('backup')}")
            assert state.get("result") == "succeeded"
            tasks = api(f"/api/projects/{project['id']}/tasks")["tasks"]
            assert [t["title"] for t in tasks] == ["Daten bleiben erhalten"]
            say("data preserved after update")

            # 2. a broken release appears later: automatic rollback to 0.5.1
            def break_serve():
                import re
                add_migration("e2e_marker_v052")
                cli = SOURCE / "src" / "aido" / "cli.py"
                text = cli.read_text(encoding="utf-8")
                # Fails only AFTER the database was migrated by this version.
                text, count = re.subn(
                    r"(\n(\s+)orchestrator = build_orchestrator\(config, paths, database\)\r?\n)",
                    lambda m: m.group(1) + m.group(2) + 'raise SystemExit("defekte Testversion nach Migration")\n',
                    text,
                    count=1,
                )
                assert count == 1
                cli.write_text(text, encoding="utf-8")
            release("0.5.2", break_serve, note="Defekte Testversion: migriert die Datenbank, startet dann nicht.")
            api(f"/api/projects/{project['id']}/tasks", {"title": "Aufgabe aus 0.5.1", "acceptance": "- y"})
            click_update("0.5.2")
            deadline = time.time() + 900
            while time.time() < deadline:
                state = json.loads((ROOT / "update-state.json").read_text(encoding="utf-8"))
                if state.get("phase") == "done" and state.get("to_version") == "v0.5.2":
                    break
                time.sleep(3)
            say(f"update-state: {state.get('result')} reason={state.get('reason')}")
            assert state.get("result") == "rolled_back"
            wait_version("0.5.1", 180)
            page.wait_for_timeout(6000)
            open_system()
            page.locator("#update-card").screenshot(path=str(SHOTS / "after-failed-0.5.2.png"))
            titles = [t["title"] for t in api(f"/api/projects/{project['id']}/tasks")["tasks"]]
            assert titles == ["Daten bleiben erhalten", "Aufgabe aus 0.5.1"], titles
            install = json.loads((ROOT / "install.json").read_text(encoding="utf-8"))
            say(f"install.json current={install['current']} previous={install.get('previous')} failed={install.get('failed')}")
            assert install["current"] == "v0.5.1" and install["previous"] == "v0.5.0"
            import sqlite3
            from contextlib import closing
            with closing(sqlite3.connect(HOME / "aido.db")) as conn:
                schema = conn.execute("PRAGMA user_version").fetchone()[0]
                tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master")}
            say(f"database after rollback: schema {schema}, v0.5.2 table present: {'e2e_marker_v052' in tables}")
            assert "e2e_marker_v052" not in tables and "e2e_marker_v051" in tables

            # 3. manual rollback to 0.5.0 via the button
            open_system()
            page.get_by_role("button", name="Zurück zu v0.5.0").click()
            page.get_by_role("button", name="Zurückkehren").click()
            say("clicked rollback to v0.5.0 in the GUI")
            wait_version("0.5.0", 300)
            page.wait_for_timeout(6000)
            open_system()
            page.locator("#update-card").screenshot(path=str(SHOTS / "after-rollback-0.5.0.png"))
            titles = [t["title"] for t in api(f"/api/projects/{project['id']}/tasks")["tasks"]]
            # 0.5.0 cannot read schema 0.5.1 wrote: the user confirmed the reset to the snapshot
            # taken before the update to 0.5.1, so the task created later is gone (as announced).
            assert titles == ["Daten bleiben erhalten"], titles
            say("manual rollback across a schema change: data reset to the pre-update snapshot (confirmed)")
            browser.close()
    finally:
        subprocess.run(["taskkill", "/PID", str(launcher.pid), "/T", "/F"], capture_output=True)
        launcher_log.close()
        (SHOTS / "e2e-log.txt").write_text("\n".join(LOG), encoding="utf-8")
    say("E2E PASSED")


if __name__ == "__main__":
    main()
