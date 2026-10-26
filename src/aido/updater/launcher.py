"""AIDO launcher: starts the installed AIDO version and switches versions safely.

Standard library only and independent of the ``aido`` package, because it must keep
working while the version it starts is being replaced. It lives in the install root
(``<root>/launcher.py``) next to ``install.json`` and ``versions/<tag>/``:

    <root>/install.json      {"current": "v0.4.0", "previous": "v0.3.0", "pending": {...}}
    <root>/versions/<tag>/   one complete installation per version (source + venv)
    <root>/update-state.json result of the last switch, shown in the GUI

Loop: start ``versions/<current>`` (``python -m aido serve``) and wait. Exit code 75
means "restart requested" (an update or rollback was prepared): if ``pending`` names
another version, the launcher

1. snapshots the database (SQLite backup API, the old server has already exited, so
   nothing writes any more) and the config file into the data directory,
2. makes the pending version current and starts it,
3. waits until ``/api/health`` answers with exactly that version (or gives up after
   ``HEALTH_TIMEOUT`` seconds or when the process dies),
4. on failure stops it, restores the snapshot and starts the previous version again.

Every step is written to ``update-state.json``. Any other exit code ends the launcher.
"""

from __future__ import annotations

import json
import os
import shutil
import sqlite3
import subprocess
import sys
import time
import urllib.error
import urllib.request
from contextlib import closing
from pathlib import Path
from typing import Any

RESTART_EXIT_CODE = 75
HEALTH_TIMEOUT = 120.0
STOP_TIMEOUT = 20.0
DB_FILE_NAME = "aido.db"


def _now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S%z")


def read_json(path: Path) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def write_json(path: Path, data: dict[str, Any]) -> None:
    """Atomic replace, so a crash never leaves half a file."""
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, path)


def version_python(root: Path, tag: str) -> Path:
    venv = root / "versions" / tag / "venv"
    return venv / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


class Launcher:
    def __init__(
        self, root: Path, args: list[str] | None = None, env: dict[str, str] | None = None
    ):
        self.root = root
        self.args = list(args or [])
        self.env = dict(os.environ if env is None else env)
        self.install_file = root / "install.json"
        self.state_file = root / "update-state.json"

    # --- helpers --------------------------------------------------------------------

    def install(self) -> dict[str, Any]:
        return read_json(self.install_file)

    def state(self, **fields: Any) -> None:
        data = read_json(self.state_file)
        if fields.get("phase") == "switching":
            data = {}
        data.update(fields)
        data.setdefault("log", [])
        if "message" in fields:
            data["log"].append(f"{_now()} {fields['message']}")
        data["updated_at"] = _now()
        write_json(self.state_file, data)

    def start(self, tag: str) -> subprocess.Popen[bytes]:
        python = version_python(self.root, tag)
        if not python.is_file():
            raise FileNotFoundError(f"version {tag} is not installed ({python})")
        env = dict(self.env)
        env["AIDO_INSTALL_ROOT"] = str(self.root)
        env["AIDO_LAUNCHED_VERSION"] = tag
        env.pop("PYTHONPATH", None)  # the installed version must import only itself
        return subprocess.Popen([str(python), "-m", "aido", "serve", *self.args], env=env)  # noqa: S603

    def healthy(
        self, process: subprocess.Popen[bytes], port: int, version: str
    ) -> tuple[bool, str]:
        deadline = time.monotonic() + HEALTH_TIMEOUT
        url = f"http://127.0.0.1:{port}/api/health"
        last = "no answer"
        while time.monotonic() < deadline:
            if process.poll() is not None:
                return False, f"process ended with exit code {process.returncode}"
            try:
                with urllib.request.urlopen(url, timeout=3) as response:  # noqa: S310 - loopback
                    data = json.loads(response.read().decode("utf-8"))
                if data.get("version") == version.lstrip("v"):
                    return True, "healthy"
                last = f"answered with version {data.get('version')!r}"
            except (urllib.error.URLError, OSError, ValueError) as exc:
                last = str(exc)
            time.sleep(1.0)
        return False, f"no healthy answer within {HEALTH_TIMEOUT:.0f} s ({last})"

    @staticmethod
    def stop(process: subprocess.Popen[bytes]) -> None:
        if process.poll() is not None:
            return
        process.terminate()
        try:
            process.wait(STOP_TIMEOUT)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(STOP_TIMEOUT)

    # --- data snapshot ------------------------------------------------------------------

    @staticmethod
    def snapshot(data_dir: Path, config_file: Path | None, target: Path) -> Path:
        target.mkdir(parents=True, exist_ok=True)
        source = data_dir / DB_FILE_NAME
        if source.is_file():
            # closing(): sqlite3's own context manager only commits; an open handle would keep
            # the file locked on Windows and make a later restore fail.
            with (
                closing(sqlite3.connect(source)) as src,
                closing(sqlite3.connect(target / DB_FILE_NAME)) as dst,
            ):
                src.backup(dst)
        if config_file is not None and config_file.is_file():
            shutil.copy2(config_file, target / config_file.name)
        if os.name == "posix":
            for item in target.iterdir():
                item.chmod(0o600)
        return target

    @staticmethod
    def restore(backup: Path, data_dir: Path) -> None:
        saved = backup / DB_FILE_NAME
        if not saved.is_file():
            return
        for suffix in ("-wal", "-shm", "-journal"):
            (data_dir / (DB_FILE_NAME + suffix)).unlink(missing_ok=True)
        target = data_dir / DB_FILE_NAME
        tmp = data_dir / (DB_FILE_NAME + ".restore")
        shutil.copy2(saved, tmp)
        if os.name == "posix":
            tmp.chmod(0o600)
        os.replace(tmp, target)

    # --- switching ----------------------------------------------------------------------

    def switch(self) -> subprocess.Popen[bytes] | None:
        """Apply ``pending``; returns the running process of the version that ended up current."""
        install = self.install()
        pending = install.get("pending") or {}
        target = pending.get("to")
        current = install.get("current")
        if not target or target == current and not pending.get("restore_backup"):
            install.pop("pending", None)
            write_json(self.install_file, install)
            return None
        data_dir = Path(pending["data_dir"])
        config_file = Path(pending["config_file"]) if pending.get("config_file") else None
        port = int(pending.get("port") or 8000)
        kind = pending.get("kind", "update")
        self.state(
            phase="switching",
            kind=kind,
            from_version=current,
            to_version=target,
            message=f"{kind}: {current} -> {target}",
        )
        backup = self.snapshot(
            data_dir, config_file, data_dir / "update-backups" / time.strftime("%Y%m%d-%H%M%S")
        )
        self.state(backup=str(backup), message=f"data snapshot in {backup}")
        if pending.get("restore_backup"):
            # Rollback to a version that cannot read the newer schema: the user confirmed that
            # the database returns to the snapshot taken before the update.
            self.restore(Path(pending["restore_backup"]), data_dir)
            self.state(message=f"database restored from {pending['restore_backup']}")
        before = install.get("previous")  # restored if the switch fails
        install.update({"current": target, "previous": current})
        install.pop("pending", None)
        write_json(self.install_file, install)
        try:
            process = self.start(target)
        except OSError as exc:
            return self._rollback(
                install, current, before, target, backup, data_dir, f"start failed: {exc}"
            )
        ok, detail = self.healthy(process, port, target)
        if ok:
            self.state(phase="done", result="succeeded", message=f"{target} is running ({detail})")
            return process
        self.stop(process)
        return self._rollback(install, current, before, target, backup, data_dir, detail)

    def _rollback(
        self,
        install: dict[str, Any],
        previous: str | None,
        before: str | None,
        failed: str,
        backup: Path,
        data_dir: Path,
        reason: str,
    ) -> subprocess.Popen[bytes] | None:
        self.state(message=f"{failed} failed: {reason}; restoring {previous}")
        self.restore(backup, data_dir)
        # The failed version is never offered as "previous": the rollback target stays the same.
        install.update({"current": previous, "previous": before, "failed": failed})
        write_json(self.install_file, install)
        if not previous:
            self.state(phase="done", result="failed", message="no previous version to return to")
            return None
        process = self.start(previous)
        self.state(
            phase="done",
            result="rolled_back",
            reason=reason,
            message=f"back on {previous}; data restored from {backup}",
        )
        return process

    def run(self) -> int:
        install = self.install()
        process: subprocess.Popen[bytes] | None
        # A pending switch is finished first (e.g. the launcher was restarted during one).
        process = self.switch() if install.get("pending") else None
        if process is None:
            current = install.get("current")
            if not current:
                print("AIDO is not installed here (install.json has no current version).")
                return 1
            process = self.start(self.install().get("current") or current)
        while True:
            try:
                code = process.wait()
            except KeyboardInterrupt:
                self.stop(process)
                return 0
            if code != RESTART_EXIT_CODE:
                return code
            next_process = self.switch()
            process = next_process or self.start(self.install()["current"])


def main(argv: list[str] | None = None) -> int:
    root = Path(__file__).resolve().parent
    return Launcher(root, list(sys.argv[1:] if argv is None else argv)).run()


if __name__ == "__main__":
    sys.exit(main())
