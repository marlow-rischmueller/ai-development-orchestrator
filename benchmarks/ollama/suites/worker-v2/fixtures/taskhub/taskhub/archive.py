"""Moving finished tasks out of the database into a JSON-lines archive."""

from __future__ import annotations

import json
from dataclasses import asdict
from pathlib import Path

from taskhub.models import Status
from taskhub.store import Store


def archive_done(store: Store, archive: Path) -> int:
    """Append every DONE task to ``archive`` and delete it from the store; returns the count."""
    done = [t for t in store.all() if t.status is Status.DONE]
    with archive.open("a", encoding="utf-8") as handle:
        for task in done:
            handle.write(json.dumps({**asdict(task), "status": task.status.value}) + "\n")
    for task in done:
        store.delete(task.id)
    return len(done)


def read_archive(archive: Path) -> list[dict[str, object]]:
    if not archive.exists():
        return []
    return [json.loads(line) for line in archive.read_text(encoding="utf-8").splitlines() if line]
