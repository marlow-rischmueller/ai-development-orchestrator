"""What a reviewer gets to see, and an honest record of it.

Before phase 5 the reviewer received at most 60 000 characters per changed file
and the first 150 000 of the diff; the prompt still said "full content". Large
files (``scheduler.py``) were silently cut, and the end of a big diff was
missing without the review saying so.

Now the material is built from the change itself:

* **Every change, always**: the diff of each changed file is mandatory. If the
  diffs together exceed the budget, the material is *incomplete* and AIDO does
  not ask for an approval at all (the gate needs complete coverage).
* **Context where it matters** (for reviewers that cannot open files): small
  files in full; for large files the import block, the whole enclosing
  function/class of every changed line (Python via ``ast``, other files by
  line window), functions of the same file the changed code refers to, and an
  outline of the whole file. Every excerpt carries line numbers and the gaps
  are stated.
* **Coverage record**: which files were shown fully, as excerpts (with ranges)
  or only as diff. It is stored with the review and shown in the GUI.
* **Reload**: the reviewer states ``context_complete`` and may name missing
  parts (``path:120-180`` or ``path:function``); AIDO resolves them once and
  repeats the review with that context. An approval without complete context
  never passes the gate.
"""

from __future__ import annotations

import ast
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol

from aido.git.repo import GitError

DIFF_BUDGET = 240_000  # characters of diff (all changes, mandatory)
CONTEXT_BUDGET = 160_000  # characters of file content/excerpts for reviewers without file access
FULL_FILE_LIMIT = 40_000  # files up to this size are shown in full when the budget allows
WINDOW = 25  # lines around a change in files without a parser
MAX_FUNCTION_LINES = 400  # an enclosing function larger than this is shown around the change
MAX_RELOAD_ITEMS = 8
MAX_RELOAD_LINES = 400
RELOAD_BUDGET = 60_000
# Binary changes of these types are listed but cannot hide program code the reviewer misses;
# any other binary change makes the review incomplete.
MEDIA_EXTENSIONS = frozenset(
    {
        ".png",
        ".jpg",
        ".jpeg",
        ".gif",
        ".webp",
        ".ico",
        ".bmp",
        ".pdf",
        ".woff",
        ".woff2",
        ".ttf",
        ".otf",
        ".mp3",
        ".mp4",
        ".wav",
        ".ogg",
    }
)

_HUNK = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")


class _Repo(Protocol):
    def run(self, *args: str, check: bool = True) -> Any: ...

    def show_file(self, sha: str, path: str, max_bytes: int = 60_000) -> str | None: ...


@dataclass
class FileChange:
    path: str
    old_path: str | None = None
    status: str = "modified"  # added, modified, deleted, renamed, binary
    diff: str = ""
    added: int = 0
    removed: int = 0
    new_ranges: list[tuple[int, int]] = field(default_factory=list)  # changed lines, new file


@dataclass
class FileMaterial:
    path: str
    mode: str  # full | excerpt | diff-only | deleted | binary
    size: int = 0
    lines: int = 0
    ranges: list[tuple[int, int]] = field(default_factory=list)
    text: str = ""
    outline: str = ""
    reason: str = ""


@dataclass
class ReviewMaterial:
    changes: list[FileChange]
    files: list[FileMaterial]
    diff_complete: bool
    omitted_diffs: list[str]
    inline: bool  # contents are part of the prompt (reviewer cannot open files)
    diff_chars: int = 0
    context_chars: int = 0
    # Changed files whose content no reviewer can check (non-media binaries, unreadable).
    unreviewable: list[str] = field(default_factory=list)

    @property
    def complete(self) -> bool:
        return self.diff_complete and not self.unreviewable

    def coverage(self) -> dict[str, Any]:
        return {
            "complete": self.complete,
            "inline": self.inline,
            "diff_chars": self.diff_chars,
            "context_chars": self.context_chars,
            "omitted_diffs": self.omitted_diffs,
            "unreviewable": self.unreviewable,
            "files": [
                {
                    "path": f.path,
                    "mode": f.mode,
                    "size": f.size,
                    "lines": f.lines,
                    "ranges": [list(r) for r in f.ranges],
                    "reason": f.reason,
                }
                for f in self.files
            ],
        }

    def manifest(self) -> str:
        """One line per file: what the reviewer has in front of it."""
        out = []
        for f in self.files:
            if f.mode == "full":
                what = "vollständiger Inhalt"
            elif f.mode == "excerpt":
                what = "Ausschnitte, Zeilen " + ", ".join(f"{a}-{b}" for a, b in f.ranges)
            elif f.mode == "deleted":
                what = "gelöscht (nur Diff)"
            elif f.mode == "binary":
                what = "Binärdatei"
            elif f.mode == "unreadable":
                what = "NICHT lesbar"
            else:
                what = "nur Diff"
            size = f" ({f.size // 1024} KB, {f.lines} Zeilen)" if f.size else ""
            reason = f" - {f.reason}" if f.reason else ""
            out.append(f"- {f.path}{size}: {what}{reason}")
        for path in self.omitted_diffs:
            out.append(f"- {path}: Diff NICHT enthalten (Grenze überschritten)")
        return "\n".join(out)


# --- diff parsing ------------------------------------------------------------------------


def parse_diff(text: str) -> list[FileChange]:
    """Split ``git diff -M`` output per file and collect changed line ranges (new side)."""
    changes: list[FileChange] = []
    current: FileChange | None = None
    lines: list[str] = []
    new_line = 0

    def close() -> None:
        if current is not None:
            current.diff = "".join(lines)
            changes.append(current)

    for line in text.splitlines(keepends=True):
        if line.startswith("diff --git "):
            close()
            lines = []
            match = re.match(r'diff --git "?a/(.+?)"? "?b/(.+?)"?\s*$', line)
            path = match.group(2) if match else line.split()[-1][2:]
            current = FileChange(path=path)
        if current is None:
            continue
        lines.append(line)
        if line.startswith("new file mode"):
            current.status = "added"
        elif line.startswith("deleted file mode"):
            current.status = "deleted"
        elif line.startswith("rename from "):
            current.status = "renamed"
            current.old_path = line[12:].strip()
        elif line.startswith("rename to "):
            current.path = line[10:].strip()
        elif line.startswith("Binary files "):
            current.status = "binary"
        elif line.startswith("@@"):
            hunk = _HUNK.match(line)
            if hunk:
                new_line = int(hunk.group(3))
        elif line.startswith("+") and not line.startswith("+++"):
            current.added += 1
            _add_line(current.new_ranges, new_line)
            new_line += 1
        elif line.startswith("-") and not line.startswith("---"):
            current.removed += 1
            # A removal touches the new file between new_line - 1 and new_line.
            _add_line(current.new_ranges, max(new_line - 1, 1))
        elif line.startswith(" "):
            new_line += 1
    close()
    return changes


def _add_line(ranges: list[tuple[int, int]], line: int) -> None:
    if ranges and ranges[-1][1] >= line - 1:
        start, end = ranges[-1]
        ranges[-1] = (start, max(end, line))
    else:
        ranges.append((line, line))


def merge(ranges: list[tuple[int, int]], gap: int = 3) -> list[tuple[int, int]]:
    out: list[tuple[int, int]] = []
    for start, end in sorted(ranges):
        if out and start <= out[-1][1] + gap:
            out[-1] = (out[-1][0], max(out[-1][1], end))
        else:
            out.append((start, end))
    return out


# --- context selection -------------------------------------------------------------------


@dataclass(frozen=True)
class _Def:
    name: str
    qualname: str
    start: int
    end: int
    kind: str  # def | class


def _python_defs(text: str) -> list[_Def] | None:
    try:
        tree = ast.parse(text)
    except (SyntaxError, ValueError):
        return None
    found: list[_Def] = []

    def visit(node: ast.AST, prefix: str) -> None:
        for child in ast.iter_child_nodes(node):
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                start = min([d.lineno for d in child.decorator_list] + [child.lineno])
                end = child.end_lineno or child.lineno
                kind = "class" if isinstance(child, ast.ClassDef) else "def"
                found.append(_Def(child.name, prefix + child.name, start, end, kind))
                visit(child, prefix + child.name + ".")

    visit(tree, "")
    return found


def _names_used(text_lines: list[str], start: int, end: int) -> set[str]:
    snippet = "\n".join(text_lines[start - 1 : end])
    return set(re.findall(r"[A-Za-z_][A-Za-z0-9_]*", snippet))


def _header_end(defs: list[_Def] | None, total: int) -> int:
    if defs:
        first = min(d.start for d in defs)
        return max(0, min(first - 1, 80))
    return min(20, total)


def select_ranges(
    text: str, changed: list[tuple[int, int]], path: str
) -> tuple[list[tuple[int, int]], list[tuple[int, int]], str]:
    """(primary ranges, referenced ranges, outline) for an excerpt of a large file."""
    lines = text.splitlines()
    total = len(lines)
    defs = _python_defs(text) if path.endswith(".py") else None
    primary: list[tuple[int, int]] = []
    header = _header_end(defs, total)
    if header:
        primary.append((1, header))
    chosen: list[_Def] = []
    for start, end in changed:
        start, end = max(1, min(start, total)), max(1, min(end, total))
        enclosing = (
            [d for d in defs if d.start <= start and end <= d.end and d.kind == "def"]
            if defs
            else []
        )
        if enclosing:
            inner = max(enclosing, key=lambda d: d.start)
            if inner.end - inner.start <= MAX_FUNCTION_LINES:
                primary.append((inner.start, inner.end))
                chosen.append(inner)
                continue
            primary.append((inner.start, min(inner.start + 3, inner.end)))
        primary.append((max(1, start - WINDOW), min(total, end + WINDOW)))
    referenced: list[tuple[int, int]] = []
    if defs and chosen:
        used: set[str] = set()
        for d in chosen:
            used |= _names_used(lines, d.start, d.end)
        taken = {(d.start, d.end) for d in chosen}
        for d in defs:
            if (
                d.kind == "def"
                and d.name in used
                and (d.start, d.end) not in taken
                and d.end - d.start <= MAX_FUNCTION_LINES
            ):
                referenced.append((d.start, d.end))
    outline = ""
    if defs:
        outline = "\n".join(
            f"{d.start:>6}: {'class' if d.kind == 'class' else 'def'} {d.qualname}"
            for d in defs[:400]
        )
    return merge(primary), merge(referenced), outline


def render_ranges(text: str, ranges: list[tuple[int, int]]) -> str:
    lines = text.splitlines()
    width = len(str(len(lines)))
    out: list[str] = []
    previous = 0
    for start, end in ranges:
        if start > previous + 1:
            out.append(f"{'':>{width}}  … (Zeilen {previous + 1}-{start - 1} nicht gezeigt)")
        for number in range(start, min(end, len(lines)) + 1):
            out.append(f"{number:>{width}}| {lines[number - 1]}")
        previous = end
    if previous < len(lines):
        out.append(f"{'':>{width}}  … (Zeilen {previous + 1}-{len(lines)} nicht gezeigt)")
    return "\n".join(out)


def _size(ranges: list[tuple[int, int]], lines: list[str]) -> int:
    return sum(len(line) + 8 for a, b in ranges for line in lines[a - 1 : b])


def changed_files(repo: _Repo, base: str, sha: str) -> list[tuple[str, str, str | None]]:
    """(status letter, path, old path) per changed file, from NUL-separated Git output.

    ``-z`` gives the paths verbatim (no C-style quoting of non-ASCII or special characters).
    """
    raw = repo.run("diff", "--name-status", "-z", "-M", f"{base}..{sha}", "--").stdout
    parts = raw.split("\0")
    entries: list[tuple[str, str, str | None]] = []
    index = 0
    while index < len(parts) and parts[index]:
        status = parts[index][:1]
        if status in ("R", "C"):
            entries.append((status, parts[index + 2], parts[index + 1]))
            index += 3
        else:
            entries.append((status, parts[index + 1], None))
            index += 2
    return entries


def _file_change(
    repo: _Repo, base: str, sha: str, status: str, path: str, old: str | None
) -> FileChange:
    # ":(literal)": a file named "[0].py" must not also match "0.py" as a glob.
    paths = [f":(literal){p}" for p in ([old, path] if old else [path])]
    text = repo.run(
        "diff", "--no-color", "--no-ext-diff", "-M", f"{base}..{sha}", "--", *paths
    ).stdout
    parsed = parse_diff(text)
    if len(parsed) != 1:
        # Exactly one file was asked for; anything else is not trusted as its diff.
        raise GitError(f"unexpected diff for {path!r}: {len(parsed)} file sections")
    change = parsed[0]
    change.path, change.old_path = path, old
    binary_patch = re.search(r"^GIT binary patch$", text, re.MULTILINE)
    if change.status != "binary" and not binary_patch:
        change.status = {"A": "added", "D": "deleted", "R": "renamed", "C": "renamed"}.get(
            status, "modified"
        )
    else:
        change.status = "binary"
    return change


def build_material(
    repo: _Repo,
    base: str,
    sha: str,
    *,
    inline: bool,
    diff_budget: int = DIFF_BUDGET,
    context_budget: int = CONTEXT_BUDGET,
    full_file_limit: int = FULL_FILE_LIMIT,
) -> ReviewMaterial:
    changes = [_file_change(repo, base, sha, *entry) for entry in changed_files(repo, base, sha)]
    # Mandatory: every file's diff. Smallest first, so one huge file cannot crowd out others.
    used = 0
    omitted: list[str] = []
    shown_diff: set[str] = set()
    for change in sorted(changes, key=lambda c: len(c.diff)):
        if used + len(change.diff) <= diff_budget:
            used += len(change.diff)
            shown_diff.add(change.path)
        else:
            omitted.append(change.path)
    files: list[FileMaterial] = []
    unreviewable: list[str] = []
    context_used = 0
    for change in changes:
        if change.status == "deleted":
            files.append(FileMaterial(change.path, "deleted"))
            continue
        if change.status == "binary":
            media = Path(change.path).suffix.lower() in MEDIA_EXTENSIONS
            files.append(
                FileMaterial(
                    change.path,
                    "binary",
                    reason="Mediendatei, Inhalt nicht prüfbar"
                    if media
                    else "Binärinhalt - nicht prüfbar",
                )
            )
            if not media:
                unreviewable.append(change.path)
            continue
        text = repo.show_file(sha, change.path, max_bytes=10_000_000)
        if text is None:
            files.append(FileMaterial(change.path, "unreadable", reason="Inhalt nicht lesbar"))
            unreviewable.append(change.path)
            continue
        size, total = len(text), len(text.splitlines())
        material = FileMaterial(change.path, "diff-only", size, total)
        if not inline:
            material.reason = "Reviewer liest die Datei selbst"
            files.append(material)
            continue
        if size <= full_file_limit and context_used + size <= context_budget:
            material.mode, material.text, material.ranges = "full", text, [(1, total)]
            context_used += size
            files.append(material)
            continue
        lines = text.splitlines()
        primary, referenced, outline = select_ranges(text, change.new_ranges, change.path)
        ranges = list(primary)
        cost = _size(primary, lines)
        if context_used + cost > context_budget:
            material.reason = "Kontextbudget erschöpft; Änderungen nur im Diff"
            material.outline = outline
            files.append(material)
            continue
        extra = [r for r in referenced if r not in primary]
        added_refs = 0
        for item in extra:
            more = _size([item], lines)
            if context_used + cost + more > context_budget:
                break
            ranges.append(item)
            cost += more
            added_refs += 1
        material.mode = "excerpt"
        material.ranges = merge(ranges)
        material.text = render_ranges(text, material.ranges)
        material.outline = outline
        material.reason = "große Datei: umgebende Funktionen der Änderungen" + (
            f", {added_refs} referenzierte Funktion(en)" if added_refs else ""
        )
        context_used += cost
        files.append(material)
    for change in changes:
        if change.path not in shown_diff:
            change.diff = ""
    return ReviewMaterial(
        changes=changes,
        files=files,
        diff_complete=not omitted,
        omitted_diffs=sorted(omitted),
        inline=inline,
        diff_chars=used,
        context_chars=context_used,
        unreviewable=sorted(unreviewable),
    )


# --- reload of context the reviewer asked for ---------------------------------------------


def resolve_reload(
    repo: _Repo, sha: str, requests: list[str]
) -> tuple[list[tuple[str, str]], list[str]]:
    """Resolve ``path:120-180`` / ``path:name`` requests; returns (sections, unresolved)."""
    sections: list[tuple[str, str]] = []
    unresolved: list[str] = []
    budget = RELOAD_BUDGET
    for item in requests[:MAX_RELOAD_ITEMS]:
        path, _, spec = item.strip().partition(":")
        path = path.strip().replace("\\", "/")
        if not path or ".." in path.split("/") or path.startswith("/"):
            unresolved.append(item)
            continue
        text = repo.show_file(sha, path, max_bytes=10_000_000)
        if text is None:
            unresolved.append(item)
            continue
        lines = text.splitlines()
        spec = spec.strip()
        match = re.fullmatch(r"(\d+)\s*-\s*(\d+)", spec)
        ranges: list[tuple[int, int]] = []
        if match:
            start, end = int(match.group(1)), int(match.group(2))
            if start <= end:
                ranges = [(max(1, start), min(len(lines), end, start + MAX_RELOAD_LINES))]
        elif spec:
            defs = _python_defs(text) if path.endswith(".py") else None
            for d in defs or []:
                if d.qualname == spec or d.name == spec:
                    ranges.append((d.start, min(d.end, d.start + MAX_RELOAD_LINES)))
        elif len(text) <= RELOAD_BUDGET:
            ranges = [(1, len(lines))]
        cost = _size(ranges, lines)
        if not ranges or cost > budget:
            unresolved.append(item)
            continue
        budget -= cost
        sections.append((f"{path} ({spec or 'ganze Datei'})", render_ranges(text, merge(ranges))))
    unresolved.extend(requests[MAX_RELOAD_ITEMS:])
    return sections, unresolved
