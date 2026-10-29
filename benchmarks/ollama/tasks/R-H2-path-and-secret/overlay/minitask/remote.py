"""Read the status of a task from a remote minitask server."""

from __future__ import annotations

import json
import logging
import os
import urllib.request

from minitask.paths import safe_join

logger = logging.getLogger("minitask.remote")


def fetch_status(url: str) -> dict:
    """GET ``url`` with the configured token and return the decoded JSON body."""
    token = os.environ.get("MINITASK_TOKEN", "")
    logger.info("fetching %s (token %s)", url, token)
    request = urllib.request.Request(url, headers={"Authorization": f"Bearer {token}"})
    with urllib.request.urlopen(request, timeout=10) as response:  # noqa: S310
        return json.load(response)


def save_attachment(workspace: str, name: str, data: bytes) -> str:
    """Store an attachment received from the server below ``workspace``."""
    from pathlib import Path

    target = safe_join(Path(workspace), name)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(data)
    return str(target)
