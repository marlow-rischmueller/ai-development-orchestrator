"""Readable transcripts and usage numbers from the agent CLIs' JSON event streams.

Claude Code (``--output-format stream-json --verbose``) and Codex
(``exec --json``) both write one JSON object per line. These helpers turn
them into terminal-like entries for the GUI (text, tool calls, results,
errors) and extract the numbers the CLIs report themselves: tokens per call
and, for Claude Code, the subscription rate-limit windows. Nothing is
estimated; missing numbers stay missing.
"""

from __future__ import annotations

import json
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from aido.agents.process import redact

MAX_ENTRY = 4000


@dataclass(frozen=True)
class Entry:
    kind: str  # text, tool, tool_result, thinking, user, result, error, info
    text: str
    detail: str = ""

    def to_json(self) -> dict[str, str]:
        return {"kind": self.kind, "text": self.text, "detail": self.detail}


def json_lines(text: str) -> list[dict[str, Any]]:
    events = []
    for line in text.splitlines():
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            value = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(value, dict):
            events.append(value)
    return events


def _clip(text: str, limit: int = MAX_ENTRY) -> str:
    text = redact(text)
    return text if len(text) <= limit else text[:limit] + " …"


def _tool_label(name: str, data: dict[str, Any]) -> str:
    for key in ("command", "file_path", "path", "pattern", "url", "query"):
        if key in data and data[key]:
            return f"{name}: {data[key]}"
    if name == "TodoWrite":
        todos = data.get("todos") or []
        return f"{name}: {len(todos)} Punkte"
    return name


def claude_entries(events: Iterable[dict[str, Any]]) -> list[Entry]:
    entries: list[Entry] = []
    for event in events:
        kind = event.get("type")
        if kind == "assistant":
            for block in (event.get("message") or {}).get("content") or []:
                if not isinstance(block, dict):
                    continue
                if block.get("type") == "text" and block.get("text", "").strip():
                    entries.append(Entry("text", _clip(block["text"].strip())))
                elif block.get("type") == "tool_use":
                    data = block.get("input") if isinstance(block.get("input"), dict) else {}
                    detail = json.dumps(data, ensure_ascii=False)
                    entries.append(
                        Entry(
                            "tool",
                            _clip(_tool_label(str(block.get("name")), data), 300),
                            _clip(detail),
                        )
                    )
                elif block.get("type") == "thinking" and block.get("thinking", "").strip():
                    entries.append(Entry("thinking", _clip(block["thinking"].strip(), 600)))
        elif kind == "user":
            content = (event.get("message") or {}).get("content")
            if isinstance(content, str):
                entries.append(Entry("user", _clip(content)))
                continue
            for block in content or []:
                if not isinstance(block, dict):
                    continue
                if block.get("type") == "tool_result":
                    body = block.get("content")
                    if isinstance(body, list):
                        body = "\n".join(
                            str(b.get("text", "")) for b in body if isinstance(b, dict)
                        )
                    text = str(body or "")
                    label = "Fehler im Werkzeug" if block.get("is_error") else "Ergebnis"
                    first = text.strip().splitlines()[0] if text.strip() else ""
                    entries.append(
                        Entry(
                            "error" if block.get("is_error") else "tool_result",
                            _clip(f"{label}: {first}", 300),
                            _clip(text),
                        )
                    )
                elif block.get("type") == "text":
                    entries.append(Entry("user", _clip(str(block.get("text", "")))))
        elif kind == "result":
            ok = event.get("subtype") == "success" and not event.get("is_error")
            text = str(event.get("result") or event.get("subtype") or "")
            entries.append(Entry("result" if ok else "error", _clip(text)))
        elif kind == "system" and event.get("subtype") == "init":
            model = event.get("model") or "?"
            entries.append(Entry("info", f"Sitzung gestartet (Modell {model})"))
    return entries


def codex_entries(events: Iterable[dict[str, Any]]) -> list[Entry]:
    entries: list[Entry] = []
    for event in events:
        kind = event.get("type")
        item = event.get("item") if isinstance(event.get("item"), dict) else None
        if kind == "thread.started":
            entries.append(Entry("info", "Sitzung gestartet"))
        elif kind == "item.started" and item and item.get("type") == "command_execution":
            entries.append(Entry("tool", _clip(f"Befehl: {item.get('command', '')}", 300)))
        elif kind == "item.completed" and item:
            item_type = item.get("type")
            if item_type == "agent_message":
                entries.append(Entry("text", _clip(str(item.get("text", "")))))
            elif item_type == "reasoning" and item.get("text"):
                entries.append(Entry("thinking", _clip(str(item["text"]), 600)))
            elif item_type == "command_execution":
                code = item.get("exit_code")
                output = str(item.get("aggregated_output", ""))
                entries.append(
                    Entry(
                        "tool_result" if code in (0, None) else "error",
                        _clip(f"Befehl beendet (Exit {code})", 300),
                        _clip(output),
                    )
                )
            elif item_type == "file_change":
                changes = item.get("changes") or []
                paths = ", ".join(str(c.get("path", "")) for c in changes if isinstance(c, dict))
                entries.append(Entry("tool", _clip(f"Dateien geändert: {paths}", 300)))
            elif item_type == "error" and item.get("message"):
                text = str(item["message"])
                if "under-development features" not in text.lower():
                    entries.append(Entry("error", _clip(text)))
        elif kind in ("error", "turn.failed"):
            error = event.get("error")
            message = event.get("message") or (
                error.get("message") if isinstance(error, dict) else None
            )
            entries.append(Entry("error", _clip(str(message or kind))))
        elif kind == "turn.completed":
            entries.append(Entry("result", "Arbeitsschritt abgeschlossen"))
    return entries


def entries_for(harness: str, text: str) -> list[Entry]:
    events = json_lines(text)
    if harness == "codex-cli":
        return codex_entries(events)
    if harness == "claude-code":
        return claude_entries(events)
    kinds = {str(e.get("type", "")) for e in events}
    if kinds & {"assistant", "user", "result", "system"}:
        return claude_entries(events)
    if any(k.startswith(("item.", "thread.", "turn.")) for k in kinds):
        return codex_entries(events)
    return [Entry("text", _clip(line)) for line in text.splitlines() if line.strip()]


# --- usage ------------------------------------------------------------------------


def token_totals(usage: dict[str, Any] | None) -> dict[str, int] | None:
    """Comparable token numbers of one reported call, or None if nothing was reported.

    The CLIs count differently: Codex' ``input_tokens`` already contain the cached part,
    Claude Code reports cache reads and cache writes separately from ``input_tokens``.
    ``input`` here is always the whole input, ``cached`` the reused part of it.
    """
    if not usage:
        return None
    numbers = {k: v for k, v in usage.items() if isinstance(v, int) and not isinstance(v, bool)}
    if "input_tokens" not in numbers and "output_tokens" not in numbers:
        return None  # e.g. only "turns": no token report at all
    raw_in = numbers.get("input_tokens", 0)
    cached = numbers.get("cached_input_tokens", 0)
    if usage.get("source") == "codex-cli":
        total_in = raw_in
    else:  # Claude Code (and older records without a source, which were Claude)
        total_in = raw_in + cached + numbers.get("cache_write_tokens", 0)
    return {
        "input": total_in,
        "cached": min(cached, total_in),
        "output": numbers.get("output_tokens", 0),
    }


def claude_usage(events: Iterable[dict[str, Any]]) -> dict[str, Any] | None:
    """Token numbers of all result events (one per turn), as reported by Claude Code."""
    total: dict[str, Any] = {}
    found = False
    for event in events:
        if event.get("type") != "result":
            continue
        found = True
        usage = event.get("usage") or {}
        for source, target in (
            ("input_tokens", "input_tokens"),
            ("output_tokens", "output_tokens"),
            ("cache_read_input_tokens", "cached_input_tokens"),
            ("cache_creation_input_tokens", "cache_write_tokens"),
        ):
            if isinstance(usage.get(source), int):
                total[target] = total.get(target, 0) + usage[source]
        if isinstance(event.get("num_turns"), int):
            total["turns"] = total.get("turns", 0) + event["num_turns"]
        if isinstance(event.get("duration_ms"), int):
            total["agent_seconds"] = round(
                total.get("agent_seconds", 0) + event["duration_ms"] / 1000, 1
            )
    if not found:
        return None
    total["source"] = "claude-code"
    return total


def codex_usage(events: Iterable[dict[str, Any]]) -> dict[str, Any] | None:
    total: dict[str, Any] = {}
    found = False
    for event in events:
        if event.get("type") != "turn.completed":
            continue
        found = True
        usage = event.get("usage") or {}
        for source, target in (
            ("input_tokens", "input_tokens"),
            ("output_tokens", "output_tokens"),
            ("cached_input_tokens", "cached_input_tokens"),
            ("reasoning_output_tokens", "reasoning_tokens"),
        ):
            if isinstance(usage.get(source), int):
                total[target] = total.get(target, 0) + usage[source]
        total["turns"] = total.get("turns", 0) + 1
    if not found:
        return None
    total["source"] = "codex-cli"
    return total


def claude_rate_limits(events: Iterable[dict[str, Any]]) -> dict[str, Any] | None:
    """The last subscription rate-limit snapshot Claude Code reported in this stream."""
    latest = None
    for event in events:
        if event.get("type") == "rate_limit_event" and isinstance(
            event.get("rate_limit_info"), dict
        ):
            latest = event["rate_limit_info"]
    if latest is None:
        return None
    windows = {}
    for name, window in (latest.get("unifiedWindows") or {}).items():
        if not isinstance(window, dict):
            continue
        resets = window.get("resetsAt")
        windows[name] = {
            "utilization": window.get("utilization"),
            "status": window.get("status"),
            "resets_at": (
                datetime.fromtimestamp(resets, UTC).isoformat()
                if isinstance(resets, int | float)
                else None
            ),
        }
    resets = latest.get("resetsAt")
    return {
        "status": latest.get("status"),
        "limit_type": latest.get("rateLimitType"),
        "resets_at": (
            datetime.fromtimestamp(resets, UTC).isoformat()
            if isinstance(resets, int | float)
            else None
        ),
        "using_overage": latest.get("isUsingOverage"),
        "windows": windows,
    }
