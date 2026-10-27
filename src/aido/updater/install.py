"""The stable AIDO installation: versions side by side, prepared before they are switched to.

Layout (per user, no administrator rights; the data directories are separate and stay):

    <root>/launcher.py            supervisor (aido.updater.launcher, copied at install time)
    <root>/AIDO starten.cmd       start script (Windows) / aido-start.command (macOS)
    <root>/install.json           source, release branch, current/previous version, versions
    <root>/source.git             bare mirror of the update source
    <root>/versions/<tag>/src     exact checkout of the release commit
    <root>/versions/<tag>/venv    own virtual environment with a normal (non-editable) install
    <root>/update-state.json      progress and result of the last update/rollback

A version is complete only when ``versions/<tag>/aido-version.json`` exists (written last);
anything else is rebuilt. The running version is never touched while it runs.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from aido.updater import launcher as launcher_module
from aido.updater.launcher import read_json, read_json_strict, write_json
from aido.updater.releases import Mirror, Release, SourceError

STEP_TIMEOUT = 900.0
Progress = Callable[[str], None]


def default_root(platform: str | None = None, env: dict[str, str] | None = None) -> Path:
    platform = platform or sys.platform
    env = dict(os.environ if env is None else env)
    home = Path.home()
    if platform.startswith("win"):
        return Path(env.get("LOCALAPPDATA") or home / "AppData" / "Local") / "Programs" / "AIDO"
    if platform == "darwin":
        return home / "Applications" / "AIDO"
    return Path(env.get("XDG_DATA_HOME") or home / ".local" / "share") / "aido-app"


def _python_of(venv: Path) -> Path:
    return venv / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


class Installation:
    def __init__(self, root: Path) -> None:
        self.root = root
        self.install_file = root / "install.json"
        self.state_file = root / "update-state.json"
        self.versions = root / "versions"

    # --- state ---------------------------------------------------------------------------

    def data(self) -> dict[str, Any]:
        """For display; an unreadable file looks empty."""
        return read_json(self.install_file)

    def data_for_update(self) -> dict[str, Any]:
        """For read-modify-write: raises OSError instead of writing a stub over an unreadable
        file (a withdrawn switch would otherwise only seem withdrawn)."""
        return read_json_strict(self.install_file)

    def save(self, data: dict[str, Any]) -> None:
        self.root.mkdir(parents=True, exist_ok=True)
        write_json(self.install_file, data)

    def state(self) -> dict[str, Any]:
        return read_json(self.state_file)

    def progress(self, *, reset: bool = False, **fields: Any) -> None:
        """Update ``update-state.json`` (``reset`` starts a new operation)."""
        data = {} if reset else self.state()
        data.update(fields)
        data.setdefault("log", [])
        if "message" in fields:
            data["log"].append(f"{time.strftime('%Y-%m-%dT%H:%M:%S%z')} {fields['message']}")
        data["updated_at"] = time.strftime("%Y-%m-%dT%H:%M:%S%z")
        self.root.mkdir(parents=True, exist_ok=True)
        write_json(self.state_file, data)

    def mirror(self, source: str | None = None, branch: str | None = None) -> Mirror:
        data = self.data()
        chosen = source or data.get("source")
        if not chosen:
            raise SourceError("Für diese Installation ist keine Update-Quelle eingetragen.")
        return Mirror(self.root / "source.git", chosen, branch or data.get("branch") or "main")

    def complete(self, tag: str) -> bool:
        return (self.versions / tag / "aido-version.json").is_file()

    # --- preparing a version -------------------------------------------------------------

    def prepare(
        self,
        tag: str,
        commit: str,
        mirror: Mirror,
        *,
        progress: Progress = lambda _m: None,
        base_python: Path | None = None,
        unreleased: bool = False,
    ) -> dict[str, Any]:
        """Build ``versions/<tag>`` from ``commit`` of the mirror; returns its record."""
        target = self.versions / tag
        if self.complete(tag):
            record = read_json(target / "aido-version.json")
            if record.get("commit") == commit:
                if record.get("coordination_protocol") != launcher_module.COORDINATION_PROTOCOL:
                    raise SourceError(
                        "Die vorbereitete Version unterstützt keine sichere Koordination."
                    )
                progress(f"{tag} ist bereits vorbereitet")
                return record
        if tag == self.data().get("current"):
            raise SourceError(f"{tag} läuft gerade und wird nicht neu aufgebaut.")
        if target.exists():
            shutil.rmtree(target)
        target.mkdir(parents=True)
        src, venv = target / "src", target / "venv"
        progress(f"Quellcode von {tag} ({commit[:12]}) wird ausgecheckt")
        _run(
            [
                "git",
                "-c",
                "core.hooksPath=" + str(target / "no-hooks"),
                "clone",
                "--quiet",
                "--no-checkout",
                "--no-hardlinks",
                str(mirror.path),
                str(src),
            ]
        )
        _run(
            [
                "git",
                "-C",
                str(src),
                "-c",
                "core.hooksPath=" + str(target / "no-hooks"),
                "checkout",
                "--quiet",
                "--detach",
                commit,
            ]
        )
        head = _run(["git", "-C", str(src), "rev-parse", "HEAD"]).strip()
        if head != commit:
            raise SourceError(f"Checkout von {tag} ergab {head[:12]} statt {commit[:12]}.")
        progress("eigene Python-Umgebung wird angelegt")
        python = base_python or Path(getattr(sys, "_base_executable", "") or sys.executable)
        _run([str(python), "-m", "venv", str(venv)])
        progress("AIDO und Abhängigkeiten (pyproject.toml, mit Testwerkzeugen) werden installiert")
        _run(
            [
                str(_python_of(venv)),
                "-m",
                "pip",
                "install",
                "--quiet",
                "--disable-pip-version-check",
                "--no-input",
                # dev extras (pytest, ruff, httpx): the stable AIDO can then test projects - also
                # its own development repository - with its own interpreter.
                f"{src}[dev]",
            ]
        )
        progress("Selbsttest der neuen Version")
        out = _run([str(_python_of(venv)), "-m", "aido", "--version"], env_extra={"PYTHONPATH": ""})
        expected = tag.lstrip("v") if not unreleased else None
        if expected and expected not in out:
            raise SourceError(f"Die neue Version meldet {out.strip()!r} statt {expected}.")
        schema = _run(
            [
                str(_python_of(venv)),
                "-c",
                "from aido.storage.database import SCHEMA_VERSION; print(SCHEMA_VERSION)",
            ],
            env_extra={"PYTHONPATH": ""},
        ).strip()
        protocol = _run(
            [
                str(_python_of(venv)),
                "-c",
                "from aido.updater.launcher import COORDINATION_PROTOCOL; "
                "print(COORDINATION_PROTOCOL)",
            ],
            env_extra={"PYTHONPATH": ""},
        ).strip()
        if protocol != str(launcher_module.COORDINATION_PROTOCOL):
            raise SourceError("Diese Version unterstützt die sichere Update-Koordination nicht.")
        record = {
            "tag": tag,
            "commit": commit,
            "version": out.strip().split()[-1] if out.strip() else None,
            "schema": int(schema) if schema.isdigit() else None,
            "coordination_protocol": int(protocol),
            "unreleased": unreleased,
            "installed_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        }
        write_json(target / "aido-version.json", record)
        data = self.data_for_update()
        data.setdefault("versions", {})[tag] = record
        self.save(data)
        progress(f"{tag} ist vorbereitet")
        return record

    # --- switching (done by the launcher after the server exited) ------------------------

    def request_switch(
        self,
        to: str,
        *,
        kind: str,
        data_dir: Path,
        config_file: Path | None,
        port: int,
        host: str = "127.0.0.1",
        restore_backup: dict[str, Any] | None = None,
    ) -> None:
        if not self.complete(to):
            raise SourceError(f"{to} ist nicht vollständig installiert.")
        data = self.data_for_update()
        data["pending"] = {
            "to": to,
            "kind": kind,
            "data_dir": str(data_dir),
            "config_file": str(config_file) if config_file else None,
            "port": port,
            "host": host,
            "restore_backup": restore_backup,
            "requested_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        }
        self.save(data)

    def cancel_switch(self) -> None:
        """Drop a requested but not yet started switch (preparation failed afterwards)."""
        data = self.data_for_update()
        if data.pop("pending", None) is not None:
            self.save(data)

    def install_launcher_from(self, tag: str) -> None:
        """Use the launcher of the prepared version from the next start on.

        The running launcher keeps its code in memory for this switch; a launcher fix thus
        reaches existing installations with their first update.
        """
        source = self.versions / tag / "src" / "src" / "aido" / "updater" / "launcher.py"
        if not source.is_file():
            return
        target = self.root / "launcher.py"
        if target.is_file() and target.read_bytes() == source.read_bytes():
            return
        tmp = self.root / "launcher.py.new"
        shutil.copy2(source, tmp)
        os.replace(tmp, target)

    # --- first installation ----------------------------------------------------------------

    def bootstrap(
        self,
        source: str,
        *,
        branch: str = "main",
        tag: str | None = None,
        ref: str | None = None,
        progress: Progress = print,
        base_python: Path | None = None,
    ) -> dict[str, Any]:
        """Install the first version: a released tag, or (explicitly) an unreleased commit."""
        mirror = Mirror(self.root / "source.git", source, branch)
        progress(f"Quelle {mirror.source} wird gespiegelt")
        mirror.fetch()
        if tag:
            release = next((r for r in mirror.releases(None) if r.tag == tag), None)
            if release is None:
                raise SourceError(f"Tag {tag} gibt es in der Quelle nicht.")
            if not release.trusted:
                raise SourceError(f"{tag} ist nicht freigegeben: " + "; ".join(release.problems))
            name, commit, unreleased = tag, release.commit, False
        elif ref:
            if ref.startswith("-") or ".." in ref:
                raise SourceError(f"Ungültige Referenz {ref!r}.")
            # Only the release branch and tags are mirrored; fetch the named ref explicitly.
            mirror.run("fetch", "--quiet", mirror.source, ref)
            commit = mirror.run("rev-parse", "--verify", "FETCH_HEAD^{commit}").stdout.strip()
            name, unreleased = f"dev-{commit[:10]}", True
        else:
            releases = [r for r in mirror.releases(None) if r.trusted]
            if not releases:
                raise SourceError("Die Quelle hat noch keine freigegebene Version (Tag).")
            name, commit, unreleased = releases[0].tag, releases[0].commit, False
        data = self.data_for_update()
        data.update({"source": mirror.source, "branch": branch})
        self.save(data)
        record = self.prepare(
            name, commit, mirror, progress=progress, base_python=base_python, unreleased=unreleased
        )
        data = self.data_for_update()
        data["current"] = name
        self.save(data)
        self.install_launcher()
        progress(f"Installiert: {name} in {self.root}")
        return record

    def install_launcher(self) -> None:
        shutil.copy2(Path(launcher_module.__file__), self.root / "launcher.py")
        python = Path(getattr(sys, "_base_executable", "") or sys.executable)
        if os.name == "nt":
            pyw = python.with_name("python.exe")
            script = (
                "@echo off\r\n"
                "rem Startet die stabile AIDO-Installation (Updates per Knopfdruck in der GUI).\r\n"
                f'"{pyw}" "%~dp0launcher.py" %*\r\n'
                "if errorlevel 1 pause\r\n"
            )
            (self.root / "AIDO starten.cmd").write_text(script, encoding="utf-8")
        else:
            script = f'#!/bin/sh\nexec "{python}" "$(dirname "$0")/launcher.py" "$@"\n'
            path = self.root / "aido-start.command"
            path.write_text(script, encoding="utf-8")
            path.chmod(0o755)


def _run(argv: list[str], env_extra: dict[str, str] | None = None) -> str:
    env = dict(os.environ)
    for name in ("GIT_DIR", "GIT_WORK_TREE", "PYTHONPATH", "VIRTUAL_ENV"):
        env.pop(name, None)
    env.update({k: v for k, v in (env_extra or {}).items() if v})
    env["GIT_TERMINAL_PROMPT"] = "0"
    result = subprocess.run(  # noqa: S603 - fixed argument lists, no shell
        argv,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=STEP_TIMEOUT,
        env=env,
    )
    if result.returncode != 0:
        tail = (result.stderr or result.stdout).strip()[-600:]
        step = f"{Path(argv[0]).name} {argv[1] if len(argv) > 1 else ''}".strip()
        raise SourceError(f"Schritt fehlgeschlagen ({step}): {tail}")
    return result.stdout


def release_by_tag(releases: list[Release], tag: str) -> Release | None:
    return next((r for r in releases if r.tag == tag), None)


def dumps(data: Any) -> str:
    return json.dumps(data, ensure_ascii=False, indent=2)
