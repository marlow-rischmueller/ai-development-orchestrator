"""Record/check LF-normalized candidate, shared-fixture and historical-control inputs.

No model calls or code imports from the inputs. Run with --write to record; otherwise check.
"""

import hashlib
import json
import sys
from pathlib import Path


def inputs(root: Path) -> dict:
    digest = hashlib.sha256()
    files = []
    for relative in (
        "benchmarks/ollama/suites/reviewer-order-v2",
        "benchmarks/ollama/fixtures/minitask",
        "benchmarks/ollama/tasks/R-E2-control-docs",
    ):
        for path in sorted((root / relative).rglob("*")):
            if not path.is_file() or any(
                part in {"__pycache__", ".pytest_cache", ".ruff_cache"} for part in path.parts
            ):
                continue
            name = path.relative_to(root).as_posix()
            content = path.read_bytes().replace(b"\r\n", b"\n")
            digest.update(name.encode("utf-8") + b"\0" + content + b"\0")
            files.append({"path": name, "sha256_lf": hashlib.sha256(content).hexdigest()})
    return {"algorithm": "sha256-path-nul-content-lf-nul", "digest": digest.hexdigest(), "files": files}


def main() -> None:
    target = Path(__file__).with_name("candidate-inputs.json")
    actual = inputs(Path(__file__).resolve().parents[3])
    if sys.argv[1:] == ["--write"]:
        target.write_text(json.dumps(actual, indent=2) + "\n", encoding="utf-8")
    elif sys.argv[1:]:
        raise SystemExit("usage: fingerprint.py [--write]")
    elif json.loads(target.read_text(encoding="utf-8")) != actual:
        raise SystemExit("input fingerprint mismatch")
    print(f"{len(actual['files'])} files: {actual['digest']}")


if __name__ == "__main__":
    main()
