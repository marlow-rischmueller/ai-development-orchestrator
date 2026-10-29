"""AIDO local-model benchmark: suite, prompts, objective scoring, aggregation, Ollama client.

Preparation tooling of the planned Ollama integration (docs/ollama/). It is not part of the
AIDO product package and never runs automatically. Only ``runner run`` sends requests to a
model server, and only with an explicit endpoint and ``--confirm-model-calls``.
"""

import sys
from pathlib import Path

SUITE_VERSION = "1.0"

# Prompts and the sandbox come from this checkout's AIDO sources (src/), not an installed copy.
_SRC = Path(__file__).resolve().parents[3] / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))
