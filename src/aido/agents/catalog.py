"""Which models and effort levels can really be used, and how AIDO knows.

Sources, from strongest to weakest:

* ``verified``: AIDO itself completed a call with this model (a run or the
  explicit "Verfügbarkeit testen" check) with the current login.
* ``listed``: the installed CLI names it for this account. Codex keeps the
  model list it receives for the logged-in account in
  ``$CODEX_HOME/models_cache.json`` (only slug, name, visibility and
  reasoning levels are read); Claude Code names its model aliases in
  ``claude --help``.
* ``configured``: added by the user in ``config.yaml`` (``extra_models``);
  usable only after a successful check.
* ``unverified``: known alias that neither source confirms.
* ``failed``: the last check failed.

Only ``verified`` and ``listed`` models can start a run. Nothing here makes a
model call except ``probe_model``, which the user triggers explicitly.
"""

from __future__ import annotations

import json
import os
import re
import tempfile
import threading
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from aido.agents.process import (
    LaunchError,
    ProcessResult,
    api_key_violations,
    resolve_command,
    run_process,
    sanitized_env,
)
from aido.agents.transcript import json_lines
from aido.models import CLAUDE_EFFORTS, CODEX_EFFORTS, HARNESS_LABELS

RUNNABLE = frozenset({"verified", "listed"})
STATUS_LABELS = {
    "verified": "bestätigt (erfolgreicher Aufruf)",
    "listed": "von der CLI für dieses Konto gemeldet",
    "configured": "in config.yaml eingetragen – bitte zuerst testen",
    "unverified": "nicht bestätigt – bitte zuerst testen",
    "failed": "letzter Test fehlgeschlagen",
    "unavailable": "nicht wählbar",
}
KNOWN_CLAUDE_ALIASES = ("fable", "opus", "sonnet", "haiku")
_HELP_CACHE_SECONDS = 600.0

Runner = Callable[..., ProcessResult]


@dataclass(frozen=True)
class ModelOption:
    harness: str
    id: str
    label: str
    status: str
    source: str
    efforts: tuple[str, ...]
    default_effort: str | None = None
    note: str = ""
    # What the CLI says about the model (Codex: description and list priority); used by the
    # automatic selection to tell light, standard and frontier models apart.
    description: str = ""
    priority: int | None = None

    @property
    def runnable(self) -> bool:
        return self.status in RUNNABLE

    def to_json(self) -> dict[str, Any]:
        data = asdict(self)
        data["runnable"] = self.runnable
        data["status_label"] = STATUS_LABELS.get(self.status, self.status)
        return data


@dataclass
class HarnessInfo:
    harness: str
    label: str
    installed: bool
    models: list[ModelOption] = field(default_factory=list)
    efforts: tuple[str, ...] = ()
    note: str = ""

    def to_json(self) -> dict[str, Any]:
        return {
            "harness": self.harness,
            "label": self.label,
            "installed": self.installed,
            "efforts": list(self.efforts),
            "note": self.note,
            "models": [m.to_json() for m in self.models],
        }


class ModelCatalog:
    def __init__(
        self,
        *,
        evidence: Callable[[], Mapping[tuple[str, str], Mapping[str, Any]]] = dict,
        extra_models: Mapping[str, Sequence[str]] | None = None,
        runner: Runner = run_process,
        codex_home: Path | None = None,
        which: Callable[[str], list[str]] = resolve_command,
        ollama: Callable[[], HarnessInfo] | None = None,
    ) -> None:
        self._evidence = evidence
        self._extra = {k: list(v) for k, v in (extra_models or {}).items()}
        self._runner = runner
        self._codex_home = codex_home
        self._which = which
        self._ollama = ollama  # live inventory of the local-model server (agents/ollama)
        self._lock = threading.Lock()
        self._claude_help: tuple[float, str] | None = None

    # --- sources ------------------------------------------------------------------

    def _claude_aliases(self) -> tuple[list[str], bool]:
        with self._lock:
            cached = self._claude_help
            if cached is None or time.monotonic() - cached[0] > _HELP_CACHE_SECONDS:
                try:
                    command = self._which("claude")
                    result = self._runner(
                        [*command, "--help"], cwd=Path(tempfile.gettempdir()), timeout=30
                    )
                    text = result.stdout
                except (LaunchError, OSError):
                    text = ""
                self._claude_help = cached = (time.monotonic(), text)
        text = cached[1]
        if not text:
            return [], False
        match = re.search(r"--model <model>(.*?)(?:\n\s{2}-|\Z)", text, re.S)
        aliases = re.findall(r"'([a-z][a-z0-9.\-]*)'", match.group(1)) if match else []
        return aliases, True

    def _codex_cache(self) -> tuple[list[dict[str, Any]], str | None]:
        home = self._codex_home or Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex")
        path = home / "models_cache.json"
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return [], None
        models = []
        for item in data.get("models") or []:
            if not isinstance(item, dict) or not isinstance(item.get("slug"), str):
                continue
            levels = [
                level.get("effort")
                for level in item.get("supported_reasoning_levels") or []
                if isinstance(level, dict) and level.get("effort") in CODEX_EFFORTS
            ]
            models.append(
                {
                    "slug": item["slug"],
                    "name": str(item.get("display_name") or item["slug"]),
                    "visible": item.get("visibility") == "list",
                    "efforts": tuple(levels) or CODEX_EFFORTS,
                    "default": item.get("default_reasoning_level"),
                    "description": str(item.get("description") or "")[:300],
                    "priority": item.get("priority")
                    if isinstance(item.get("priority"), int)
                    else None,
                }
            )
        return models, str(data.get("fetched_at") or "") or None

    def _installed(self, name: str) -> bool:
        try:
            self._which(name)
        except LaunchError:
            return False
        return True

    # --- catalog --------------------------------------------------------------------

    def harnesses(self) -> list[HarnessInfo]:
        evidence = self._evidence()
        found = [self._claude(evidence), self._codex(evidence)]
        if self._ollama is not None:
            found.append(self._ollama())
        return found

    def _status(
        self,
        evidence: Mapping[tuple[str, str], Mapping[str, Any]],
        harness: str,
        model: str,
        base: str,
    ) -> tuple[str, str]:
        info = evidence.get((harness, model))
        if info:
            if info.get("last_failed_at") and (
                not info.get("last_ok_at") or info["last_failed_at"] > info["last_ok_at"]
            ):
                return "failed", f"Test am {info['last_failed_at']}: {info.get('detail', '')}"
            if info.get("last_ok_at"):
                observed = info.get("observed")
                return "verified", f"zuletzt erfolgreich am {info['last_ok_at']}" + (
                    f" (gemeldet: {observed})" if observed else ""
                )
        return base, ""

    def _claude(self, evidence: Mapping[tuple[str, str], Mapping[str, Any]]) -> HarnessInfo:
        installed = self._installed("claude")
        info = HarnessInfo(
            "claude-code", HARNESS_LABELS["claude-code"], installed, efforts=CLAUDE_EFFORTS
        )
        if not installed:
            info.note = "Claude Code ist nicht installiert oder nicht im PATH."
            return info
        aliases, ok = self._claude_aliases()
        names: list[str] = []
        for alias in [*aliases, *KNOWN_CLAUDE_ALIASES, *self._extra.get("claude-code", [])]:
            if alias not in names:
                names.append(alias)
        for (harness, model), _ in evidence.items():
            if harness == "claude-code" and model not in names:
                names.append(model)
        for name in names:
            if name in aliases:
                base, source = "listed", "claude --help (Modell-Alias)"
            elif name in self._extra.get("claude-code", []):
                base, source = "configured", "config.yaml"
            else:
                base, source = "unverified", "bekannter Alias, von der CLI nicht genannt"
            status, note = self._status(evidence, "claude-code", name, base)
            info.models.append(
                ModelOption(
                    "claude-code",
                    name,
                    name,
                    status,
                    source,
                    CLAUDE_EFFORTS,
                    None,
                    note or "Effort-Stufen laut `claude --help`",
                )
            )
        if not ok:
            info.note = "Modell-Aliasse konnten nicht aus `claude --help` gelesen werden."
        return info

    def _codex(self, evidence: Mapping[tuple[str, str], Mapping[str, Any]]) -> HarnessInfo:
        installed = self._installed("codex")
        info = HarnessInfo(
            "codex-cli", HARNESS_LABELS["codex-cli"], installed, efforts=CODEX_EFFORTS
        )
        if not installed:
            info.note = "Codex CLI ist nicht installiert oder nicht im PATH."
            return info
        cached, fetched = self._codex_cache()
        seen: set[str] = set()
        for item in cached:
            if not item["visible"]:
                continue
            seen.add(item["slug"])
            status, note = self._status(evidence, "codex-cli", item["slug"], "listed")
            info.models.append(
                ModelOption(
                    "codex-cli",
                    item["slug"],
                    item["name"],
                    status,
                    f"Codex-Modellliste dieses Kontos (Stand {fetched or 'unbekannt'})",
                    item["efforts"],
                    item["default"],
                    note,
                    item["description"],
                    item["priority"],
                )
            )
        extra = [*self._extra.get("codex-cli", [])]
        extra += [m for (h, m) in evidence if h == "codex-cli"]
        for name in extra:
            if name in seen:
                continue
            seen.add(name)
            base = "configured" if name in self._extra.get("codex-cli", []) else "unverified"
            status, note = self._status(evidence, "codex-cli", name, base)
            info.models.append(
                ModelOption(
                    "codex-cli", name, name, status, "config.yaml", CODEX_EFFORTS, None, note
                )
            )
        if not cached:
            info.note = (
                "Die Codex-Modellliste ist noch nicht vorhanden (sie entsteht beim ersten "
                "Codex-Start). Modelle bitte über 'Verfügbarkeit testen' bestätigen."
            )
        return info

    def find(self, harness: str, model: str) -> ModelOption | None:
        for info in self.harnesses():
            if info.harness == harness:
                return next((m for m in info.models if m.id == model), None)
        return None

    def check_selection(self, harness: str, model: str, effort: str) -> str | None:
        """A German explanation why this combination cannot run, or None."""
        if harness == "ollama":
            info = next((h for h in self.harnesses() if h.harness == harness), None)
            if info is None or not info.installed:
                return None  # server unreachable: a run waits for it, the setting may be right
        option = self.find(harness, model)
        label = HARNESS_LABELS.get(harness, harness)
        if option is None:
            return f"Modell '{model}' ist für {label} nicht bekannt."
        if not option.runnable:
            return f"Modell '{model}' ({label}): {STATUS_LABELS[option.status]}."
        if effort not in option.efforts:
            return (
                f"Effort '{effort}' wird von '{model}' nicht unterstützt "
                f"(möglich: {', '.join(option.efforts)})."
            )
        return None

    # --- explicit availability check (makes one small model call) ---------------------

    def probe_model(self, harness: str, model: str, effort: str | None) -> dict[str, Any]:
        if names := api_key_violations():
            return {"ok": False, "detail": "API-Schlüssel gesetzt: " + ", ".join(names)}
        work = Path(tempfile.mkdtemp(prefix="aido-model-check-"))
        try:
            if harness == "claude-code":
                argv = [
                    *self._which("claude"),
                    "-p",
                    "--output-format",
                    "stream-json",
                    "--verbose",
                    "--model",
                    model,
                    "--tools",
                    "",
                    "--permission-prompts",
                    "none",
                    "--strict-mcp-config",
                    "--no-session-persistence",
                ]
                if effort:
                    argv += ["--effort", effort]
            elif harness == "codex-cli":
                argv = [
                    *self._which("codex"),
                    "exec",
                    "--ephemeral",
                    "--sandbox",
                    "read-only",
                    "--skip-git-repo-check",
                    "-C",
                    str(work),
                    "--json",
                    "--color",
                    "never",
                    "-m",
                    model,
                ]
                if effort:
                    argv += ["-c", f"model_reasoning_effort={effort}"]
                argv.append("-")
            else:
                return {"ok": False, "detail": "unbekannter Anbieter"}
            result = self._runner(
                argv,
                cwd=work,
                timeout=180,
                stdin_text="Reply with the single word OK.",
                env=sanitized_env(),
            )
        except LaunchError as exc:
            return {"ok": False, "detail": str(exc)}
        finally:
            for child in work.glob("*"):
                child.unlink(missing_ok=True)
            work.rmdir()
        return _probe_outcome(harness, result)


def _probe_outcome(harness: str, result: ProcessResult) -> dict[str, Any]:
    events = json_lines(result.stdout)
    if harness == "claude-code":
        final = next((e for e in reversed(events) if e.get("type") == "result"), None)
        if final and final.get("subtype") == "success" and not final.get("is_error"):
            observed = ",".join(sorted((final.get("modelUsage") or {}).keys())) or None
            return {"ok": True, "observed": observed, "detail": "Antwort erhalten"}
        message = str((final or {}).get("result") or result.stderr or result.stdout)[-300:]
        return {"ok": False, "detail": message.strip() or f"Exit {result.exit_code}"}
    if result.exit_code == 0 and any(e.get("type") == "turn.completed" for e in events):
        return {"ok": True, "observed": None, "detail": "Antwort erhalten"}
    errors = [
        str(e.get("message") or (e.get("error") or {}).get("message") or "")
        for e in events
        if e.get("type") in ("error", "turn.failed")
    ]
    detail = (errors[-1] if errors else result.stderr or result.stdout)[-300:]
    return {"ok": False, "detail": detail.strip() or f"Exit {result.exit_code}"}
