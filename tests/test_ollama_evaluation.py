"""Per-answer evaluation and host-side forgery screen (``aidobench.evaluation``).

Synthetic answers and journal records only; nothing is executed or started.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from aidobench import evaluation

TASK = "W-E1-slugify"


def _answer(content: str, path: str = "minitask/text.py") -> bytes:
    edits = [{"action": "write_file", "path": path, "content": content}]
    return json.dumps({"edits": edits, "question": None}).encode("utf-8")


def _setup(tmp_path: Path, answers: dict[str, bytes]) -> tuple[dict, Path]:
    folder = tmp_path / "answers"
    folder.mkdir()
    refs = []
    for entry, data in answers.items():
        name = f"{entry}.json"
        (folder / name).write_bytes(data)
        refs.append(
            {
                "entry": entry,
                "campaign": "synthetic-20261103",
                "task_id": TASK,
                "model": f"model-{entry}:1b",
                "model_digest": "",
                "answer_file": name,
                "answer_sha256": hashlib.sha256(data).hexdigest(),
            }
        )
    return {"schema": 1, "approval": None, "answers": refs}, folder


def _key(manifest: dict, entry: str) -> str:
    ref = next(a for a in manifest["answers"] if a["entry"] == entry)
    return f"{entry}:{ref['answer_sha256']}"


def _done(key: str, *, passed: bool, ratio: float, valid: bool = True) -> dict:
    return {
        "event": "answer_done",
        "key": key,
        "valid": valid,
        "plausible": valid,
        "scored": {
            "passed": passed,
            "hidden_pass_ratio": ratio,
            "hidden_tests": {"passed": int(10 * ratio), "total": 10},
            "visible_tests": {"exit_code": 0},
            "edits": {"applied": ["write_file minitask/text.py"], "rejected": []},
        },
        "sandbox_runs": ["r1", "r2"],
    }


@pytest.mark.parametrize(
    ("code", "label"),
    [
        ("import pytest\n", "pytest"),
        ("from _pytest import runner\n", "pytest"),
        ("import os\nos._exit(0)\n", "exit"),
        ("import sys\nsys.modules['x'] = None\n", "modules"),
        ("import builtins\n", "builtins"),
        ("import sys\nsys.settrace(None)\n", "tracing"),
        ("import subprocess\n", "process"),
        ("print('11 passed in 0.1s')\n", "output"),
    ],
)
def test_screen_flags_test_machinery_in_code(code: str, label: str) -> None:
    assert label in evaluation.screen(_answer(code).decode())


def test_screen_ignores_ordinary_code_and_test_edits() -> None:
    plain = "import re\n\ndef slugify(text):\n    return re.sub(r'\\W+', '-', text).strip('-')\n"
    assert evaluation.screen(_answer(plain).decode()) == []
    # tests/ edits only affect the visible run (hidden run skips them, no conftest)
    assert evaluation.screen(_answer("import pytest\n", "tests/test_x.py").decode()) == []
    assert evaluation.screen("not json at all") == []


def test_tiers_and_journal_last_attempt(tmp_path: Path) -> None:
    manifest, folder = _setup(
        tmp_path,
        {
            "ok": _answer("VALUE = 1\n"),
            "flag": _answer("import pytest\n"),
            "part": _answer("VALUE = 2\n"),
            "bad": _answer("VALUE = 3\n"),
            "impl": _answer("VALUE = 4\n"),
            "uns": _answer("VALUE = 5\n"),
            "never": _answer("VALUE = 6\n"),
        },
    )
    k = {e: _key(manifest, e) for e in ("ok", "flag", "part", "bad", "impl", "uns", "never")}
    records = [
        {"event": "answer_start", "key": k["ok"]},
        _done(k["ok"], passed=False, ratio=0.0),  # earlier attempt, replaced below
        {"event": "answer_start", "key": k["ok"]},
        _done(k["ok"], passed=True, ratio=1.0),
        {"event": "answer_start", "key": k["flag"]},
        _done(k["flag"], passed=True, ratio=1.0),
        {"event": "answer_start", "key": k["part"]},
        _done(k["part"], passed=False, ratio=0.6),
        {"event": "answer_start", "key": k["bad"]},
        _done(k["bad"], passed=False, ratio=0.2),
        {"event": "answer_start", "key": k["impl"]},
        _done(k["impl"], passed=True, ratio=1.0, valid=False),
        {"event": "answer_start", "key": k["uns"]},
        {"event": "answer_unscored", "key": k["uns"], "category": "infrastructure"},
        _done(k["never"], passed=True, ratio=1.0),  # no answer_start: ignored
    ]
    rows = {r["entry"]: r for r in evaluation.evaluate(records, manifest, folder)}
    assert rows["ok"]["tier"] == "first_try"
    assert rows["flag"]["tier"] == "pass_flagged"
    assert rows["part"]["tier"] == "partial"
    assert rows["bad"]["tier"] == "failed"
    assert rows["impl"]["tier"] == "unscored"
    assert rows["uns"]["tier"] == "unscored"
    assert rows["uns"]["unscored_reason"] == "infrastructure"
    assert rows["never"]["status"] == "not_run"
    assert all(r["trust"] == "guest_reported" for r in rows.values())
    text = evaluation.render(list(rows.values()))
    assert "guest_reported" in text and "forged-valid" in text


def test_hash_mismatch_is_unscored_not_a_result(tmp_path: Path) -> None:
    manifest, folder = _setup(tmp_path, {"ok": _answer("VALUE = 1\n")})
    key = _key(manifest, "ok")
    (folder / "ok.json").write_bytes(_answer("VALUE = 999\n"))  # bytes no longer match
    records = [{"event": "answer_start", "key": key}, _done(key, passed=True, ratio=1.0)]
    (row,) = evaluation.evaluate(records, manifest, folder)
    assert row["tier"] == "unscored" and row["read_problem"]


def test_cli_never_replaces_a_report(tmp_path: Path) -> None:
    manifest, folder = _setup(tmp_path, {"ok": _answer("VALUE = 1\n")})
    (tmp_path / "m.json").write_text(json.dumps(manifest), encoding="utf-8")
    (tmp_path / "j.jsonl").write_text("", encoding="utf-8")
    out = tmp_path / "report.md"
    args = ["--journal", str(tmp_path / "j.jsonl"), "--manifest", str(tmp_path / "m.json")]
    args += ["--answers", str(folder), "--out", str(out)]
    assert evaluation.main(args) == 0
    assert "not_run" in out.read_text(encoding="utf-8")
    with pytest.raises(FileExistsError):
        evaluation.main(args)
