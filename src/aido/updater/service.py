"""Update/rollback of the running stable installation, as offered in the GUI.

The server prepares a new version completely (checkout, own venv, install, self-test)
while it keeps running, then records the switch in ``install.json`` and ends with exit
code 75. The launcher snapshots the data, starts the new version and checks it; on any
problem it restores the snapshot and starts the previous version again
(``aido.updater.launcher``).

Updates are refused while work is in flight (an open run that is running or has an
agent call active, a plan being created): the user pauses or finishes it first, so no
development work is interrupted unnoticed.
"""

from __future__ import annotations

import os
import sys
import threading
from pathlib import Path
from typing import TYPE_CHECKING, Any

from aido import __version__
from aido.models import RunState
from aido.updater.install import Installation
from aido.updater.releases import Release, SourceError, parse_version

if TYPE_CHECKING:
    from aido.config import AidoConfig, AidoPaths
    from aido.engine.scheduler import Orchestrator
    from aido.web.server import Lifecycle


class UpdateError(Exception):
    """An update action is not possible now (German message for the GUI)."""


class UpdateService:
    def __init__(
        self,
        orchestrator: Orchestrator,
        config: AidoConfig,
        paths: AidoPaths,
        lifecycle: Lifecycle | None,
        env: dict[str, str] | None = None,
    ) -> None:
        self.orch = orchestrator
        self.config = config
        self.paths = paths
        self.lifecycle = lifecycle
        env = dict(os.environ if env is None else env)
        root = env.get("AIDO_INSTALL_ROOT")
        self.installation = Installation(Path(root)) if root else None
        self.launched = env.get("AIDO_LAUNCHED_VERSION")
        self._releases: list[Release] | None = None
        self._checked_at: str | None = None
        self._lock = threading.Lock()
        self._worker: threading.Thread | None = None

    # --- status --------------------------------------------------------------------------

    def managed_problem(self) -> str | None:
        inst = self.installation
        if inst is None or not self.launched:
            return (
                "Diese AIDO läuft nicht aus der stabilen Installation (z. B. aus einem "
                "Entwicklungsordner). Updates per Knopfdruck gibt es nur für die über "
                "„AIDO starten“ gestartete Installation – so bleibt Entwicklung getrennt."
            )
        data = inst.data()
        if data.get("current") != self.launched:
            return "install.json passt nicht zur laufenden Version - bitte AIDO neu starten."
        prefix = Path(sys.prefix).resolve()
        if not str(prefix).startswith(str((inst.versions / self.launched).resolve())):
            return "Der laufende Python-Interpreter gehört nicht zur installierten Version."
        return None

    def blockers(self) -> list[str]:
        found = []
        for run in self.orch.store.open_runs():
            if run.state is RunState.RUNNING or run.active_task_id:
                found.append(
                    f"Run {run.id} arbeitet noch - bitte pausieren oder nach der aktuellen "
                    "Aufgabe stoppen lassen."
                )
        for project_id in self.orch.store.list_project_ids():
            if any(p["status"] == "running" for p in self.orch.store.list_plans(project_id, 5)):
                found.append("Ein Plan wird gerade erstellt - bitte abwarten.")
        if self._worker is not None and self._worker.is_alive():
            found.append("Ein Update wird bereits vorbereitet.")
        return found

    def status(self) -> dict[str, Any]:
        problem = self.managed_problem()
        inst = self.installation
        data = inst.data() if inst else {}
        releases = self._releases or []
        offered = next((r for r in releases if r.trusted), None)
        previous = data.get("previous")
        return {
            "installed": __version__,
            "launched": self.launched,
            "managed": problem is None,
            "managed_problem": problem,
            "root": str(inst.root) if inst else None,
            "source": self.config.update_source or data.get("source"),
            "branch": self.config.update_branch or data.get("branch") or "main",
            "require_signature": self.config.update_require_signature,
            "current": data.get("current"),
            "previous": previous,
            "previous_info": (data.get("versions") or {}).get(previous) if previous else None,
            "current_info": (data.get("versions") or {}).get(data.get("current") or ""),
            "checked_at": self._checked_at,
            "available": offered.to_json() if offered else None,
            "releases": [r.to_json() for r in releases[:10]],
            "blockers": self.blockers(),
            "state": inst.state() if inst else {},
        }

    # --- actions -------------------------------------------------------------------------

    def _require_managed(self) -> Installation:
        problem = self.managed_problem()
        if problem or self.installation is None:
            raise UpdateError(problem or "keine Installation")
        return self.installation

    def check(self) -> dict[str, Any]:
        inst = self._require_managed()
        mirror = inst.mirror(self.config.update_source or None, self.config.update_branch or None)
        try:
            mirror.fetch()
            releases = mirror.releases(__version__, self.config.update_require_signature)
        except SourceError as exc:
            raise UpdateError(str(exc)) from exc
        current_commit = ((inst.data().get("versions") or {}).get(self.launched or "") or {}).get(
            "commit"
        )
        for release in releases[:3]:
            release.changes = mirror.changes(current_commit, release.commit)
        from datetime import UTC, datetime

        with self._lock:
            self._releases = releases
            self._checked_at = datetime.now(UTC).isoformat(timespec="seconds")
        return self.status()

    def install(self, tag: str) -> dict[str, Any]:
        inst = self._require_managed()
        if blockers := self.blockers():
            raise UpdateError(" ".join(blockers))
        self.check()  # fresh: the tag must still be released right now
        release = next((r for r in self._releases or [] if r.tag == tag), None)
        if release is None:
            raise UpdateError(f"{tag} gibt es in der Update-Quelle nicht.")
        if not release.trusted:
            raise UpdateError(f"{tag} wird nicht angeboten: " + "; ".join(release.problems))
        mirror = inst.mirror(self.config.update_source or None, self.config.update_branch or None)
        inst.progress(
            reset=True,
            phase="preparing",
            kind="update",
            from_version=self.launched,
            to_version=tag,
            message=f"Update {self.launched} -> {tag} wird vorbereitet",
        )

        def work() -> None:
            try:
                inst.prepare(
                    tag,
                    release.commit,
                    mirror,
                    progress=lambda m: inst.progress(message=m),
                )
                inst.request_switch(
                    tag,
                    kind="update",
                    data_dir=self.paths.data_dir,
                    config_file=self.paths.config_file,
                    port=self.config.port,
                )
                inst.progress(phase="restarting", message="AIDO startet mit der neuen Version neu")
            except (SourceError, OSError) as exc:
                inst.progress(
                    phase="done",
                    result="failed",
                    reason=str(exc),
                    message=f"Vorbereitung fehlgeschlagen, nichts geändert: {exc}",
                )
                return
            if self.lifecycle is not None:
                self.lifecycle.request_restart()

        self._worker = threading.Thread(target=work, name="aido-update", daemon=True)
        self._worker.start()
        return self.status()

    def rollback(self, confirm_restore: bool) -> dict[str, Any]:
        inst = self._require_managed()
        if blockers := self.blockers():
            raise UpdateError(" ".join(blockers))
        data = inst.data()
        previous = data.get("previous")
        if not previous or not inst.complete(previous):
            raise UpdateError("Es gibt keine vorherige Version, zu der zurückgekehrt werden kann.")
        versions = data.get("versions") or {}
        old_schema = (versions.get(previous) or {}).get("schema")
        from aido.storage.database import SCHEMA_VERSION

        restore = None
        if old_schema is None or old_schema < SCHEMA_VERSION:
            backup = inst.state().get("backup")
            if not backup or not Path(backup).is_dir():
                raise UpdateError(
                    f"{previous} kann die Datenbank dieser Version nicht lesen, und es gibt keine "
                    "Datensicherung vom Update - Rückkehr nicht verlustfrei möglich."
                )
            if not confirm_restore:
                raise UpdateError(
                    f"{previous} kennt das neuere Datenbankformat nicht. Die Rückkehr setzt die "
                    f"Daten auf die Sicherung vor dem Update zurück ({backup}); Änderungen seitdem "
                    "gehen verloren. Bitte ausdrücklich bestätigen."
                )
            restore = Path(backup)
        inst.request_switch(
            previous,
            kind="rollback",
            data_dir=self.paths.data_dir,
            config_file=self.paths.config_file,
            port=self.config.port,
            restore_backup=restore,
        )
        inst.progress(
            reset=True,
            phase="restarting",
            kind="rollback",
            to_version=previous,
            message=f"Rückkehr zu {previous}",
        )
        if self.lifecycle is not None:
            self.lifecycle.request_restart()
        return self.status()


def newer(a: str, b: str) -> bool:
    va, vb = parse_version(a), parse_version(b)
    return bool(va and vb and va > vb)
