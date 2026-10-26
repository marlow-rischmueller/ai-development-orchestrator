"""Backlog import: parsing, validation with understandable messages, preview, apply.

Two formats, both with downloadable templates (``TEMPLATES``):

Markdown::

    ## <Titel>
    Ref: <kurze Kennung, optional>
    Priorität: 10
    Abhängig von: <Ref oder Aufgaben-Schlüssel wie T3>, ...
    <Beschreibung, mehrere Zeilen>
    Akzeptanz:
    - <Kriterium>

JSON: a list of objects (or ``{"tasks": [...]}``) with the keys ``ref``,
``title``, ``description``, ``acceptance``, ``priority``, ``depends_on``.

Dependencies name a ``ref`` from the same file first, otherwise the key of an
existing task (``T3``). Nothing is written before the whole file is valid;
the import then creates all tasks in one transaction. Tasks whose title
already exists (and is not cancelled) are reported as duplicates and skipped,
so importing the same file twice does not duplicate work.
"""

from __future__ import annotations

import json
import re
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any

from aido.engine.quality import check_task, duplicate_issue, near_duplicates
from aido.models import DONE_TASK_STATUSES, Task, TaskStatus

MAX_TITLE = 200
MAX_TEXT = 20_000
MAX_TASKS = 200
ALLOWED_KEYS = ("ref", "title", "description", "acceptance", "priority", "depends_on")
_FIELD = {
    "ref": ("ref", "kennung", "id"),
    "priority": ("priority", "priorität", "prioritaet", "prio"),
    "depends": (
        "depends",
        "depends on",
        "abhängig von",
        "abhaengig von",
        "abhängigkeiten",
        "abhaengigkeiten",
    ),
    "acceptance": (
        "acceptance",
        "acceptance criteria",
        "akzeptanz",
        "akzeptanzkriterien",
        "abnahmekriterien",
    ),
    "description": ("description", "beschreibung"),
}
_LINE_FIELD = re.compile(r"^\s*([A-Za-zÄÖÜäöüß ]{2,30}):\s*(.*)$")
_REF = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.\-#]{0,39}")


@dataclass
class Item:
    index: int
    ref: str
    title: str
    description: str = ""
    acceptance: str = ""
    priority: int = 100
    depends_on: list[str] = field(default_factory=list)
    line: int | None = None
    size: str | None = None  # planner estimate S/M/L
    relevant_files: int = 0


@dataclass(frozen=True)
class Issue:
    level: str  # error or warning
    message: str
    item: int | None = None
    line: int | None = None

    def to_json(self) -> dict[str, Any]:
        return {"level": self.level, "message": self.message, "item": self.item, "line": self.line}


def _issue(level: str, item: Item, message: str) -> Issue:
    return Issue(level, f"{_where(item)}: {message}", item.index, item.line)


def _where(item: Item) -> str:
    line = f", Zeile {item.line}" if item.line else ""
    return f"Aufgabe {item.index + 1} ('{item.title[:60]}'{line})"


def parse_markdown(text: str) -> tuple[list[Item], list[Issue]]:
    items: list[Item] = []
    issues: list[Issue] = []
    current: Item | None = None
    target = "description"
    description: list[str] = []
    acceptance: list[str] = []

    def close() -> None:
        if current is not None:
            current.description = "\n".join(description).strip()
            current.acceptance = "\n".join(acceptance).strip()

    for number, raw in enumerate(text.splitlines(), 1):
        if raw.startswith("## "):
            close()
            title = raw[3:].strip()
            current = Item(index=len(items), ref=f"#{len(items) + 1}", title=title, line=number)
            items.append(current)
            description, acceptance, target = [], [], "description"
            if not title:
                issues.append(
                    Issue("error", f"Zeile {number}: Überschrift ohne Titel.", None, number)
                )
            continue
        if current is None:
            if raw.strip() and not raw.startswith("#"):
                issues.append(
                    Issue(
                        "warning",
                        f"Zeile {number}: Text vor der ersten Aufgabe wird ignoriert (jede "
                        "Aufgabe beginnt mit '## Titel').",
                        None,
                        number,
                    )
                )
            continue
        match = _LINE_FIELD.match(raw)
        name = match.group(1).strip().lower() if match else ""
        value = match.group(2).strip() if match else ""
        if name in _FIELD["ref"]:
            current.ref = value
        elif name in _FIELD["priority"]:
            if value.isdigit():
                current.priority = int(value)
            else:
                issues.append(
                    Issue(
                        "error",
                        f"{_where(current)}: Priorität '{value}' ist keine ganze Zahl (Beispiel: "
                        "'Priorität: 10'; kleinere Zahlen laufen zuerst).",
                        current.index,
                        number,
                    )
                )
        elif name in _FIELD["depends"]:
            current.depends_on = [d.strip() for d in value.split(",") if d.strip()]
        elif name in _FIELD["acceptance"]:
            target = "acceptance"
            if value:
                acceptance.append(value)
        elif name in _FIELD["description"]:
            target = "description"
            if value:
                description.append(value)
        else:
            (acceptance if target == "acceptance" else description).append(raw)
    close()
    if not items and not issues:
        issues.append(
            Issue(
                "error",
                "Keine Aufgabe gefunden. Jede Aufgabe beginnt mit einer Zeile '## Titel' "
                "(siehe Vorlage).",
            )
        )
    return items, issues


def parse_json(text: str) -> tuple[list[Item], list[Issue]]:
    try:
        raw = json.loads(text)
    except json.JSONDecodeError as exc:
        return [], [
            Issue(
                "error",
                f"Kein gültiges JSON: {exc.msg} (Zeile {exc.lineno}, Spalte {exc.colno}).",
                None,
                exc.lineno,
            )
        ]
    if isinstance(raw, dict):
        unknown = sorted(set(raw) - {"tasks"})
        if "tasks" not in raw:
            return [], [
                Issue("error", 'Erwartet wird eine Liste oder ein Objekt {"tasks": [...]}.')
            ]
        if unknown:
            return [], [
                Issue(
                    "error",
                    f"Unbekannte Schlüssel auf oberster Ebene: {', '.join(unknown)}. Erlaubt "
                    "ist nur 'tasks'.",
                )
            ]
        raw = raw["tasks"]
    if not isinstance(raw, list):
        return [], [Issue("error", 'Erwartet wird eine Liste oder ein Objekt {"tasks": [...]}.')]
    items: list[Item] = []
    issues: list[Issue] = []
    for index, entry in enumerate(raw):
        label = f"Aufgabe {index + 1}"
        if not isinstance(entry, dict):
            issues.append(Issue("error", f"{label}: muss ein Objekt {{...}} sein.", index))
            continue
        unknown = sorted(set(entry) - set(ALLOWED_KEYS))
        if unknown:
            issues.append(
                Issue(
                    "error",
                    f"{label}: unbekannte Schlüssel {', '.join(repr(k) for k in unknown)}. "
                    f"Erlaubt sind: {', '.join(ALLOWED_KEYS)}.",
                    index,
                )
            )
        title = entry.get("title")
        if not isinstance(title, str):
            issues.append(Issue("error", f"{label}: 'title' (Text) fehlt.", index))
            title = ""
        item = Item(index=index, ref=f"#{index + 1}", title=title)
        for key in ("description", "acceptance"):
            value = entry.get(key, "")
            if isinstance(value, list) and all(isinstance(v, str) for v in value):
                value = "\n".join(f"- {v}" for v in value)
            if not isinstance(value, str):
                issues.append(Issue("error", f"{label}: '{key}' muss Text sein.", index))
                value = ""
            setattr(item, key, value)
        if "ref" in entry:
            if isinstance(entry["ref"], str | int):
                item.ref = str(entry["ref"])
            else:
                issues.append(Issue("error", f"{label}: 'ref' muss Text sein.", index))
        priority = entry.get("priority", 100)
        if isinstance(priority, bool) or not isinstance(priority, int):
            issues.append(
                Issue("error", f"{label}: 'priority' muss eine ganze Zahl sein (z. B. 10).", index)
            )
        else:
            item.priority = priority
        deps = entry.get("depends_on", [])
        if isinstance(deps, str):
            deps = [d.strip() for d in deps.split(",") if d.strip()]
        if not isinstance(deps, list) or not all(isinstance(d, str | int) for d in deps):
            issues.append(
                Issue("error", f"{label}: 'depends_on' muss eine Liste von Kennungen sein.", index)
            )
            deps = []
        item.depends_on = [str(d) for d in deps]
        items.append(item)
    if not raw:
        issues.append(Issue("error", "Die Liste enthält keine Aufgabe."))
    return items, issues


def _norm(title: str) -> str:
    return re.sub(r"\s+", " ", title.strip().lower())


def _next_keys(existing: Sequence[Task], count: int) -> list[str]:
    taken = {t.key for t in existing}
    number = len(existing)
    keys = []
    for _ in range(count):
        number += 1
        while f"T{number}" in taken:
            number += 1
        taken.add(f"T{number}")
        keys.append(f"T{number}")
    return keys


def preview(items: list[Item], issues: list[Issue], existing: Sequence[Task]) -> dict[str, Any]:
    """Validate references and describe what an import would create."""
    issues = list(issues)
    if len(items) > MAX_TASKS:
        issues.append(Issue("error", f"Zu viele Aufgaben ({len(items)}; höchstens {MAX_TASKS})."))
    by_title = {_norm(t.title): t for t in existing if t.status is not TaskStatus.CANCELLED}
    keys = {t.key.upper(): t for t in existing}
    refs: dict[str, Item] = {}
    for item in items:
        if not item.title.strip():
            issues.append(
                Issue("error", f"Aufgabe {item.index + 1}: Titel fehlt.", item.index, item.line)
            )
        elif len(item.title) > MAX_TITLE:
            issues.append(
                Issue(
                    "error",
                    f"{_where(item)}: Titel länger als {MAX_TITLE} Zeichen.",
                    item.index,
                    item.line,
                )
            )
        if len(item.description) > MAX_TEXT or len(item.acceptance) > MAX_TEXT:
            issues.append(Issue("error", f"{_where(item)}: Text zu lang.", item.index, item.line))
        if not 0 <= item.priority <= 10_000:
            issues.append(
                Issue(
                    "error",
                    f"{_where(item)}: Priorität muss zwischen 0 und 10000 liegen.",
                    item.index,
                )
            )
        if not item.ref.startswith("#") and not _REF.fullmatch(item.ref):
            issues.append(
                Issue(
                    "error",
                    f"{_where(item)}: Kennung '{item.ref}' ist ungültig "
                    "(Buchstaben, Ziffern, - _ .).",
                    item.index,
                )
            )
        key = item.ref.lower()
        if key in refs:
            issues.append(
                Issue(
                    "error",
                    f"{_where(item)}: Kennung '{item.ref}' kommt doppelt vor.",
                    item.index,
                    item.line,
                )
            )
        refs[key] = item
    seen_titles: dict[str, int] = {}
    duplicates: dict[int, str] = {}
    for item in items:
        norm = _norm(item.title)
        if norm in by_title:
            duplicates[item.index] = by_title[norm].key
            issues.append(
                Issue(
                    "warning",
                    f"{_where(item)}: gibt es schon als {by_title[norm].key} – wird übersprungen.",
                    item.index,
                )
            )
        elif norm in seen_titles:
            duplicates[item.index] = f"Aufgabe {seen_titles[norm] + 1}"
            issues.append(
                Issue(
                    "warning",
                    f"{_where(item)}: doppelter Titel in der Datei – wird übersprungen.",
                    item.index,
                )
            )
        else:
            seen_titles[norm] = item.index
    # Quality hints without a model call (too large, vague, near-duplicates).
    quality: dict[int, list[dict[str, str]]] = {}
    similar = near_duplicates(
        [(str(i.index), i.title) for i in items if i.index not in duplicates],
        [(t.key, t.title) for t in existing if t.status is not TaskStatus.CANCELLED],
    )
    labels = {str(i.index): f"Aufgabe {i.index + 1}" for i in items}
    for item in items:
        if item.index in duplicates:
            continue
        found = check_task(
            item.title,
            item.description,
            item.acceptance,
            size=item.size,
            relevant_files=item.relevant_files,
        )
        if str(item.index) in similar:
            found.append(duplicate_issue([labels.get(s, s) for s in similar[str(item.index)]]))
        quality[item.index] = [
            {"code": q.code, "level": q.level, "message": q.message} for q in found
        ]
        for q in found:
            issues.append(Issue("warning", f"{_where(item)}: {q.message}", item.index))
    created = [i for i in items if i.index not in duplicates]
    new_keys = dict(
        zip([i.index for i in created], _next_keys(existing, len(created)), strict=True)
    )
    # A new task can also be named by the key it will get (T1 in an empty project). These
    # keys never collide with existing ones, and an explicit Ref of the same name wins.
    for index, new_key in new_keys.items():
        refs.setdefault(new_key.lower(), items[index])
    status = {t.key: t.status for t in existing}
    rows = []
    for item in items:
        deps: list[dict[str, str]] = []
        for dep in item.depends_on:
            local = refs.get(dep.lower())
            if local is not None:
                if local.index == item.index:
                    issues.append(
                        Issue(
                            "error",
                            f"{_where(item)}: hängt von sich selbst ab.",
                            item.index,
                            item.line,
                        )
                    )
                    continue
                if local.index in duplicates:
                    target_key = duplicates[local.index]
                    if target_key in keys or target_key.upper() in keys:
                        deps.append({"ref": dep, "kind": "task", "key": target_key})
                    continue
                deps.append(
                    {
                        "ref": dep,
                        "kind": "ref",
                        "index": str(local.index),
                        "key": new_keys.get(local.index, "?"),
                    }
                )
            elif dep.upper() in keys:
                deps.append({"ref": dep, "kind": "task", "key": keys[dep.upper()].key})
            else:
                known = ", ".join(sorted(refs_for_message(items))) or "keine"
                issues.append(
                    Issue(
                        "error",
                        f"{_where(item)}: Abhängigkeit '{dep}' ist weder eine Kennung in dieser "
                        f"Datei ({known}) noch eine vorhandene Aufgabe.",
                        item.index,
                    )
                )
        waiting = [
            d["key"]
            for d in deps
            if d["kind"] == "ref" or status.get(d["key"]) not in DONE_TASK_STATUSES
        ]
        rows.append(
            {
                "index": item.index,
                "ref": item.ref,
                "title": item.title,
                "priority": item.priority,
                "description": item.description,
                "acceptance": item.acceptance,
                "key": new_keys.get(item.index),
                "duplicate_of": duplicates.get(item.index),
                "quality": quality.get(item.index, []),
                "depends_on": deps,
                "state": (
                    "übersprungen (Dublette)"
                    if item.index in duplicates
                    else ("wartet auf " + ", ".join(waiting) if waiting else "bereit")
                ),
            }
        )
    cycle = _cycle(rows)
    if cycle:
        issues.append(Issue("error", "Zyklische Abhängigkeit: " + " → ".join(cycle) + "."))
    errors = [i for i in issues if i.level == "error"]
    return {
        "tasks": rows,
        "issues": [i.to_json() for i in issues],
        "can_import": not errors and bool(created),
        "create_count": len(created),
        "skip_count": len(duplicates),
    }


def refs_for_message(items: Sequence[Item]) -> list[str]:
    return [i.ref for i in items if not i.ref.startswith("#")]


def _cycle(rows: list[dict[str, Any]]) -> list[str] | None:
    graph = {
        str(r["index"]): [d["index"] for d in r["depends_on"] if d["kind"] == "ref"] for r in rows
    }
    names = {str(r["index"]): r["ref"] for r in rows}
    state: dict[str, int] = {}
    stack: list[str] = []

    def visit(node: str) -> list[str] | None:
        state[node] = 1
        stack.append(node)
        for nxt in graph.get(node, []):
            if state.get(nxt) == 1:
                return [names[n] for n in stack[stack.index(nxt) :]] + [names[nxt]]
            if state.get(nxt, 0) == 0 and (found := visit(nxt)):
                return found
        stack.pop()
        state[node] = 2
        return None

    for node in graph:
        if state.get(node, 0) == 0 and (found := visit(node)):
            return found
    return None


def bulk_items(result: dict[str, Any]) -> list[dict[str, Any]]:
    """The non-duplicate rows of a preview in the form ``EngineStore.create_tasks_bulk`` takes."""
    rows = [r for r in result["tasks"] if not r["duplicate_of"]]
    position = {r["index"]: n for n, r in enumerate(rows)}
    items = []
    for row in rows:
        deps = []
        for dep in row["depends_on"]:
            if dep["kind"] == "ref":
                deps.append(("ref", position[int(dep["index"])]))
            else:
                deps.append(("task", dep["key"]))
        items.append(
            {
                "title": row["title"],
                "description": row["description"],
                "acceptance": row["acceptance"],
                "priority": row["priority"],
                "depends_on": deps,
            }
        )
    return items


def parse(fmt: str, text: str) -> tuple[list[Item], list[Issue]]:
    if fmt == "json":
        return parse_json(text)
    return parse_markdown(text)


def items_from_plan(plan: dict[str, Any]) -> tuple[list[Item], list[Issue]]:
    items = []
    issues: list[Issue] = []
    for index, task in enumerate(plan.get("tasks") or []):
        if not isinstance(task, dict):
            issues.append(Issue("error", f"Planaufgabe {index + 1} ist ungültig.", index))
            continue
        description = str(task.get("description") or "")
        files = [str(f) for f in task.get("relevant_files") or [] if str(f).strip()]
        if files:
            description += "\n\nRelevante Dateien: " + ", ".join(files[:20])
        if task.get("size") in ("S", "M", "L"):
            # Kept in the task so the check before a run sees the planner's estimate too.
            description += f"\nGeschätzte Größe: {task['size']}"
        try:
            priority = int(task.get("priority", (index + 1) * 10))
        except (TypeError, ValueError):
            priority = (index + 1) * 10
        items.append(
            Item(
                index=index,
                ref=str(task.get("ref") or f"#{index + 1}"),
                title=str(task.get("title") or ""),
                description=description.strip(),
                acceptance=str(task.get("acceptance") or ""),
                priority=priority,
                depends_on=[str(d) for d in task.get("depends_on") or []],
                size=str(task.get("size")) if task.get("size") in ("S", "M", "L") else None,
                relevant_files=len(files),
            )
        )
    return items, issues


TEMPLATE_MARKDOWN = """# AIDO-Aufgabenliste (Vorlage)
#
# Jede Aufgabe beginnt mit "## Titel". Felder (alle optional außer dem Titel):
#   Ref:          kurze eigene Kennung, auf die sich andere Aufgaben beziehen
#   Priorität:    ganze Zahl, kleinere Zahlen laufen zuerst (z. B. 10, 20, 30)
#   Abhängig von: Kennungen aus dieser Datei oder vorhandene Aufgaben (T3), mit Komma getrennt
#   Akzeptanz:    ab hier folgen die prüfbaren Abnahmekriterien
# Alles andere unter dem Titel ist die Beschreibung.
# Zeilen, die mit "#" beginnen und vor der ersten Aufgabe stehen, werden ignoriert.

## Datenmodell für Kontakte
Ref: modell
Priorität: 10
Lege in `kontakte/modell.py` eine Klasse `Kontakt` mit Name, E-Mail und Telefon an.
Ungültige E-Mail-Adressen werden mit `ValueError` abgelehnt.
Akzeptanz:
- `Kontakt("Ada", "ada@example.org", "123")` funktioniert
- `Kontakt("Ada", "keine-mail", "")` wirft `ValueError`
- Unit-Tests decken beide Fälle ab

## Kontakte als CSV speichern und laden
Ref: speichern
Priorität: 20
Abhängig von: modell
Funktionen `speichern(pfad, kontakte)` und `laden(pfad)` in `kontakte/speicher.py`.
Akzeptanz:
- Speichern und Laden ergibt dieselben Kontakte
- Eine fehlende Datei liefert eine leere Liste
- Unit-Tests vorhanden

## Kommandozeile zum Auflisten
Ref: cli
Priorität: 30
Abhängig von: speichern
`python -m kontakte liste <datei>` gibt alle Kontakte alphabetisch sortiert aus.
Akzeptanz:
- Ausgabe ist nach Namen sortiert
- Leere Datei: Ausgabe "Keine Kontakte"
- Unit-Tests vorhanden
"""

TEMPLATE_JSON = json.dumps(
    {
        "tasks": [
            {
                "ref": "modell",
                "title": "Datenmodell für Kontakte",
                "description": "Lege in `kontakte/modell.py` eine Klasse `Kontakt` mit Name, "
                "E-Mail und Telefon an. Ungültige E-Mail-Adressen werden mit `ValueError` "
                "abgelehnt.",
                "acceptance": [
                    '`Kontakt("Ada", "ada@example.org", "123")` funktioniert',
                    '`Kontakt("Ada", "keine-mail", "")` wirft `ValueError`',
                    "Unit-Tests decken beide Fälle ab",
                ],
                "priority": 10,
                "depends_on": [],
            },
            {
                "ref": "speichern",
                "title": "Kontakte als CSV speichern und laden",
                "description": "Funktionen `speichern(pfad, kontakte)` und `laden(pfad)` in "
                "`kontakte/speicher.py`.",
                "acceptance": [
                    "Speichern und Laden ergibt dieselben Kontakte",
                    "Eine fehlende Datei liefert eine leere Liste",
                    "Unit-Tests vorhanden",
                ],
                "priority": 20,
                "depends_on": ["modell"],
            },
            {
                "ref": "cli",
                "title": "Kommandozeile zum Auflisten",
                "description": "`python -m kontakte liste <datei>` gibt alle Kontakte "
                "alphabetisch sortiert aus.",
                "acceptance": [
                    "Ausgabe ist nach Namen sortiert",
                    'Leere Datei: Ausgabe "Keine Kontakte"',
                    "Unit-Tests vorhanden",
                ],
                "priority": 30,
                "depends_on": ["speichern"],
            },
        ]
    },
    ensure_ascii=False,
    indent=2,
)

TEMPLATE_REQUIREMENTS = """# Vorhaben für die AIDO-Planung (Vorlage)

Beschreiben Sie in normalen Worten, was entstehen soll. Je konkreter Verhalten,
Eingaben und Ausgaben beschrieben sind, desto weniger Korrekturrunden braucht es.

## Ziel
Eine kleine Kontaktverwaltung für die Kommandozeile.

## Funktionen
- Kontakte mit Name, E-Mail und Telefon anlegen; ungültige E-Mails ablehnen
- Kontakte in einer CSV-Datei speichern und wieder laden
- Alle Kontakte alphabetisch auflisten

## Rahmenbedingungen
- Python 3.13, nur Standardbibliothek
- Jede Funktion mit Unit-Tests (python -m unittest)

## Nicht gewünscht
- Keine grafische Oberfläche, keine Datenbank
"""

TEMPLATES = {
    "aufgaben-vorlage.md": ("text/markdown; charset=utf-8", TEMPLATE_MARKDOWN),
    "aufgaben-vorlage.json": ("application/json; charset=utf-8", TEMPLATE_JSON),
    "vorhaben-vorlage.md": ("text/markdown; charset=utf-8", TEMPLATE_REQUIREMENTS),
}
