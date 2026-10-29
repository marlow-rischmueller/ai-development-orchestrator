"""The capability table that AIDO's per-provider safety rules are derived from."""

from __future__ import annotations

from typing import get_args

from aido.agents.capabilities import (
    HARNESSES,
    capabilities,
    needs_inline_material,
    worker_isolation_problem,
)
from aido.agents.codex import NOT_ISOLATABLE
from aido.models import Harness


def test_every_selectable_provider_is_described() -> None:
    # A new provider in the settings must decide these questions explicitly; the fallback
    # for unknown names is restrictive, but silence here would hide the decision.
    assert set(get_args(Harness)) <= set(HARNESSES)


def test_codex_cannot_be_an_isolated_worker_but_may_work_without_isolation() -> None:
    assert worker_isolation_problem("codex-cli", "sandbox") == NOT_ISOLATABLE
    assert worker_isolation_problem("codex-cli", "none") is None
    assert worker_isolation_problem("claude-code", "sandbox") is None


def test_isolated_codex_reviewers_and_planners_get_the_material_inline() -> None:
    assert needs_inline_material("codex-cli", "sandbox")
    assert not needs_inline_material("codex-cli", "none")
    assert not needs_inline_material("claude-code", "sandbox")
    assert not needs_inline_material("mock-reviewer", "sandbox")


def test_an_unknown_harness_gets_the_most_restrictive_answers() -> None:
    unknown = capabilities("some-future-provider")
    assert not unknown.isolated_worker
    assert not unknown.reads_files_when_isolated
    assert not unknown.sandboxes_own_commands
    assert worker_isolation_problem("some-future-provider", "sandbox")
    assert needs_inline_material("some-future-provider", "sandbox")
