"""Real-process check of the launch token: withdrawn start, recorded start, second server."""

from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

SRC = Path(sys.argv[1]).resolve()  # the checkout's src folder
base = Path(tempfile.mkdtemp(prefix="aido-token-e2e-"))
root, home = base / "install", base / "home"
root.mkdir()
with socket.socket() as s:
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]


def serve(token: str) -> subprocess.Popen[str]:
    env = {k: v for k, v in os.environ.items() if not k.startswith("AIDO_")}
    env.update(
        PYTHONPATH=str(SRC),
        AIDO_HOME=str(home),
        AIDO_PORT=str(port),
        AIDO_INSTALL_ROOT=str(root),
        AIDO_LAUNCH_TOKEN=token,
    )
    return subprocess.Popen(
        [sys.executable, "-m", "aido", "serve"],
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )


def log(msg: str) -> None:
    print(f"{time.strftime('%H:%M:%S')} {msg}", flush=True)


(root / "install.json").write_text(json.dumps({"current": "v1", "launch": "A"}), "utf-8")
p = serve("B")
out = p.communicate(timeout=60)[0]
log(f"withdrawn start (token B, recorded A): exit {p.returncode}; {out.strip().splitlines()[-1]}")
log(f"  database created: {(home / 'aido.db').exists()}")
with socket.socket() as s:
    s.bind(("127.0.0.1", port))
log("  port still free: True")

first = serve("A")
for _ in range(60):
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/health", timeout=2) as r:
            log(f"recorded start (token A): /api/health -> {r.read().decode()[:80]}")
            break
    except OSError:
        time.sleep(1)
second = serve("A")
out = second.communicate(timeout=60)[0]
log(f"second server with the same token while the first runs: exit {second.returncode}; "
    f"{out.strip().splitlines()[-1]}")
first.terminate()
first.wait(30)
log(f"first server stopped (exit {first.returncode}); folder {base}")
