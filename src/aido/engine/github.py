"""Optional GitHub connection: push, pull request per run, controlled merge.

Everything here is plain Git/``gh`` work done by AIDO itself - no model call,
no agent involvement. Agents never see a GitHub token: the user's own login
(``gh`` keyring, Git Credential Manager) is used only by these processes, and
agent processes get an environment without any ``*TOKEN*`` variables.

Strategy (evaluated against a PR per task and no PR at all): **one pull request
per run**, from ``aido/integration/<run>`` into the base branch. Each task on
that branch was already tested and reviewed for its exact commit; a PR per
task would multiply remote actions and notifications without adding a check.
Without GitHub nothing changes: the local integration flow works as before.

Merging is the only action that changes the base branch and is guarded
strictly. AIDO merges only if

* the run is finished and every integrated task has passed tests and an
  approval for exactly its commit (same evidence as the local completion),
* the integration branch tip is the last approved commit (no unreviewed
  commit on top), the remote branch and the PR head are exactly that commit,
  and the remote base branch is an ancestor of it,
* GitHub reports the PR as open, mergeable and clean, no check failed or is
  pending and no reviewer requested changes,
* the user confirmed it in the GUI, or the project explicitly opted in to
  automatic merges (``github_auto_merge``) *and* to updating the base branch
  (``allow_base_branch_update``).

The merge is a plain fast-forward push of the verified commit to the base
branch - atomic on the server: if the base moved after the checks, GitHub
rejects it, so the result is byte for byte the tested tree. GitHub marks the
PR as merged. A protected base branch that forbids direct pushes is reported;
the user then merges on GitHub.

Pushes go only to the repository that is displayed: a separate push URL or
``pushInsteadOf`` rewriting is refused.

Never used: force push, ``gh pr merge --admin``/``--auto``, branch deletion.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any

from aido.engine.finalize import FinalizeError, _verify_evidence
from aido.engine.handoff import Scrubber
from aido.git.repo import GitError, GitRepo
from aido.models import Run, Task, TaskStatus
from aido.storage.engine import EventIn

if TYPE_CHECKING:
    from aido.engine.scheduler import Orchestrator

_GITHUB_URL = re.compile(
    r"^(?:https://(?:[^@/]+@)?github\.com/|git@github\.com:|ssh://git@github\.com/)"
    r"([A-Za-z0-9_.\-]+)/([A-Za-z0-9_.\-]+?)(?:\.git)?/?$"
)
_GOOD_CHECKS = {"SUCCESS", "NEUTRAL", "SKIPPED"}
_PR_FIELDS = (
    "number,url,state,isDraft,headRefName,headRefOid,baseRefName,mergeable,"
    "mergeStateStatus,reviewDecision,statusCheckRollup,title"
)
MAX_BODY = 60_000
# Inline Markdown, link, HTML and table characters, escaped in cells built from task titles and
# tool output (a cell is one line inside a table row, so no block markup can start there).
_MD_SPECIAL = re.compile(r"([\\`*_\[\]<>|~])")


class RemoteError(Exception):
    """A GitHub/remote action was refused or failed; the message is safe to show (German)."""


@dataclass(frozen=True)
class CommandResult:
    exit_code: int
    stdout: str
    stderr: str


Runner = Callable[..., subprocess.CompletedProcess[str]]


class GhCli:
    """The GitHub CLI, started without a shell and without interactive prompts."""

    def __init__(self, exe: str | None = None, runner: Runner = subprocess.run) -> None:
        self._exe = exe or shutil.which("gh")
        self._runner = runner

    @property
    def available(self) -> bool:
        return self._exe is not None

    def run(
        self, args: Sequence[str], *, cwd: Path, stdin: str | None = None, timeout: float = 60
    ) -> CommandResult:
        if self._exe is None:
            raise RemoteError("Die GitHub-CLI (gh) ist nicht installiert.")
        env = dict(os.environ)
        env.update({"GH_PROMPT_DISABLED": "1", "GH_NO_UPDATE_NOTIFIER": "1", "NO_COLOR": "1"})
        try:
            done = self._runner(
                [self._exe, *args],
                cwd=cwd,
                input=stdin,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=timeout,
                check=False,
                env=env,
            )
        except subprocess.TimeoutExpired as exc:
            raise RemoteError("GitHub antwortet nicht (Zeitüberschreitung).") from exc
        except OSError as exc:
            raise RemoteError(f"gh konnte nicht gestartet werden: {exc}") from exc
        return CommandResult(done.returncode, done.stdout or "", done.stderr or "")

    def json(self, args: Sequence[str], *, cwd: Path) -> Any:
        result = self.run(args, cwd=cwd)
        if result.exit_code != 0:
            raise RemoteError(_gh_error(result))
        try:
            return json.loads(result.stdout or "null")
        except json.JSONDecodeError as exc:
            raise RemoteError("Unerwartete Antwort von gh.") from exc


def _gh_error(result: CommandResult) -> str:
    text = (result.stderr or result.stdout).strip()
    lowered = text.lower()
    if "auth login" in lowered or "not logged" in lowered or "authentication" in lowered:
        return "Nicht bei GitHub angemeldet – im Terminal einmal `gh auth login` ausführen."
    if "could not resolve" in lowered or "connect" in lowered or "network" in lowered:
        return "GitHub ist nicht erreichbar (Netzwerk). Später erneut versuchen."
    if "403" in lowered or "permission" in lowered or "not authorized" in lowered:
        return "Keine Berechtigung für dieses Repository auf GitHub."
    return f"GitHub meldet: {text[-400:] or 'unbekannter Fehler'}"


def _git_remote_error(text: str) -> str:
    lowered = text.lower()
    if "non-fast-forward" in lowered or "fetch first" in lowered or "rejected" in lowered:
        return (
            "Push abgelehnt: der Branch auf GitHub hat Commits, die lokal fehlen. AIDO "
            "überschreibt nichts (kein Force-Push)."
        )
    if "authentication" in lowered or "could not read username" in lowered or "403" in lowered:
        return (
            "Git hat keine GitHub-Anmeldung – im Terminal einmal `gh auth login` und danach "
            "`gh auth setup-git` ausführen (oder einmal selbst `git push`). AIDO fragt nie "
            "selbst nach Zugangsdaten."
        )
    if "could not resolve host" in lowered or "unable to access" in lowered:
        return "GitHub ist nicht erreichbar (Netzwerk). Später erneut versuchen."
    return f"Git meldet: {text.strip()[-400:]}"


def _cell(text: str, scrub: Scrubber) -> str:
    """One literal Markdown table cell: scrubbed, on one line, no markup or HTML."""
    flat = " ".join(scrub(text).split())
    return _MD_SPECIAL.sub(r"\\\1", flat)


def repo_slug(url: str) -> str | None:
    match = _GITHUB_URL.match(url.strip())
    return f"{match.group(1)}/{match.group(2)}" if match else None


def checks_state(rollup: Any) -> tuple[str, list[str]]:
    """("ok" | "pending" | "failed" | "none", names of problems) of a PR's status checks."""
    if not rollup:
        return "none", []
    pending, failed = [], []
    for item in rollup:
        name = item.get("name") or item.get("context") or "Check"
        status = (item.get("status") or "").upper()
        conclusion = (item.get("conclusion") or item.get("state") or "").upper()
        if status and status != "COMPLETED" or conclusion in ("PENDING", "EXPECTED", ""):
            pending.append(name)
        elif conclusion not in _GOOD_CHECKS:
            failed.append(name)
    if failed:
        return "failed", failed
    if pending:
        return "pending", pending
    return "ok", []


class GitHubService:
    # Test seam only: lets the test suite redirect a github.com URL to a local bare repository.
    allow_local_targets = False

    def __init__(self, orch: Orchestrator, gh: GhCli | None = None) -> None:
        self.orch = orch
        self.store = orch.store
        self.gh = gh or GhCli()

    # --- helpers ---------------------------------------------------------------------

    def _repo(self, project_id: str) -> GitRepo:
        return self.orch._git(Path(self.store.project_path(project_id)))  # noqa: SLF001

    def _remote(self, project_id: str) -> tuple[GitRepo, str, str, str]:
        settings, _ = self.store.get_settings(project_id)
        repo = self._repo(project_id)
        name = settings.github_remote
        # The configured URL as written (``url.*.insteadOf`` rewriting applies when used).
        url = repo.run("config", "--get", f"remote.{name}.url", check=False).stdout.strip()
        if not url:
            raise RemoteError(f"Das Projekt hat keinen Git-Remote „{name}“.")
        slug = repo_slug(url)
        if slug is None:
            raise RemoteError(f"Remote „{name}“ ({url}) ist kein github.com-Repository.")
        self._check_push_target(repo, name, slug)
        return repo, name, url, slug

    def _check_push_target(self, repo: GitRepo, name: str, slug: str) -> None:
        """Pushes must go exactly where the user is shown: no separate push URL."""
        pushurls = repo.run(
            "config", "--get-all", f"remote.{name}.pushurl", check=False
        ).stdout.split()
        if any(repo_slug(u) != slug for u in pushurls):
            raise RemoteError(
                f"Remote „{name}“ hat eine abweichende Push-Adresse ({', '.join(pushurls)}). "
                "AIDO pusht nur dorthin, wo es auch liest – bitte remote.<name>.pushurl prüfen."
            )
        # Effective URLs after insteadOf/pushInsteadOf rewriting; Git pushes to *all* of them.
        fetch = repo.run("remote", "get-url", name, check=False).stdout.split()
        push = repo.run("remote", "get-url", "--push", "--all", name, check=False).stdout.split()
        if not fetch or not push or any(url != fetch[0] for url in push):
            raise RemoteError(
                f"Remote „{name}“ liest von {fetch[0] if fetch else '?'}, pusht aber nach "
                f"{', '.join(push) or '?'} (pushInsteadOf oder mehrere Push-Adressen?). AIDO "
                "pusht nur dorthin, wo es auch liest."
            )
        # After insteadOf rewriting it must still be exactly the displayed GitHub repository.
        effective = repo_slug(fetch[0])
        if effective != slug and not (
            self.allow_local_targets and effective is None and "://" not in fetch[0]
        ):
            raise RemoteError(
                f"Remote „{name}“ zeigt {slug} an, Git verwendet aber {fetch[0]} "
                "(url.*.insteadOf?). AIDO arbeitet nur mit dem angezeigten Repository."
            )

    def _remote_heads(self, repo: GitRepo, remote: str) -> dict[str, str]:
        done = repo.remote_run("ls-remote", "--heads", remote)
        if done.returncode != 0:
            raise RemoteError(_git_remote_error(done.stderr or done.stdout))
        heads = {}
        for line in done.stdout.splitlines():
            sha, _, ref = line.partition("\t")
            if ref.startswith("refs/heads/"):
                heads[ref.removeprefix("refs/heads/")] = sha
        return heads

    def _event(self, run: Run, kind: str, message: str, payload: dict[str, Any]) -> None:
        self.store.add_event(run.project_id, EventIn(kind, message, payload=payload), run_id=run.id)

    def _find_pr(self, repo: GitRepo, slug: str, run: Run) -> dict[str, Any] | None:
        prs = self.gh.json(
            [
                "pr",
                "list",
                "--repo",
                slug,
                "--head",
                run.integration_branch,
                "--base",
                run.base_branch,
                "--state",
                "all",
                "--json",
                _PR_FIELDS,
            ],
            cwd=repo.path,
        )
        if not prs:
            return None
        open_prs = [p for p in prs if p.get("state") == "OPEN"]
        return (open_prs or prs)[0]

    @staticmethod
    def _relation(repo: GitRepo, local: str | None, remote: str | None) -> str:
        if local is None:
            return "nur auf GitHub" if remote else "fehlt"
        if remote is None:
            return "nicht auf GitHub"
        if local == remote:
            return "aktuell"
        if repo.try_rev_parse(f"{remote}^{{commit}}") is None:
            return "GitHub hat Commits, die lokal fehlen"
        if repo.is_ancestor(remote, local):
            return "lokal neuer – Push möglich"
        if repo.is_ancestor(local, remote):
            # e.g. after a merge on GitHub: the local branch is only behind, nothing is lost.
            return "GitHub neuer – lokal mit git pull aktualisieren"
        return "abweichend – GitHub hat andere Commits"

    # --- status ----------------------------------------------------------------------

    def status(self, project_id: str, run_id: str | None = None) -> dict[str, Any]:
        settings, _ = self.store.get_settings(project_id)
        result: dict[str, Any] = {
            "gh_available": self.gh.available,
            "remote": settings.github_remote,
            "automation": {
                "push": settings.github_auto_push,
                "pr": settings.github_auto_pr,
                "merge": settings.github_auto_merge,
            },
        }
        try:
            repo, name, url, slug = self._remote(project_id)
        except RemoteError as exc:
            result.update(configured=False, problem=str(exc))
            return result
        result.update(configured=True, url=url, repository=slug)
        try:
            heads = self._remote_heads(repo, name)
        except (RemoteError, GitError) as exc:
            result.update(reachable=False, problem=str(exc))
            return result
        result["reachable"] = True
        runs = self.store.list_runs(project_id, limit=10)
        branches = []
        base = settings.base_branch or repo.current_branch()
        names = [base] if base else []
        names += [r.integration_branch for r in runs]
        for branch in dict.fromkeys(names):
            local = repo.try_rev_parse(f"refs/heads/{branch}")
            remote = heads.get(branch)
            if local is None and remote is None:
                continue
            branches.append(
                {
                    "branch": branch,
                    "local": local,
                    "remote": remote,
                    "relation": self._relation(repo, local, remote),
                    "is_base": branch == base,
                }
            )
        result["branches"] = branches
        if run_id is not None:
            run = self.store.get_run(run_id)
            result["pull_request"] = (
                self._pr_summary(repo, slug, run) if self.gh.available else None
            )
        return result

    def _pr_summary(self, repo: GitRepo, slug: str, run: Run) -> dict[str, Any] | None:
        try:
            pr = self._find_pr(repo, slug, run)
        except RemoteError as exc:
            return {"error": str(exc)}
        if pr is None:
            return None
        state, names = checks_state(pr.get("statusCheckRollup"))
        return {
            "number": pr.get("number"),
            "url": pr.get("url"),
            "state": pr.get("state"),
            "draft": pr.get("isDraft"),
            "head": pr.get("headRefOid"),
            "base": pr.get("baseRefName"),
            "mergeable": pr.get("mergeable"),
            "merge_state": pr.get("mergeStateStatus"),
            "review_decision": pr.get("reviewDecision"),
            "checks": state,
            "check_problems": names,
        }

    # --- push --------------------------------------------------------------------------

    def push(self, project_id: str, branch: str, *, confirm: bool, automatic: bool = False) -> dict:
        settings, _ = self.store.get_settings(project_id)
        repo, name, _, slug = self._remote(project_id)
        base = settings.base_branch or repo.current_branch()
        if not branch.startswith("aido/"):
            if branch != base:
                raise RemoteError("AIDO pusht nur eigene Branches (aido/…) und den Basisbranch.")
            if not confirm or automatic:
                raise RemoteError(f"Push von {branch} nur nach ausdrücklicher Bestätigung.")
        elif not confirm and not automatic:
            raise RemoteError("Bitte den Push bestätigen.")
        sha = repo.try_rev_parse(f"refs/heads/{branch}")
        if sha is None:
            raise RemoteError(f"Branch {branch} gibt es lokal nicht.")
        # Plain push of a commit to the branch: Git itself refuses anything but a fast-forward.
        done = repo.remote_run("push", "--porcelain", name, f"{sha}:refs/heads/{branch}")
        if done.returncode != 0:
            raise RemoteError(_git_remote_error(done.stderr or done.stdout))
        return {"branch": branch, "sha": sha, "repository": slug, "remote": name}

    # --- pull request ------------------------------------------------------------------

    def covered_tasks(
        self, repo: GitRepo, run: Run, remote_base: str | None
    ) -> list[tuple[Task, Run]]:
        """AIDO tasks whose verified commits the PR brings into the base, oldest first.

        A run builds on the unmerged result of the previous run, so its pull request also
        contains that run's commits - they are listed (and checked) like the run's own.
        If GitHub's base commit is not known locally, the local base branch is used, and
        failing that the run's own base.
        """
        head = run.integration_sha
        if not head:
            return []
        start = run.base_sha
        for candidate in (remote_base, repo.try_rev_parse(f"refs/heads/{run.base_branch}")):
            if (
                candidate
                and repo.try_rev_parse(f"{candidate}^{{commit}}")
                and repo.is_ancestor(candidate, head)
            ):
                start = candidate
                break
        listed = repo.run("rev-list", "--reverse", f"{start}..{head}").stdout.split()
        order = {sha: index for index, sha in enumerate(listed)}
        tasks = [t for t in self.store.list_tasks(run.project_id) if t.integrated_sha in order]
        tasks.sort(key=lambda t: order[t.integrated_sha or ""])
        runs: dict[str, Run] = {run.id: run}
        result = []
        for task in tasks:
            if task.run_id not in runs:
                runs[task.run_id] = self.store.get_run(task.run_id)
            result.append((task, runs[task.run_id]))
        return result

    def pr_body(self, run: Run, remote_base: str | None = None) -> str:
        scrub = Scrubber(self.store.project_path(run.project_id))
        lines = [
            f"Automatisch von AIDO erstellt (Run `{run.id}`, ohne KI-Aufruf).",
            "",
            f"Branch `{run.integration_branch}` → `{run.base_branch}`. Jede Aufgabe wurde für "
            "genau ihren Commit von AIDO getestet und unabhängig geprüft.",
            "",
            f"Basis `{run.base_sha[:10]}` · geprüfter Endstand "
            f"`{(run.integration_sha or '')[:10]}`",
            "",
            "| Aufgabe | Commit | Tests | Isolation | Review |",
            "|---|---|---|---|---|",
        ]
        for task, origin in self.covered_tasks(self._repo(run.project_id), run, remote_base):
            sha = task.integrated_sha or ""
            latest: dict[str, Any] = {}
            for test in self.store.test_executions(task_id=task.id, sha=sha):
                latest[test.command_id] = test
            tests = (
                ", ".join(
                    f"{t.command_id}: {t.status}{f' ({t.summary})' if t.summary else ''}"
                    for t in latest.values()
                )
                or "–"
            )
            reviews = [r for r in self.store.reviews(task_id=task.id, sha=sha)]
            review = reviews[-1] if reviews else None
            review_text = "–"
            if review:
                # Codex does not report the model it used; then the requested one is shown.
                model = review.observed_model or review.requested_model
                details = [review.harness]
                if model:
                    details.append(f"{model}/{review.effort}" if review.effort else model)
                details.append(
                    "gleicher Anbieter"
                    if review.independence == "same-provider"
                    else "anderer Anbieter"
                )
                review_text = f"{review.verdict.value} ({', '.join(details)})"
            title = task.title[:80]
            if origin.id != run.id:
                title += f" (aus Run {origin.id}, noch nicht in {run.base_branch})"
            # The isolation of the run that tested this task (an inherited task may differ).
            isolation = "Sandbox" if origin.settings.isolation == "sandbox" else "ohne Isolation"
            cells = [
                _cell(f"{task.key} {title}", scrub),
                f"`{sha[:10]}`",
                _cell(tests, scrub),
                isolation,
                _cell(review_text, scrub),
            ]
            lines.append(f"| {' | '.join(cells)} |")
        blocked = [
            t.key
            for t in self.store.list_tasks(run.project_id)
            if t.run_id == run.id and t.status is TaskStatus.BLOCKED
        ]
        if blocked:
            lines += ["", f"Nicht enthalten (blockiert): {', '.join(blocked)}"]
        return scrub("\n".join(lines))[:MAX_BODY]

    def create_or_update_pr(
        self, run_id: str, *, confirm: bool, automatic: bool = False
    ) -> dict[str, Any]:
        run = self.store.get_run(run_id)
        if not confirm and not automatic:
            raise RemoteError("Bitte das Anlegen/Aktualisieren des Pull Requests bestätigen.")
        if run.integration_sha in (None, run.base_sha):
            raise RemoteError(
                "In diesem Run wurde noch nichts integriert – kein Pull Request nötig."
            )
        repo, name, _, slug = self._remote(run.project_id)
        pushed = self.push(run.project_id, run.integration_branch, confirm=True, automatic=True)
        body = self.pr_body(run, self._remote_heads(repo, name).get(run.base_branch))
        existing = self._find_pr(repo, slug, run)
        if existing and existing.get("state") == "OPEN":
            done = self.gh.run(
                ["pr", "edit", str(existing["number"]), "--repo", slug, "--body-file", "-"],
                cwd=repo.path,
                stdin=body,
            )
            if done.exit_code != 0:
                raise RemoteError(_gh_error(done))
            action = "updated"
            number, url = existing["number"], existing.get("url")
        else:
            count = sum(
                1
                for t in self.store.list_tasks(run.project_id)
                if t.run_id == run.id and t.integrated_sha
            )
            title = f"AIDO: {count} geprüfte Aufgabe(n) aus Run {run.id}"
            done = self.gh.run(
                [
                    "pr",
                    "create",
                    "--repo",
                    slug,
                    "--base",
                    run.base_branch,
                    "--head",
                    run.integration_branch,
                    "--title",
                    title,
                    "--body-file",
                    "-",
                ],
                cwd=repo.path,
                stdin=body,
            )
            if done.exit_code != 0:
                raise RemoteError(_gh_error(done))
            url = done.stdout.strip().splitlines()[-1] if done.stdout.strip() else None
            number = (
                int(url.rsplit("/", 1)[-1]) if url and url.rsplit("/", 1)[-1].isdigit() else None
            )
            action = "created"
        self._event(
            run,
            "github_pr",
            f"pull request {action}: {url or number} for {run.integration_branch} at "
            f"{pushed['sha']} ({'automatic' if automatic else 'confirmed by user'})",
            {
                "action": action,
                "number": number,
                "url": url,
                "sha": pushed["sha"],
                "automatic": automatic,
            },
        )
        return {"action": action, "number": number, "url": url, "sha": pushed["sha"]}

    # --- merge -------------------------------------------------------------------------

    def merge_preconditions(self, run: Run, expected_sha: str | None) -> tuple[GitRepo, str, dict]:
        """Everything that must hold before AIDO asks GitHub to merge; raises RemoteError."""
        if run.is_open:
            raise RemoteError("Der Run läuft noch.")
        try:
            _verify_evidence(self.orch, run)
        except FinalizeError as exc:
            raise RemoteError(f"Nachweise fehlen: {exc}") from exc
        repo, name, _, slug = self._remote(run.project_id)
        head = repo.try_rev_parse(f"refs/heads/{run.integration_branch}")
        integrated = {
            t.integrated_sha
            for t in self.store.list_tasks(run.project_id)
            if t.run_id == run.id and t.integrated_sha
        }
        if head is None or head not in integrated or head != run.integration_sha:
            raise RemoteError(
                "Der Integrationsbranch steht nicht auf dem letzten geprüften Commit – kein Merge."
            )
        if expected_sha is not None and expected_sha != head:
            raise RemoteError(
                f"Bestätigt wurde {expected_sha[:10]}, geprüft ist aber {head[:10]} – AIDO mergt "
                "nur den geprüften Commit (fremde Commits auf GitHub nie). Bitte neu laden."
            )
        heads = self._remote_heads(repo, name)
        remote_head = heads.get(run.integration_branch)
        if remote_head != head:
            if remote_head is None or (
                repo.try_rev_parse(f"{remote_head}^{{commit}}")
                and repo.is_ancestor(remote_head, head)
            ):
                raise RemoteError(
                    "Der geprüfte Stand ist noch nicht auf GitHub – bitte zuerst pushen."
                )
            raise RemoteError(
                f"{run.integration_branch} steht auf GitHub auf {remote_head[:10]}, nicht auf dem "
                f"geprüften Commit {head[:10]} (fremde Commits?). AIDO überschreibt und mergt das "
                "nicht – bitte auf GitHub klären."
            )
        remote_base = heads.get(run.base_branch)
        if remote_base is None:
            raise RemoteError(f"{run.base_branch} existiert auf GitHub nicht.")
        if repo.try_rev_parse(f"{remote_base}^{{commit}}") is None or not repo.is_ancestor(
            remote_base, head
        ):
            raise RemoteError(
                f"{run.base_branch} auf GitHub hat neue Commits – der geprüfte Stand passt nicht "
                "mehr linear darauf. Kein automatischer Merge; bitte neu planen oder manuell lösen."
            )
        self._verify_inherited(repo, run, remote_base)
        pr = self._find_pr(repo, slug, run)
        if pr is None or pr.get("state") != "OPEN":
            raise RemoteError("Es gibt keinen offenen Pull Request für diesen Run.")
        if pr.get("isDraft"):
            raise RemoteError("Der Pull Request ist ein Entwurf.")
        if pr.get("headRefOid") != head:
            raise RemoteError("Der Pull Request zeigt nicht auf den geprüften Commit.")
        if pr.get("baseRefName") != run.base_branch:
            raise RemoteError("Der Pull Request hat einen anderen Zielbranch.")
        if pr.get("reviewDecision") == "CHANGES_REQUESTED":
            raise RemoteError("Auf GitHub wurden Änderungen angefordert.")
        # Checks first: GitHub reports failing or pending checks only as "UNSTABLE".
        state, names = checks_state(pr.get("statusCheckRollup"))
        if state == "failed":
            raise RemoteError("Fehlgeschlagene GitHub-Checks: " + ", ".join(names))
        if state == "pending":
            raise RemoteError("GitHub-Checks laufen noch: " + ", ".join(names))
        if pr.get("mergeable") != "MERGEABLE" or pr.get("mergeStateStatus") not in (
            "CLEAN",
            "HAS_HOOKS",
        ):
            raise RemoteError(
                "GitHub meldet den Pull Request nicht als sauber mergebar "
                f"({pr.get('mergeable')}, {pr.get('mergeStateStatus')})."
            )
        return repo, slug, pr

    def _verify_inherited(self, repo: GitRepo, run: Run, remote_base: str) -> None:
        """Commits of earlier, unmerged runs in the PR: evidence and an unbroken chain.

        Every run whose tasks the PR brings in must have full evidence, and each such run
        must start either from what GitHub's base already contains or from a verified task
        commit inside the PR - otherwise unchecked commits could ride along.
        """
        covered = self.covered_tasks(repo, run, remote_base)
        points = {task.integrated_sha for task, _ in covered}
        runs = {run.id: run, **{origin.id: origin for _, origin in covered}}
        for other in runs.values():
            if other.id != run.id:
                try:
                    _verify_evidence(self.orch, other)
                except FinalizeError as exc:
                    raise RemoteError(
                        f"Nachweise des früheren Runs {other.id} fehlen: {exc}"
                    ) from exc
            if other.base_sha not in points and not repo.is_ancestor(other.base_sha, remote_base):
                raise RemoteError(
                    f"Run {other.id} baut auf {other.base_sha[:10]} auf, das weder in "
                    f"{run.base_branch} auf GitHub enthalten noch von AIDO geprüft ist – "
                    "kein Merge."
                )

    def merge(
        self,
        run_id: str,
        *,
        confirm: bool,
        expected_sha: str | None,
        automatic: bool = False,
    ) -> dict[str, Any]:
        run = self.store.get_run(run_id)
        settings = run.settings
        if automatic:
            if not (settings.github_auto_merge and settings.allow_base_branch_update):
                raise RemoteError("Automatisches Mergen ist für dieses Projekt nicht freigegeben.")
        elif not confirm:
            raise RemoteError("Bitte den Merge ausdrücklich bestätigen.")
        repo, slug, pr = self.merge_preconditions(run, expected_sha)
        head = pr["headRefOid"]
        # The merge itself is an atomic fast-forward push of exactly the verified commit:
        # GitHub rejects it if the base branch moved since the checks above, so nothing
        # untested can enter the result; GitHub then marks the pull request as merged.
        name = run.settings.github_remote
        done = repo.remote_run("push", "--porcelain", name, f"{head}:refs/heads/{run.base_branch}")
        if done.returncode != 0:
            text = done.stderr or done.stdout
            if "protected branch" in text.lower() or "gh006" in text.lower():
                message = (
                    f"{run.base_branch} ist auf GitHub geschützt und erlaubt keinen direkten "
                    "Fast-Forward. Bitte den Pull Request auf GitHub selbst mergen (Methode "
                    "„Merge commit“ hält den geprüften Stand unverändert)."
                )
            else:
                message = _git_remote_error(text)
            self._event(
                run,
                "github_merge_failed",
                f"merge refused: {message}",
                {"number": pr["number"], "sha": head},
            )
            raise RemoteError(message)
        self._event(
            run,
            "github_merged",
            f"pull request #{pr['number']} merged into {run.base_branch} at the verified commit "
            f"{head} ({'automatic' if automatic else 'confirmed by user'})",
            {"number": pr["number"], "url": pr.get("url"), "sha": head, "automatic": automatic},
        )
        return {
            "merged": True,
            "number": pr["number"],
            "url": pr.get("url"),
            "sha": head,
            "method": "fast-forward",
        }

    # --- automation (opt-in per project) ---------------------------------------------

    def after_integration(self, run: Run) -> None:
        """Remote backup after each integrated task, if the project opted in."""
        if not run.settings.github_auto_push:
            return
        try:
            result = self.push(
                run.project_id, run.integration_branch, confirm=False, automatic=True
            )
            self._event(
                run,
                "github_pushed",
                f"backup push of {result['branch']} at {result['sha']}",
                {**result, "automatic": True},
            )
        except (RemoteError, GitError) as exc:
            self._event(run, "github_failed", f"automatic push failed: {exc}", {"step": "push"})

    def after_run(self, run: Run) -> None:
        """At the end of a run: push, PR and merge as far as the project opted in."""
        settings = run.settings
        if settings.merge_mode != "integration" or run.integration_sha in (None, run.base_sha):
            return
        if not (settings.github_auto_push or settings.github_auto_pr or settings.github_auto_merge):
            return
        try:
            if settings.github_auto_pr:
                self.create_or_update_pr(run.id, confirm=False, automatic=True)
            elif settings.github_auto_push:
                self.push(run.project_id, run.integration_branch, confirm=False, automatic=True)
            # Merge-only automation works with a PR the user created; the preconditions
            # explain in the event what is missing.
            if settings.github_auto_merge:
                self.merge(run.id, confirm=False, expected_sha=None, automatic=True)
        except (RemoteError, GitError) as exc:
            self._event(
                run, "github_failed", f"automatic GitHub step stopped: {exc}", {"step": "after_run"}
            )
