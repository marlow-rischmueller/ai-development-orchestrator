"""Storage of benchmark campaigns: external results folder, local spool, one-shot ledger.

The results folder is configuration (a local folder or a network share, never the Git
repository). Raw records are written exactly once: to a temporary name first and then
hard-linked into place, so an interruption leaves either nothing or the complete file and
an existing file is never overwritten. Only ``checkpoint``/``status``/``manifest`` files are
replaced (atomically) because they are derived state.

If the results folder fails while answers that were already produced are being saved, the
files go to a local spool outside the repository (``pending.jsonl`` lists them) and
``sync`` copies them later with SHA-256 checks. No model is ever called without a durable
claim in the ledger of the results folder.

Ledger: ``<root>/ledger/<model digest>/<task id>.json``. One file per model version and
task, created exclusively *before* the request is sent: a task is sent to the same model
version at most once - across profiles, campaigns, sessions and interruptions. A local
mirror of every claim is kept in the spool as additional protection.
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import os
import re
import secrets
import shutil
from pathlib import Path, PurePosixPath
from typing import Any

LOCAL_ONLY = frozenset({"runner.pid", "STOP"})
RECORD_NAMESPACES = ("campaigns", "evaluation-rounds", "private")
_PART = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._@+-]{0,120}$")
_DIGEST = re.compile(r"^[0-9a-f]{64}$")


class StorageUnavailable(RuntimeError):
    """The results folder cannot be read or written right now."""


class RecordExists(FileExistsError):
    """The target record already exists (never overwritten)."""


class AlreadyClaimed(RuntimeError):
    """The ledger already holds this model version + task: it is never sent again."""


def safe_rel(rel: str) -> PurePosixPath:
    """A relative POSIX path made of plain names only (no traversal, drive or odd character)."""
    path = PurePosixPath(rel)
    if path.is_absolute() or not path.parts or any(not _PART.match(p) for p in path.parts):
        raise ValueError(f"unsafe relative path: {rel!r}")
    return path


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _bytes(data: bytes | str) -> bytes:
    return data.encode("utf-8") if isinstance(data, str) else data


def write_new(path: Path, data: bytes | str) -> None:
    """Publish a complete file under a new name; an existing file is never overwritten."""
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        raise RecordExists(path)
    temp = path.with_name(f".{path.name}.{os.getpid()}.{secrets.token_hex(4)}.part")
    with temp.open("xb") as handle:
        handle.write(_bytes(data))
        handle.flush()
        os.fsync(handle.fileno())
    try:
        os.link(temp, path)  # fails if the target exists - no overwrite
    except FileExistsError as exc:
        raise RecordExists(path) from exc
    finally:
        temp.unlink()


def replace_atomic(path: Path, data: bytes | str) -> None:
    """Replace a derived state file in one step (readers see the old or the new content)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(f".{path.name}.{os.getpid()}.{secrets.token_hex(4)}.part")
    with temp.open("xb") as handle:
        handle.write(_bytes(data))
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(temp, path)


def dump(data: Any) -> str:
    return json.dumps(data, ensure_ascii=False, indent=2) + "\n"


class ResultStore:
    """One results folder plus its local spool; all paths below them are validated."""

    def __init__(self, root: Path, spool: Path) -> None:
        self.root = root
        self.spool = spool

    # --- health -------------------------------------------------------------------------

    def check_writable(self) -> None:
        """Write, read back and remove an own probe file; StorageUnavailable on any failure."""
        probe = self.root / f".write-probe-{os.getpid()}-{secrets.token_hex(6)}.tmp"
        payload = secrets.token_hex(16).encode()
        try:
            self.root.mkdir(parents=True, exist_ok=True)
            write_new(probe, payload)
            ok = probe.read_bytes() == payload
            probe.unlink()
        except OSError as exc:
            raise StorageUnavailable(f"results folder not writable: {exc}") from exc
        if not ok:
            raise StorageUnavailable("results folder returned different content")

    def free_bytes(self) -> int | None:
        try:
            return shutil.disk_usage(self.root).free
        except OSError:
            return None

    # --- raw records --------------------------------------------------------------------

    def path(self, rel: str) -> Path:
        return self.root.joinpath(*safe_rel(rel).parts)

    def put(self, rel: str, data: bytes | str) -> str:
        """Write a new raw file; 'primary' or 'spool' (results folder failed). Never overwrites."""
        parts = safe_rel(rel).parts
        try:
            write_new(self.root.joinpath(*parts), data)
            return "primary"
        except RecordExists:
            raise
        except OSError:
            pass
        raw = _bytes(data)
        write_new(self.spool.joinpath(*parts), raw)
        with (self.spool / "pending.jsonl").open("a", encoding="utf-8") as handle:
            handle.write(json.dumps({"rel": "/".join(parts), "sha256": sha256(raw)}) + "\n")
            handle.flush()
            os.fsync(handle.fileno())
        return "spool"

    def replace(self, rel: str, data: bytes | str) -> str:
        """Replace a derived state file; falls back to the spool copy if the folder fails."""
        parts = safe_rel(rel).parts
        try:
            replace_atomic(self.root.joinpath(*parts), data)
            return "primary"
        except OSError:
            # Derived state goes to its own spool area: it is never synced as a raw record.
            replace_atomic(self.spool.joinpath("derived", *parts), data)
            return "spool"

    def exists(self, rel: str) -> bool:
        parts = safe_rel(rel).parts
        return self.root.joinpath(*parts).exists() or self.spool.joinpath(*parts).exists()

    def read_text(self, rel: str) -> str | None:
        parts = safe_rel(rel).parts
        for base in (self.root, self.spool, self.spool / "derived"):
            target = base.joinpath(*parts)
            if target.is_file():
                return target.read_text(encoding="utf-8")
        return None

    def read_bytes(self, rel: str) -> bytes | None:
        """Exact bytes (results folder, then spool), e.g. for verified copies."""
        parts = safe_rel(rel).parts
        for base in (self.root, self.spool, self.spool / "derived"):
            target = base.joinpath(*parts)
            if target.is_file():
                return target.read_bytes()
        return None

    def read_json(self, rel: str) -> Any:
        text = self.read_text(rel)
        if text is None:
            return None
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            return {"_unreadable": rel}

    def list_dirs(self, rel: str) -> list[str]:
        parts = safe_rel(rel).parts
        names: set[str] = set()
        for base in (self.root, self.spool):
            folder = base.joinpath(*parts)
            if folder.is_dir():
                names.update(p.name for p in folder.iterdir() if p.is_dir())
        return sorted(names)

    # --- ledger -------------------------------------------------------------------------

    @staticmethod
    def _ledger_rel(digest: str, task_id: str) -> str:
        if not _DIGEST.match(digest):
            raise ValueError(f"not a full sha256 model digest: {digest!r}")
        return str(safe_rel(f"ledger/{digest}/{task_id}.json"))

    def claim_of(self, digest: str, task_id: str) -> dict[str, Any] | None:
        """The existing claim (results folder or local mirror) or None.

        Raises StorageUnavailable when the results folder cannot be checked: an unknown
        ledger state never allows a model call.
        """
        rel = self._ledger_rel(digest, task_id)
        parts = PurePosixPath(rel).parts
        try:
            primary = self.root.joinpath(*parts)
            if not self.root.is_dir():
                raise OSError(f"results folder missing: {self.root}")
            if primary.exists():
                return json.loads(primary.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise StorageUnavailable(f"ledger not readable: {exc}") from exc
        mirror = self.spool.joinpath(*parts)
        if mirror.exists():
            try:
                return json.loads(mirror.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                return {"mirror": "unreadable"}
        return None

    def claim(self, digest: str, task_id: str, record: dict[str, Any]) -> None:
        """Create the claim exclusively in the results folder, then mirror it locally."""
        if self.claim_of(digest, task_id) is not None:
            raise AlreadyClaimed(f"{task_id} already sent to model {digest[:12]}")
        parts = PurePosixPath(self._ledger_rel(digest, task_id)).parts
        text = dump(record)
        try:
            write_new(self.root.joinpath(*parts), text)
        except RecordExists as exc:
            raise AlreadyClaimed(f"{task_id} already sent to model {digest[:12]}") from exc
        except OSError as exc:
            raise StorageUnavailable(f"claim not written: {exc}") from exc
        # The authoritative claim exists; the local mirror is extra protection only.
        with contextlib.suppress(OSError):
            write_new(self.spool.joinpath(*parts), text)

    # --- spool --------------------------------------------------------------------------

    def pending(self) -> list[dict[str, str]]:
        """Indexed spool files plus raw records found by scanning (crash before indexing)."""
        index = self.spool / "pending.jsonl"
        entries: list[dict[str, str]] = []
        if index.is_file():
            for line in index.read_text(encoding="utf-8").splitlines():
                try:
                    entries.append(json.loads(line))
                except json.JSONDecodeError:
                    continue  # a cut-off last line; the scan below finds the file
        known = {e.get("rel") for e in entries}
        # Every file below these namespaces written by put() is an immutable record (campaign
        # files, evaluation rounds and their private mapping); the runner's own logs, pid and
        # stop files are local and never synced. Derived state that replace() spooled lives
        # under derived/ and is not a record; ledger/ in the spool is only the local mirror.
        for namespace in RECORD_NAMESPACES:
            folder = self.spool / namespace
            if not folder.is_dir():
                continue
            for path in sorted(folder.rglob("*")):
                name = path.name
                if (
                    not path.is_file()
                    or name.startswith(".")
                    or name in LOCAL_ONLY
                    or (name.startswith("runner") and name.endswith(".log"))
                ):
                    continue
                rel = path.relative_to(self.spool).as_posix()
                if rel not in known:
                    entries.append({"rel": rel, "sha256": sha256(path.read_bytes())})
        return entries

    def sync(self) -> dict[str, list[str]]:
        """Copy spooled raw files into the results folder, verified by SHA-256.

        A file that already exists there with different content is a conflict: both copies
        are kept and reported, nothing is overwritten or deleted.
        """
        report: dict[str, list[str]] = {"copied": [], "already": [], "conflict": [], "failed": []}
        done = self.spool / "synced.jsonl"
        for entry in self.pending():
            parts = safe_rel(entry["rel"]).parts
            source = self.spool.joinpath(*parts)
            target = self.root.joinpath(*parts)
            try:
                data = source.read_bytes()
                if sha256(data) != entry["sha256"]:
                    report["failed"].append(entry["rel"] + " (spool copy changed)")
                    continue
                if target.exists():
                    same = sha256(target.read_bytes()) == entry["sha256"]
                    report["already" if same else "conflict"].append(entry["rel"])
                    continue
                write_new(target, data)
                if sha256(target.read_bytes()) != entry["sha256"]:
                    report["failed"].append(entry["rel"] + " (verification failed)")
                    continue
                report["copied"].append(entry["rel"])
                with done.open("a", encoding="utf-8") as handle:
                    handle.write(json.dumps(entry) + "\n")
            except OSError as exc:
                report["failed"].append(f"{entry['rel']} ({exc})")
        return report
