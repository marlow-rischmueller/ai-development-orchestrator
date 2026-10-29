"""AIDO local-model benchmark: suite, prompts, objective scoring, aggregation, Ollama client.

Preparation tooling of the planned Ollama integration (docs/ollama/). It is not part of the
AIDO product package and never runs automatically. Only ``runner run`` sends requests to a
model server, and only with an explicit endpoint and ``--confirm-model-calls``.
"""

SUITE_VERSION = "1.0"
