from __future__ import annotations

from pathlib import Path

import pytest


@pytest.fixture(autouse=True)
def isolated_aido_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Point AIDO at a temporary home so tests never touch real user config."""
    home = tmp_path / "aido-home"
    monkeypatch.setenv("AIDO_HOME", str(home))
    monkeypatch.delenv("AIDO_HOST", raising=False)
    monkeypatch.delenv("AIDO_PORT", raising=False)
    return home
