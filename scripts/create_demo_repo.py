"""Create the small, trusted demo repository used for AIDO live acceptance runs.

Usage: python scripts/create_demo_repo.py <empty target directory>

The repository is a tiny pure-stdlib Python package with unittest tests. It
contains one genuine pre-existing defect (``median`` is wrong for lists with
an even number of elements, and no test covers it). Task T1 of
``scripts/demo_backlog.md`` requires a correct median, so the defect is
visible from the requirements and the code - nobody is told to invent it.
"""

from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

FILES = {
    "README.md": "# statskit\n\nTiny statistics helpers used for AIDO acceptance runs.\n",
    ".gitignore": "__pycache__/\n*.pyc\n",
    "statskit/__init__.py": '"""Tiny statistics helpers."""\n',
    "statskit/core.py": '''"""Basic statistics on lists of numbers."""


def mean(values):
    """Arithmetic mean of a non-empty list."""
    if not values:
        raise ValueError("mean() of empty list")
    return sum(values) / len(values)


def median(values):
    """Median of a non-empty list."""
    if not values:
        raise ValueError("median() of empty list")
    ordered = sorted(values)
    return ordered[len(ordered) // 2]
''',
    "tests/__init__.py": "",
    "tests/test_core.py": """import unittest

from statskit.core import mean, median


class CoreTests(unittest.TestCase):
    def test_mean(self):
        self.assertEqual(mean([1, 2, 3]), 2)

    def test_median_odd(self):
        self.assertEqual(median([3, 1, 2]), 2)

    def test_empty(self):
        with self.assertRaises(ValueError):
            mean([])


if __name__ == "__main__":
    unittest.main()
""",
}


def main() -> int:
    if len(sys.argv) != 2:
        print(__doc__)
        return 2
    target = Path(sys.argv[1]).resolve()
    if target.exists() and any(target.iterdir()):
        print(f"refusing to use non-empty directory {target}")
        return 1
    git = shutil.which("git")
    if git is None:
        print("git not found")
        return 1
    for name, content in FILES.items():
        path = target / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8", newline="\n")

    def run(*args: str) -> None:
        subprocess.run([git, "-C", str(target), *args], check=True, capture_output=True)  # noqa: S603

    run("init", "--quiet", "-b", "main")
    run("config", "core.autocrlf", "false")
    run("add", "-A")
    run(
        "-c",
        "user.name=AIDO Demo",
        "-c",
        "user.email=demo@localhost.invalid",
        "commit",
        "--quiet",
        "-m",
        "statskit baseline",
    )
    print(target)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
