"""Checks before a run starts: allowlisted commands, isolation, real-call permission,
logins, the model choice of the user's providers, task quality and where the run continues.

Part of :class:`aido.engine.scheduler.Orchestrator` (a mixin: it uses the orchestrator's
store, Git factory, routing and sandbox). Every refusal is a ``RunStartError`` whose message
is shown to the user unchanged.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from aido.agents.base import AgentError
from aido.agents.capabilities import worker_isolation_problem
from aido.agents.process import api_key_violations
from aido.engine.quality import check_task, duplicate_issue, near_duplicates
from aido.engine.routing import RoutingError
from aido.git.repo import GitRepo
from aido.models import ProjectSettings, TaskStatus


class QualityStop(Exception):
    """Queued tasks look too large or have no acceptance criteria; the user may confirm once."""

    def __init__(self, message: str, tasks: list[dict[str, Any]]) -> None:
        super().__init__(message)
        self.tasks = tasks


class RunStartError(Exception):
    """A run cannot be started; the message is safe to show to the user."""


class RunStartChecks:
    """Start checks of a run (mixin of ``Orchestrator``)."""

    def quality_report(self, project_id: str) -> list[dict[str, Any]]:
        """Quality hints for the tasks a run would work on (queued), without a model call."""
        queued = [t for t in self.store.list_tasks(project_id) if t.status is TaskStatus.QUEUED]
        similar = near_duplicates(
            [(t.key, t.title) for t in queued],
            [
                (t.key, t.title)
                for t in self.store.list_tasks(project_id)
                if t.status not in (TaskStatus.QUEUED, TaskStatus.CANCELLED)
            ],
            include_identical=True,
        )
        report = []
        for task in queued:
            _, marker, listed = task.description.partition("Relevante Dateien:")
            first = listed.splitlines()[0] if marker and listed.strip() else ""
            files = len([f for f in first.split(",") if f.strip()])
            size = re.search(r"Geschätzte Größe: ([SML])\b", task.description)
            found = check_task(
                task.title,
                task.description,
                task.acceptance,
                size=size.group(1) if size else None,
                relevant_files=files,
            )
            if task.key in similar:
                found.append(duplicate_issue(similar[task.key]))
            if found:
                report.append(
                    {
                        "key": task.key,
                        "title": task.title,
                        "issues": [
                            {"code": q.code, "level": q.level, "message": q.message} for q in found
                        ],
                    }
                )
        return report

    def _preflight(self, settings: ProjectSettings, project_path: Path) -> None:
        if not settings.test_command_id or settings.test_command_id not in self.test_commands:
            raise RunStartError(
                "Bitte zuerst in den Projekteinstellungen einen freigegebenen Testbefehl "
                "wählen (Tests sind für jede Freigabe Pflicht)."
            )
        unknown = [
            c
            for c in (*settings.extra_check_ids, *settings.review_check_ids)
            if c not in self.test_commands
        ]
        if unknown:
            raise RunStartError(
                "Diese Prüfbefehle sind nicht (mehr) freigegeben: " + ", ".join(unknown) + ". "
                "Bitte in den Projekteinstellungen entfernen oder in config.yaml eintragen."
            )
        if settings.isolation == "none" and not settings.trusted_local_code:
            raise RunStartError(
                "Ohne Isolation muss das Projekt ausdrücklich als vertrauenswürdig markiert "
                "werden: Tests würden agentengeschriebenen Code ungeschützt auf diesem Rechner "
                "ausführen. Empfohlen: Sicherheitsstufe 'Sandbox'."
            )
        if settings.agent_mode == "real" and (
            refusal := worker_isolation_problem(settings.worker_harness, settings.isolation)
        ):
            raise RunStartError(refusal)
        if settings.isolation == "sandbox":
            problem = self._sandbox_problem()
            if problem:
                raise RunStartError(
                    "Die Sandbox ist auf diesem Rechner nicht nachweisbar sicher: "
                    f"{problem}. Unter 'Sicherheit' die Prüfung ansehen oder für ein "
                    "vertrauenswürdiges Projekt bewusst 'Ohne Isolation' wählen."
                )
        if settings.agent_mode == "real":
            if not self._allow_real:
                raise RunStartError(
                    "Echte Agentenaufrufe sind ausgeschaltet. Zum Einschalten in config.yaml "
                    "'allow_real_agent_calls: true' setzen und AIDO neu starten."
                )
            if names := api_key_violations():
                raise RunStartError(
                    "Echte Runs sind gesperrt, solange " + ", ".join(names) + " gesetzt ist "
                    "(nur Abonnement-Anmeldungen, keine kostenpflichtige API-Nutzung)."
                )
            if self.catalog is not None:
                problems = []
                for role in ("worker", "reviewer"):
                    try:
                        # Fixed values are checked as they are; "auto" needs a usable model of
                        # the role's provider (the provider itself is never changed).
                        self.routing.preview(settings, role)
                    except RoutingError as exc:
                        role_label = "Worker" if role == "worker" else "Reviewer"
                        problems.append(f"{role_label}: {exc}")
                if problems:
                    raise RunStartError(" ".join(problems))
            if self._login_check is not None:
                try:
                    self._login_check(self._agents(settings), project_path)
                except AgentError as exc:
                    raise RunStartError(f"Anmeldeprüfung fehlgeschlagen: {exc}") from exc

    def _continuation_base(self, project_id: str, repo: GitRepo, base_sha: str) -> tuple[str, bool]:
        """Start from the previous run's integration head if it is not merged yet."""
        previous = self.store.last_finished_run(project_id)
        if previous is None or previous.integration_sha == previous.base_sha:
            return base_sha, False
        head = repo.try_rev_parse(f"refs/heads/{previous.integration_branch}")
        if head is None or repo.is_ancestor(head, base_sha):
            return base_sha, False
        if head != previous.integration_sha:
            # Something else was committed onto AIDO's branch: building on it would carry
            # unreviewed code into the next run (and its completion).
            raise RunStartError(
                f"{previous.integration_branch} steht nicht mehr auf dem geprüften Stand "
                f"{previous.integration_sha[:12]} (gefunden {head[:12]}). AIDO setzt darauf nicht "
                "auf. Bitte die fremden Commits entfernen oder als eigene Aufgabe prüfen lassen."
            )
        if not repo.is_ancestor(base_sha, head):
            # The base branch moved independently; continuing would hide its new commits.
            raise RunStartError(
                f"{previous.integration_branch} enthält integrierte Arbeit, die nicht im "
                "Basis-Branch ist, und der Basis-Branch hat neue Commits. Bitte zuerst einen "
                "Stand in den anderen übernehmen."
            )
        return head, True

    def _sandbox_problem(self) -> str | None:
        if self.sandbox is None and self._sandbox_runner is None:
            return "keine Sandbox verfügbar"
        if self.sandbox is None:
            return None  # an injected (test) runner counts as verified
        status = self.sandbox.ensure_verified()
        return None if status["ok"] else status["summary"]
