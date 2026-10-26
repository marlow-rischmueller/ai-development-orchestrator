"""Wiring of the orchestrator with real dependencies."""

from __future__ import annotations

import shutil
import sys
from pathlib import Path

from aido.agents.base import AgentError
from aido.agents.catalog import ModelCatalog
from aido.agents.claude import ClaudeCodePlanner, ClaudeCodeReviewer, ClaudeCodeWorker
from aido.agents.codex import CodexPlanner, CodexReviewer, CodexWorker
from aido.agents.codex_quota import CodexQuotaReader
from aido.agents.mock import MockPlanner, MockReviewer, MockWorker
from aido.config import AidoConfig, AidoPaths
from aido.engine.scheduler import AgentSet, Orchestrator
from aido.engine.testrun import SubprocessTestRunner
from aido.git.repo import GitRepo
from aido.models import ErrorCategory, ProjectSettings, Run
from aido.sandbox.backend import CodexSandbox
from aido.sandbox.provider import SandboxProvider
from aido.storage.database import Database
from aido.storage.engine import EngineStore

WORKERS = {"claude-code": ClaudeCodeWorker, "codex-cli": CodexWorker}
REVIEWERS = {"claude-code": ClaudeCodeReviewer, "codex-cli": CodexReviewer}
PLANNERS = {"claude-code": ClaudeCodePlanner, "codex-cli": CodexPlanner}


def build_agents(settings: ProjectSettings, allow_real: bool) -> AgentSet:
    if settings.agent_mode == "real":
        if not allow_real:
            raise AgentError(ErrorCategory.POLICY_BLOCK, "real agent calls are disabled")
        return AgentSet(
            worker=WORKERS[settings.worker_harness](),
            reviewer=REVIEWERS[settings.reviewer_harness](),
            planner=PLANNERS[settings.planner_harness](),
        )
    return AgentSet(worker=MockWorker(), reviewer=MockReviewer(), planner=MockPlanner())


def self_test_bin() -> Path | None:
    """The folder of the ``aido`` launcher the worker may call for sandboxed self-tests."""
    folder = Path(sys.executable).parent
    for name in ("aido.exe", "aido"):
        if (folder / name).is_file():
            return folder
    found = shutil.which("aido")
    return Path(found).parent if found else None


def build_orchestrator(config: AidoConfig, paths: AidoPaths, database: Database) -> Orchestrator:
    hooks_dir = paths.data_dir / "git-hooks-disabled"
    store = EngineStore(database)

    def git(path: Path) -> GitRepo:
        return GitRepo(path, hooks_dir=hooks_dir)

    def agents(settings: ProjectSettings) -> AgentSet:
        return build_agents(settings, config.allow_real_agent_calls)

    def login_check(agent_set: AgentSet, cwd: Path) -> None:
        checked: set[str] = set()
        for agent in (agent_set.worker, agent_set.reviewer):
            check = getattr(agent, "check_login", None)
            if check is not None and agent.harness not in checked:
                check(cwd)
                checked.add(agent.harness)

    sandbox = SandboxProvider(
        store,
        paths.data_dir / "sandbox-probe",
        CodexSandbox(extra_read_roots=[Path(r) for r in config.sandbox_read_roots]),
    )
    catalog = ModelCatalog(evidence=store.model_evidence, extra_models=config.extra_models)
    from aido.engine.finalize import auto_finalize

    orchestrator = Orchestrator(
        store=store,
        data_dir=paths.data_dir,
        test_commands=config.allowed_test_commands(),
        agents=agents,
        test_runner=SubprocessTestRunner(),
        git=git,
        allow_real_agent_calls=config.allow_real_agent_calls,
        login_check=login_check,
        sandbox=sandbox,
        catalog=catalog,
        self_test_bin=self_test_bin(),
        quota_reader=CodexQuotaReader(),
    )
    from aido.engine.github import GitHubService

    github = GitHubService(orchestrator)

    def finished(run: Run) -> None:
        auto_finalize(orchestrator, run)
        github.after_run(run)

    orchestrator.on_run_finished = finished
    orchestrator.routing.tier_overrides = dict(config.model_tiers)
    orchestrator.on_task_integrated = github.after_integration
    return orchestrator
