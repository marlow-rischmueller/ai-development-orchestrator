"""Harmless launch-only diagnosis; no model, credential, setup or fallback calls.

Run from this worktree using the existing AIDO venv. The payload prints a marker;
it does not import benchmark fixtures or saved worker answers.
"""

import json
import subprocess
import sys
from pathlib import Path

from aido.agents.process import minimal_env, resolve_command
from aido.sandbox.backend import CodexSandbox, SandboxSpec


def main() -> None:
    root = Path.cwd()
    workspace = root / "tmp" / "sandbox-diagnosis" / "workspace"
    workspace.mkdir(parents=True, exist_ok=True)
    commands = {
        "aido_resolved": resolve_command("codex"),
        "desktop": [
            r"C:\Users\Darts\AppData\Local\Programs\OpenAI\Codex\bin\codex.exe"
        ],
    }
    records = []
    for name, command in commands.items():
        version = subprocess.run(
            [*command, "--version"], capture_output=True, text=True, timeout=30, check=False
        )
        sandbox = CodexSandbox(command=command)
        argv = sandbox.wrap(
            [sys.executable, "-c", "print('AIDO_SAFE_LAUNCH_ONLY')"],
            SandboxSpec(workspace=workspace),
        )
        try:
            result = subprocess.run(
                argv,
                cwd=workspace,
                env=minimal_env(),
                capture_output=True,
                text=True,
                timeout=45,
                check=False,
            )
            outcome = {
                "exit_code": result.returncode,
                "stdout": result.stdout,
                "stderr": result.stderr,
            }
        except subprocess.TimeoutExpired:
            outcome = {"timeout": True}
        records.append(
            {
                "selection": name,
                "command": command,
                "version": version.stdout.strip(),
                "argv": argv,
                **outcome,
            }
        )
    output = json.dumps(records, indent=2)
    (root / "tmp" / "sandbox-diagnosis" / "result.json").write_text(output, encoding="utf-8")
    print(output)


if __name__ == "__main__":
    main()
