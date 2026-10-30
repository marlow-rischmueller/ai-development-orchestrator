"""Moving finished tasks out of the database into a JSON-lines archive.

The move is resumable: if it is interrupted (crash, error), running it again finishes the
job without losing a task or archiving one twice. A line cut off by a crash is ignored when
reading and removed before new lines are appended.
"""

from __future__ import annotations

import json
import os
from dataclasses import asdict
from pathlib import Path

from taskhub.models import Status
from taskhub.store import NotFound, Store


def _complete_part(archive: Path) -> bytes:
    data = archive.read_bytes() if archive.exists() else b""
    end = data.rfind(b"\n")
    return data[: end + 1] if end >= 0 else b""


def _repair_tail(archive: Path) -> None:
    """Cut off an incomplete last line left by an interrupted write."""
    if not archive.exists():
        return
    complete = _complete_part(archive)
    if len(complete) != archive.stat().st_size:
        with archive.open("r+b") as handle:
            handle.truncate(len(complete))
            handle.flush()
            os.fsync(handle.fileno())


def archive_done(store: Store, archive: Path) -> int:
    """Move every DONE task to ``archive``; returns how many were removed from the store."""
    done = [t for t in store.all() if t.status is Status.DONE]
    _repair_tail(archive)
    archived = {str(r.get("id")) for r in read_archive(archive)}
    with archive.open("a", encoding="utf-8") as handle:
        for task in done:
            if task.id not in archived:
                handle.write(json.dumps({**asdict(task), "status": task.status.value}) + "\n")
        handle.flush()
        os.fsync(handle.fileno())
    removed = 0
    for task in done:
        try:
            store.delete(task.id)
        except NotFound:  # removed by an earlier, interrupted run
            continue
        removed += 1
    return removed


def read_archive(archive: Path) -> list[dict[str, object]]:
    """All complete records; a cut-off last line is ignored."""
    text = _complete_part(archive).decode("utf-8")
    return [json.loads(line) for line in text.splitlines() if line.strip()]
