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

import contextlib
import os
import sys
import threading
from pathlib import Path
from typing import TYPE_CHECKING, Any

from aido import __version__
from aido.models import RunState
from aido.updater.install import Installation
from aido.updater.launcher import CoordinationError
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
        self._busy = False  # an update/rollback is reserved (atomic under _lock)
        self.gate = orchestrator.store.database.gate
        self._await_confirmation()

    # --- unconfirmed switch ----------------------------------------------------------------

    UNCONFIRMED = (
        "AIDO wartet auf die Bestätigung des Versionswechsels durch den Launcher (wenige Sekunden)."
    )
    WITHDRAW_FAILED = (
        "Ein abgebrochener Versionswechsel konnte nicht zurückgenommen werden "
        "(install.json nicht schreibbar) - bitte AIDO neu starten."
    )
    CONFIRM_POLL = 1.0

    @classmethod
    def protects_data(cls, maintenance: str | None) -> bool:
        """Maintenance states in which the launcher may still restore an older snapshot: any
        change accepted now (task, rules, plan import ...) could be erased, so the web API
        refuses every write, not only run and plan work."""
        return maintenance in (cls.UNCONFIRMED, cls.WITHDRAW_FAILED)

    def _unconfirmed(self) -> bool:
        """This server is the target of a switch the launcher has not confirmed yet (or the
        state cannot be read): work taken now could be erased by the launcher's rollback."""
        if self.installation is None or not self.launched:
            return False
        try:
            data = self.installation.data_for_update()
        except OSError:
            return True
        return bool(data.get("switching")) or data.get("current") != self.launched

    def _await_confirmation(self) -> None:
        """Maintenance (no run steps, starts or plans) until install.json confirms this version."""
        if self.installation is None or not self.launched:
            return
        try:
            data = self.installation.data_for_update()
        except OSError:
            data = {"switching": {"to": self.launched}}  # unreadable: wait as well
        if (data.get("switching") or {}).get("to") != self.launched:
            return
        self.orch.maintenance = self.UNCONFIRMED

        def wait() -> None:
            while self._unconfirmed():
                threading.Event().wait(self.CONFIRM_POLL)
            with self.orch.work_lock, self._lock:
                if self.orch.maintenance == self.UNCONFIRMED:
                    self.orch.maintenance = None

        threading.Thread(target=wait, name="aido-update-confirm", daemon=True).start()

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
        # During a switch the new version already answers before the launcher records it as
        # current (that happens right after the health check): it is the managed version then.
        switching_to = (data.get("switching") or {}).get("to")
        if self.launched not in (data.get("current"), switching_to):
            return "install.json passt nicht zur laufenden Version - bitte AIDO neu starten."
        prefix = Path(sys.prefix).resolve()
        if not str(prefix).startswith(str((inst.versions / self.launched).resolve())):
            return "Der laufende Python-Interpreter gehört nicht zur installierten Version."
        if data.get("launcher_protocol") != 1:
            return "Der Launcher muss für sichere Updates erneuert und AIDO neu gestartet werden."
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
        if self._busy:
            found.append("Ein Update oder eine Rückkehr läuft bereits.")
        # The launcher has not confirmed this version yet ("previous"/"current" still name the
        # versions before the switch): no update or rollback may be based on them.
        if self.orch.maintenance == self.UNCONFIRMED or (
            self.installation is not None and self.installation.data().get("switching")
        ):
            found.append("Der Versionswechsel wird gerade abgeschlossen - bitte kurz warten.")
        # Another AIDO process (e.g. a separate `aido scheduler`) would keep writing to the
        # database after the snapshot; its changes could be lost by a restore.
        lease = self.orch.store.lease_info("scheduler")
        if lease and _other_live_owner(lease):
            found.append("Ein anderer AIDO-Prozess hält den Scheduler - bitte zuerst beenden.")
        return found

    def _reserve(self) -> None:
        """Check for running work and reserve the operation in one step; blocks new work."""
        # work_lock: the same lock admits new runs and plans, so none can slip in between.
        try:
            with self.gate.lock(exclusive=True), self.orch.work_lock, self._lock:
                if self.gate.epoch != self.gate.read()["epoch"]:
                    raise UpdateError("Datenstand gewechselt; diesen AIDO-Prozess neu starten.")
                if self.gate.read()["blocked"]:
                    raise UpdateError("Ein AIDO-Update läuft bereits; Änderungen sind gesperrt.")
                if blockers := self.blockers():
                    raise UpdateError(" ".join(blockers))
                if self.installation is not None:
                    # Discoverable after a crash even BEFORE pending was recorded.
                    data = self.installation.data_for_update()
                    data["coordination_dir"] = str(self.gate.data_dir)
                    self.installation.save(data)
                    self.gate.close(self.installation.root)
                self._busy = True
                self.orch.maintenance = "Ein AIDO-Update wird vorbereitet."
        except (CoordinationError, OSError) as exc:
            raise UpdateError(str(exc)) from exc

    def _abort(self, inst: Installation) -> None:
        """Undo a reservation; keep the lock if a requested switch cannot be withdrawn.

        A switch that is still recorded would run at the next launcher start; releasing the
        maintenance lock then would let new work begin that the switch could overwrite.
        """
        try:
            inst.cancel_switch()
        except (OSError, CoordinationError):
            self.orch.maintenance = self.WITHDRAW_FAILED
            return
        self._release()

    def _release(self) -> None:
        with self._lock:
            if self.installation is not None:
                try:
                    with self.gate.lock(exclusive=True, wait=2):
                        self.gate.reopen(self.installation.root)
                except (OSError, CoordinationError):
                    self.orch.maintenance = self.WITHDRAW_FAILED
                    return
            self._busy = False
            self.orch.maintenance = None

    def _launcher_outdated(self) -> bool:
        """The running launcher is older than `<root>/launcher.py` (one AIDO restart helps)."""
        inst = self.installation
        if inst is None or self.managed_problem():
            return False
        import hashlib

        try:
            current = hashlib.sha256((inst.root / "launcher.py").read_bytes()).hexdigest()
        except OSError:
            return False
        return inst.data().get("launcher_sha") != current

    def _work_in_flight(self) -> bool:
        """Runs or plans that got going despite the lock (e.g. started just before it)."""
        if any(
            run.state is RunState.RUNNING or run.active_task_id
            for run in self.orch.store.open_runs()
        ):
            return True
        return any(
            p["status"] == "running"
            for project_id in self.orch.store.list_project_ids()
            for p in self.orch.store.list_plans(project_id, 5)
        )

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
            "launcher_restart_needed": self._launcher_outdated(),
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
        self._reserve()
        try:
            self.check()  # fresh: the tag must still be released right now
            release = next((r for r in self._releases or [] if r.tag == tag), None)
            if release is None:
                raise UpdateError(f"{tag} gibt es in der Update-Quelle nicht.")
            if not release.trusted:
                raise UpdateError(f"{tag} wird nicht angeboten: " + "; ".join(release.problems))
            mirror = inst.mirror(
                self.config.update_source or None, self.config.update_branch or None
            )
            inst.progress(
                reset=True,
                phase="preparing",
                kind="update",
                from_version=self.launched,
                to_version=tag,
                message=f"Update {self.launched} -> {tag} wird vorbereitet",
            )
        except BaseException:
            self._release()
            raise

        def work() -> None:
            restarting = False
            try:
                prepared = inst.prepare(
                    tag,
                    release.commit,
                    mirror,
                    progress=lambda m: inst.progress(message=m),
                )
                if prepared.get("coordination_protocol") != 1:
                    raise SourceError(
                        "Die Zielversion unterstützt keine sichere Update-Koordination."
                    )
                if self._work_in_flight():
                    raise SourceError("Inzwischen hat Arbeit begonnen - Update abgebrochen.")
                inst.install_launcher_from(tag)
                inst.request_switch(
                    tag,
                    kind="update",
                    data_dir=self.gate.data_dir,
                    config_file=self.paths.config_file,
                    port=self.config.port,
                    host=self.config.host,
                )
                restarting = True
                inst.progress(phase="restarting", message="AIDO startet mit der neuen Version neu")
            except Exception as exc:  # noqa: BLE001 - any failure must end "preparing"
                restarting = False
                # e.g. a full disk: the release in `finally` must happen anyway
                with contextlib.suppress(OSError):
                    inst.progress(
                        phase="done",
                        result="failed",
                        reason=str(exc) or type(exc).__name__,
                        message=f"Vorbereitung fehlgeschlagen, nichts geändert: {exc!r}",
                    )
            finally:
                if not restarting:
                    self._abort(inst)
            if restarting and self.lifecycle is not None:
                self.lifecycle.request_restart()

        self._worker = threading.Thread(target=work, name="aido-update", daemon=True)
        self._worker.start()
        return self.status()

    def rollback(self, confirm_restore: bool) -> dict[str, Any]:
        inst = self._require_managed()
        self._reserve()
        try:
            return self._rollback(inst, confirm_restore)
        except BaseException:
            self._abort(inst)
            raise

    def _rollback(self, inst: Installation, confirm_restore: bool) -> dict[str, Any]:
        data = inst.data()
        previous = data.get("previous")
        if not previous or not inst.complete(previous):
            raise UpdateError("Es gibt keine vorherige Version, zu der zurückgekehrt werden kann.")
        versions = data.get("versions") or {}
        old_schema = (versions.get(previous) or {}).get("schema")
        from aido.storage.database import SCHEMA_VERSION

        restore = None
        if old_schema is None or old_schema < SCHEMA_VERSION:
            # The snapshot taken when switching from `previous` to the running version - it has
            # the schema `previous` can read. Bound to the versions, not to the last state file.
            backup = next(
                (
                    b
                    for b in reversed(data.get("backups") or [])
                    if b.get("from_version") == previous
                    and b.get("to_version") == self.launched
                    and Path(str(b.get("path"))).is_dir()
                ),
                None,
            )
            if backup is None or (old_schema is not None and backup.get("schema") != old_schema):
                raise UpdateError(
                    f"{previous} kann die Datenbank dieser Version nicht lesen, und es gibt keine "
                    "passende Datensicherung vom Wechsel - Rückkehr nicht verlustfrei möglich."
                )
            if not confirm_restore:
                raise UpdateError(
                    f"{previous} kennt das neuere Datenbankformat nicht. Die Rückkehr setzt Daten "
                    "und Einstellungen auf die Sicherung vor dem Update zurück "
                    f"({backup['path']}); Änderungen seitdem gehen verloren. Bitte ausdrücklich "
                    "bestätigen."
                )
            restore = backup
        inst.request_switch(
            previous,
            kind="rollback",
            data_dir=self.gate.data_dir,
            config_file=self.paths.config_file,
            port=self.config.port,
            host=self.config.host,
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


def _other_live_owner(lease: dict[str, Any]) -> bool:
    """True if a not yet expired scheduler lease belongs to another process."""
    from datetime import UTC, datetime

    try:
        expires = datetime.fromisoformat(str(lease["expires_at"]))
    except (KeyError, ValueError):
        return False
    if expires.tzinfo is None or expires <= datetime.now(UTC):
        return False
    parts = str(lease.get("owner_id", "")).split(":")
    return len(parts) < 2 or parts[1] != str(os.getpid())
