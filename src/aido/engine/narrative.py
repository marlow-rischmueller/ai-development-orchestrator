"""Plain-language (German) descriptions of engine events for the GUI and reports.

Every stored event keeps its technical message; this module only adds a
readable title, a tone (success, progress, warning, error, info) and whether
the event marks the *start* of something or a *result*, so the timeline never
presents a started step as finished.
"""

from __future__ import annotations

import re
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

from aido.models import Event

BERLIN = ZoneInfo("Europe/Berlin")
HARNESS = {
    "claude-code": "Claude",
    "codex-cli": "Codex",
    "ollama": "Ollama (lokal)",
    "mock-worker": "Mock-Worker",
    "mock-reviewer": "Mock-Reviewer",
    "mock-planner": "Mock-Planer",
}
STATE_LABELS = {
    "running": "läuft",
    "paused": "pausiert",
    "waiting_limit": "wartet auf Nutzungslimit",
    "waiting_window": "wartet auf Zeitfenster",
    "waiting_provider": "wartet auf Ollama-Server",
    "stopped": "gestoppt",
    "needs_user": "wartet auf Sie",
    "completed": "abgeschlossen",
    "cancelled": "geschlossen",
}
TASK_LABELS = {
    "queued": "geplant",
    "implementing": "in Umsetzung",
    "testing": "Tests laufen",
    "reviewing": "im Review",
    "changes_requested": "Korrektur nötig",
    "correcting": "in Korrektur",
    "approved": "freigegeben",
    "integrating": "wird übernommen",
    "integrated": "integriert",
    "completed": "erledigt (integriert)",
    "blocked": "blockiert",
    "cancelled": "abgebrochen",
}

_REASONS = (
    (
        r"^all executable tasks are done; waiting on blocked dependencies or locked: (.+)$",
        r"alle ausführbaren Aufgaben erledigt; weiterhin offen (abhängig oder gesperrt): \1",
    ),
    (r"^all executable tasks are done$", "alle ausführbaren Aufgaben erledigt"),
    (r"^maximum of (\d+) task\(s\) reached$", r"maximale Anzahl von \1 Aufgabe(n) erreicht"),
    (r"^maximum run time of (\d+) min reached$", r"maximale Laufzeit von \1 Minuten erreicht"),
    (r"^deadline reached$", "Endzeitpunkt erreicht"),
    (r"^closed by user$", "vom Benutzer geschlossen"),
    (r"^stopped by user.*$", "vom Benutzer gestoppt"),
    (r"^stopped after the current task$", "nach der aktuellen Aufgabe gestoppt"),
    (r"^paused by user$", "vom Benutzer pausiert"),
    (r"^resumed by user$", "vom Benutzer fortgesetzt"),
    (
        r"^the worker produced no changes for the requested corrections$",
        "der Worker hat für die Korrekturen nichts geändert",
    ),
    (r"^the worker produced no changes$", "der Worker hat nichts geändert"),
    (r"^question: (.+)$", r"Rückfrage: \1"),
    (
        r"^(review|tests) still not passing for \w+ after (\d+) correction round\(s\) \(limit (\d+)\)$",
        r"nach \2 Korrekturrunde(n) noch nicht bestanden (Grenze \3)",
    ),
    (
        r"^technical failure after (\d+) retries: (.+)$",
        r"technischer Fehler nach \1 Wiederholungen: \2",
    ),
    (
        r"^run closed by user before the task finished.*$",
        "Run wurde vor Abschluss geschlossen – für einen neuen Versuch erneut einplanen",
    ),
    (r"^no approved test command is configured.*$", "kein freigegebener Testbefehl eingestellt"),
    (r"^the sandbox is not verified: (.+)$", r"Sandbox nicht nachgewiesen: \1"),
    (r"^the test command could not be started: (.+)$", r"Testbefehl startet nicht: \1"),
    (r"^gate re-check failed: (.+)$", r"erneute Freigabeprüfung fehlgeschlagen: \1"),
    (
        r"^(.+) is not a fast-forward of (.+); a manual merge is required$",
        r"Stand passt nicht mehr linear auf \2 – manuelles Zusammenführen nötig",
    ),
    (
        r"^usage precaution: five_hour at (\d+)% \(threshold (\d+)%\) until (.+)$",
        r"vorsorgliche Pause: 5-Stunden-Fenster bei \1 % (Schwelle \2 %), weiter ab \3",
    ),
    (
        r"^usage precaution: seven_day at (\d+)% \(threshold (\d+)%\) until (.+)$",
        r"vorsorgliche Pause: Wochenfenster bei \1 % (Schwelle \2 %), weiter ab \3",
    ),
    (
        r"^usage precaution: (\w+) at (\d+)% \(threshold (\d+)%\) until (.+)$",
        r"vorsorgliche Pause: Fenster \1 bei \2 % (Schwelle \3 %), weiter ab \4",
    ),
    (r"^usage limit \(reported\) until (.+)$", r"Nutzungslimit, laut CLI bis \1"),
    (r"^usage limit \(unknown, backoff\) until (.+)$", r"Nutzungslimit, geschätzt bis \1"),
    (r"^weekly limit \(reported\) until (.+)$", r"Wochenlimit, laut CLI bis \1"),
    (r"^weekly limit \(unknown, backoff\) until (.+)$", r"Wochenlimit, geschätzt bis \1"),
    (r"^retrying: (.+)$", r"neuer Versuch geplant: \1"),
    (r"^outside the time window; next start (.+)$", r"außerhalb des Zeitfensters, Start \1"),
    (r"^integrated as (\w+)$", r"integriert als \1"),
    (
        r"^change too large for a complete review: (.+)$",
        r"Änderung zu groß für ein vollständiges Review: \1",
    ),
    (
        r"^(\w+) \((.+)\) approved (\w+) without complete context: (.+)$",
        r"Freigabe ohne vollständigen Kontext (\2) - zählt nicht: \4",
    ),
    (r"^re-queued by user$", "vom Benutzer neu eingeplant"),
    (r"^cancelled by user$", "vom Benutzer abgebrochen"),
)


def local_time(value: str | datetime | None, with_date: bool = False) -> str:
    if not value:
        return "–"
    moment = datetime.fromisoformat(value) if isinstance(value, str) else value
    fmt = "%d.%m. %H:%M" if with_date else "%H:%M"
    return moment.astimezone(BERLIN).strftime(fmt)


def reason_de(text: str | None) -> str:
    if not text:
        return ""
    for pattern, replacement in _REASONS:
        if re.match(pattern, text):
            translated = re.sub(pattern, replacement, text)
            return re.sub(
                r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\+00:00|Z)?",
                lambda m: local_time(m.group(0), with_date=True),
                translated,
            )
    return text


def harness(name: str | None) -> str:
    return HARNESS.get(name or "", name or "Agent")


def describe(event: Event, task_key: str | None = None, task_title: str = "") -> dict[str, str]:
    """Title, tone and phase of one event."""
    p: dict[str, Any] = event.payload or {}
    key = task_key or _task_key(event) or "Aufgabe"
    title_of = task_title
    who = harness(p.get("harness"))
    t = event.type
    tone, phase = "info", "done"
    if t == "run_started":
        text = f"Run gestartet – AIDO arbeitet auf {p.get('integration_branch', 'dem Integrationsbranch')}"
        tone = "progress"
    elif t == "run_continues":
        if p.get("continued"):
            text = "Run baut auf dem noch nicht übernommenen Stand des letzten Runs auf"
        else:
            text = f"Run läuft weiter (vorher: {STATE_LABELS.get(p.get('after', ''), p.get('after', ''))})"
        tone = "progress"
    elif t == "task_started":
        text = (
            f"{key} „{title_of}“ gestartet – nächste bereite Aufgabe"
            if title_of
            else f"{key} gestartet"
        )
        tone, phase = "progress", "started"
    elif t == "worker_started":
        if p.get("kind") == "correct":
            text = f"{who} korrigiert {key} – Runde {p.get('round', '?')} von {p.get('max_rounds', '?')}"
            if p.get("resumed"):
                text += " (setzt die eigene Sitzung fort)"
        else:
            text = f"{who} setzt {key} um"
        if p.get("notes"):
            text += f" – mit {p['notes']} Hinweis(en) von Ihnen"
        tone, phase = "progress", "started"
    elif t == "worker_finished":
        if p.get("question"):
            text, tone = f"{who} hat eine Rückfrage zu {key}", "warning"
        else:
            text, tone = f"{who} hat die Arbeit an {key} beendet", "progress"
    elif t == "commit_recorded":
        files = p.get("files") or []
        text = f"Änderungen an {key} gesichert (Commit {str(p.get('sha', ''))[:10]}, {len(files)} Datei(en))"
        tone = "progress"
    elif t == "tests_started":
        where = "in der Sandbox" if p.get("isolation") == "sandbox" else "ohne Isolation"
        what = {"check": "Pflichtprüfung", "review": "Vom Reviewer angeforderte Prüfung"}.get(
            p.get("origin") or "", "Tests"
        )
        name = f" „{p.get('command_id')}“" if p.get("origin") in ("check", "review") else ""
        text, tone, phase = f"{what}{name} für {key} läuft ({where})", "progress", "started"
    elif t == "tests_passed":
        checks = p.get("checks") or []
        extra = f" (inkl. {', '.join(checks)})" if checks else ""
        summary = f": {p['summary']}" if p.get("summary") else ""
        text, tone = f"Alle Tests für {key} bestanden{extra}{summary}", "success"
    elif t == "tests_failed":
        what = {"check": "Pflichtprüfung", "review": "Reviewer-Prüfung"}.get(
            p.get("origin") or "", "Tests"
        )
        summary = f" ({p['summary']})" if p.get("summary") else ""
        text = (
            f"{what} „{p.get('command_id', '')}“ für {key} fehlgeschlagen{summary} – "
            "Korrektur folgt automatisch"
        )
        tone = "warning"
    elif t == "review_check_passed":
        summary = f": {p['summary']}" if p.get("summary") else ""
        text = f"Vom Reviewer angeforderte Prüfung „{p.get('command_id')}“ bestanden{summary}"
        tone = "success"
    elif t == "review_checks_ignored":
        text = (
            f"Reviewer wollte nicht freigegebene Prüfung(en) {', '.join(p.get('ignored') or [])} "
            "– ignoriert"
        )
        tone = "warning"
    elif t == "review_started":
        text = f"{who} prüft {key} unabhängig"
        if p.get("independence") == "same-provider":
            text += " (gleicher Anbieter, eigene Sitzung)"
        if p.get("incremental"):
            text += " – mit Fokus auf die Korrekturen"
        tone, phase = "progress", "started"
    elif t == "review_recorded":
        if p.get("verdict") == "approved":
            text, tone = f"{who} hat {key} freigegeben", "success"
        else:
            text = f"{who} hat in {key} {p.get('findings', '?')} Problem(e) gefunden"
            tone = "warning"
    elif t == "changes_requested":
        source = "Tests" if p.get("source") == "tests" else "Review"
        count = len(p.get("findings") or [])
        text = (
            f"Korrekturauftrag für {key}: {count} Punkt(e) aus {source} gesammelt "
            f"(Runde {p.get('round', '?')} von {p.get('limit', '?')})"
        )
        tone = "warning"
    elif t == "correction_started":
        text = f"Korrekturrunde {p.get('round', '?')} von {p.get('limit', '?')} für {key} beginnt"
        tone, phase = "progress", "started"
    elif t == "gate_approved":
        text = f"{key} hat alle Prüfungen bestanden (Tests und Review für genau diesen Commit)"
        tone = "success"
    elif t == "integration_started":
        text, tone, phase = f"{key} wird in den Integrationsstand übernommen", "progress", "started"
    elif t == "integrated":
        text = f"{key} wurde in den Integrationsstand übernommen ({p.get('base_branch', 'main')} unverändert)"
        tone = "success"
    elif t == "task_completed":
        text, tone = f"{key} erledigt ({p.get('rounds', 0)} Korrekturrunde(n))", "success"
    elif t == "corrections_exhausted":
        text = f"{key}: nach {p.get('rounds', '?')} Korrekturrunde(n) noch nicht freigegeben – Ihre Entscheidung ist nötig"
        tone = "error"
    elif t == "worker_question":
        text, tone = f"Rückfrage zu {key}: {p.get('question', '')}", "error"
    elif t == "task_blocked":
        text, tone = (
            f"{key} blockiert: {reason_de(p.get('reason') or _after_colon(event.message))}",
            "error",
        )
    elif t == "technical_retry":
        text = (
            f"Technisches Problem bei {key} – neuer Versuch {p.get('retry', '?')}/{p.get('limit', '?')} "
            f"um {local_time(p.get('resume_at'))} (zählt nicht als Korrekturrunde)"
        )
        tone = "warning"
    elif t == "waiting_limit" and p.get("precaution"):
        window = {"five_hour": "5-Stunden-Fenster", "seven_day": "Wochenfenster"}.get(
            p.get("window"), p.get("window") or "Fenster"
        )
        text = (
            f"Vorsorgliche Pause: {harness(p.get('harness'))} {window} bei "
            f"{round(float(p.get('utilization') or 0) * 100)} % (Schwelle {p.get('threshold')} %) – "
            f"keine neuen Aufrufe, weiter ab {local_time(p.get('resume_at'), with_date=True)} "
            "(Resetzeit laut Anbieter)"
        )
        tone = "warning"
    elif t == "waiting_limit":
        source = "laut CLI" if p.get("observed") else "geschätzt"
        text = (
            f"Nutzungslimit von {harness(p.get('harness'))} erreicht – AIDO wartet bis "
            f"{local_time(p.get('resume_at'), with_date=True)} ({source}) und macht dann weiter"
        )
        tone = "warning"
    elif t == "waiting_provider":
        text = (
            f"Ollama-Server nicht erreichbar (seit {local_time(p.get('since'), True)}) – "
            f"nächste Prüfung {local_time(p.get('resume_at'), True)}; kein Anbieterwechsel"
        )
        tone = "warning"
    elif t == "waiting_window":
        text = f"Außerhalb des Zeitfensters – nächster Start {local_time(p.get('resume_at'), True)}"
    elif t == "needs_user":
        text, tone = (
            f"Ihre Aktion ist nötig: {p.get('reason') or _after_colon(event.message)}",
            "error",
        )
    elif t == "call_interrupted":
        text = f"Agentenlauf für {key} wurde durch einen Neustart unterbrochen – wird wiederholt"
        tone = "warning"
    elif t == "pause_requested":
        text = "Pause angefordert – greift nach dem laufenden Schritt"
    elif t == "run_paused":
        text, tone = "Run pausiert", "warning"
    elif t == "stop_after_current_requested":
        text = "Stopp nach der aktuellen Aufgabe angefordert"
    elif t == "stop_requested":
        text, tone = (
            "Sofortiger Stopp angefordert – der laufende Schritt wird abgebrochen",
            "warning",
        )
    elif t == "run_stopped":
        text, tone = (
            "Run gestoppt – mit „Fortsetzen“ geht es am gespeicherten Stand weiter",
            "warning",
        )
    elif t == "run_resumed":
        text, tone = "Run fortgesetzt", "progress"
    elif t == "run_closed":
        text = "Run geschlossen"
    elif t == "run_finished":
        text = f"Run beendet: {reason_de(_after_colon(event.message))}"
        tone = "success"
    elif t == "user_message":
        text = f"Ihre Nachricht an {key} wurde gespeichert"
    elif t == "checkpoint_restored":
        tasks = ", ".join(p.get("tasks") or [])
        text = (
            f"Auf geprüften Checkpoint {str(p.get('to_sha', ''))[:10]} zurückgesetzt – "
            f"neu eingeplant: {tasks or '–'} (Sicherung: {p.get('backup', '–')})"
        )
        tone = "warning"
    elif t == "github_pr":
        action = "angelegt" if p.get("action") == "created" else "aktualisiert"
        auto = " (automatisch)" if p.get("automatic") else ""
        text, tone = f"Pull Request {action}{auto}: {p.get('url') or p.get('number')}", "success"
    elif t == "github_pushed":
        text = f"{p.get('branch')} auf GitHub gesichert ({str(p.get('sha', ''))[:10]})"
        tone = "success"
    elif t == "github_merged":
        auto = " automatisch" if p.get("automatic") else ""
        text = f"Pull Request #{p.get('number')}{auto} gemergt – geprüfter Stand {str(p.get('sha', ''))[:10]}"
        tone = "success"
    elif t in ("github_failed", "github_merge_failed"):
        text, tone = f"GitHub-Schritt nicht ausgeführt: {_after_colon(event.message)}", "warning"
    elif t == "plan_waiting":
        text, tone = f"Planung wartet: {_after_colon(event.message)}", "warning"
    elif t == "plan_resumed":
        text, tone = "Planung läuft nach dem Reset weiter", "progress"
    elif t == "plan_ready":
        text, tone = "Planung fertig – bitte den Plan prüfen und bestätigen", "success"
    elif t == "plan_failed":
        text, tone = f"Planung fehlgeschlagen: {_after_colon(event.message)}", "error"
    elif t == "plan_applied":
        text, tone = f"Plan übernommen: {_after_colon(event.message)}", "success"
    elif t == "tasks_imported":
        text, tone = f"Aufgaben angelegt: {_after_colon(event.message)}", "success"
    elif t == "task_created":
        text = f"{key} angelegt"
    elif t == "task_updated":
        text = f"{key} geändert"
    elif t == "task_requeued":
        text = f"{key} wieder eingeplant"
    elif t == "task_cancelled":
        text = f"{key} abgebrochen"
    elif t == "settings_changed":
        text = "Projekteinstellungen gespeichert"
    elif t == "finalized":
        text = (
            f"{p.get('target_branch')} wurde auf den geprüften Stand "
            f"{str(p.get('to_sha', ''))[:10]} gebracht"
        )
        tone = "success"
    elif t == "finalize_failed":
        text = f"Übernahme in {p.get('target_branch')} nicht durchgeführt: {_after_colon(event.message)}"
        tone = "warning"
    elif t == "branches_cleaned":
        text = f"{len(p.get('branches') or [])} AIDO-Branch(es) aufgeräumt"
    elif t == "routing_rule_changed" and p.get("rule"):
        text = "Modellwahl-Regel angepasst"
    elif t == "routing_rule_changed" and p.get("reset"):
        text = "Modellwahl-Regeln zurückgesetzt"
    elif t == "review_incomplete":
        text, tone = "Review unvollständig – Aufgabe angehalten", "warning"
    else:
        text = event.message
    return {"title": text, "tone": tone, "phase": phase}


def _after_colon(message: str) -> str:
    return message.split(": ", 1)[1] if ": " in message else message


def _task_key(event: Event) -> str | None:
    match = re.match(r"^(T\d+)\b", event.message)
    return match.group(1) if match else None
