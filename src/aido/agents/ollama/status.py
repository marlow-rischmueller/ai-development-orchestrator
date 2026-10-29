"""Server status and model inventory of the configured Ollama server (no generation).

Only ``/api/version``, ``/api/tags``, ``/api/show`` and ``/api/ps`` are asked, with short
timeouts and a short cache, so the GUI never waits long for a switched-off PC. Unknown
values stay unknown. GPU residency is shown the way the benchmark interprets it
(docs/ollama/BENCHMARK_PROTOCOL.md §3): the size fields alone are no proof when the reported
size is far below the model file.
"""

from __future__ import annotations

import threading
import time
from typing import Any

from aido.agents.catalog import HarnessInfo, ModelOption
from aido.agents.ollama.client import OllamaClient, OllamaError, is_cloud_model
from aido.config import OllamaConfig
from aido.models import HARNESS_LABELS, OLLAMA_EFFORTS

CACHE_SECONDS = 20.0
_cache: dict[str, tuple[float, dict[str, Any]]] = {}
_show_cache: dict[str, dict[str, Any]] = {}  # digest -> /api/show (immutable per digest)
_guard = threading.Lock()


def residency_label(entry: dict[str, Any], file_size: int | None) -> str:
    size, vram = entry.get("size"), entry.get("size_vram")
    if not isinstance(size, int) or not isinstance(vram, int) or size <= 0:
        return "nicht verifizierbar"
    if vram < size:
        return f"Hybrid CPU/GPU ({round(100 * vram / size)} % GPU)"
    if file_size and size < 0.9 * file_size:
        return "laut Server 100 % GPU – nicht verifizierbar (gemeldete Größe < Modelldatei)"
    return "100 % GPU (laut Server)"


def server_status(
    config: OllamaConfig, *, transport: Any = None, fresh: bool = False
) -> dict[str, Any]:
    if not config.endpoint:
        return {"configured": False, "reachable": False, "models": [], "loaded": []}
    key = config.endpoint
    with _guard:
        cached = _cache.get(key)
        if cached and not fresh and time.monotonic() - cached[0] < CACHE_SECONDS:
            return cached[1]
    client = OllamaClient(
        config.endpoint,
        connect_timeout=min(config.connect_timeout_seconds, 3.0),
        request_timeout=10.0,
        transport=transport,
    )
    started = time.monotonic()
    result: dict[str, Any] = {
        "configured": True,
        "endpoint": config.endpoint,
        "plain_http": config.endpoint.startswith("http://"),
        "reachable": False,
        "models": [],
        "loaded": [],
    }
    try:
        result["version"] = client.version(timeout=5.0)
        result["reachable"] = True
        result["response_ms"] = round((time.monotonic() - started) * 1000)
        tags = client.models()
        sizes = {}
        for entry in tags:
            name = str(entry.get("name") or entry.get("model") or "")
            digest = str(entry.get("digest") or "")
            sizes[digest] = entry.get("size")
            show = _show_cache.get(digest)
            if show is None and digest:
                try:
                    show = client.show(name)
                    _show_cache[digest] = show
                except OllamaError:
                    show = {}
            show = show or {}
            info = show.get("model_info") or {}
            details = entry.get("details") or {}
            result["models"].append(
                {
                    "name": name,
                    "digest": digest,
                    "version": f"{name}@{digest}" if digest else name,
                    "size": entry.get("size"),
                    "quantization": details.get("quantization_level"),
                    "parameters": details.get("parameter_size"),
                    "family": details.get("family"),
                    "capabilities": show.get("capabilities") or [],
                    "context_length": next(
                        (v for k, v in info.items() if k.endswith("context_length")), None
                    ),
                    "cloud": is_cloud_model(entry, show),
                }
            )
        for entry in client.loaded():
            result["loaded"].append(
                {
                    "name": entry.get("name"),
                    "digest": entry.get("digest"),
                    "context_length": entry.get("context_length"),
                    "expires_at": entry.get("expires_at"),
                    "residency": residency_label(entry, sizes.get(str(entry.get("digest")))),
                }
            )
    except OllamaError as exc:
        result["error"] = str(exc)[:300]
    with _guard:
        _cache[key] = (time.monotonic(), result)
    return result


def harness_info(config: OllamaConfig, *, transport: Any = None) -> HarnessInfo:
    """The Ollama provider for the model catalog: installed local models only."""
    info = HarnessInfo("ollama", HARNESS_LABELS["ollama"], False, efforts=OLLAMA_EFFORTS)
    if not config.endpoint:
        info.note = "Ollama ist nicht konfiguriert (config.yaml: ollama.endpoint)."
        return info
    status = server_status(config, transport=transport)
    info.installed = bool(status["reachable"])
    if not status["reachable"]:
        info.note = "Ollama-Server zurzeit nicht erreichbar – Modelle können nicht gelistet werden."
        return info
    for model in status["models"]:
        cloud = model["cloud"]
        info.models.append(
            ModelOption(
                "ollama",
                model["name"],
                model["name"],
                "unavailable" if cloud else "listed",
                "Ollama /api/tags",
                () if cloud else OLLAMA_EFFORTS,
                "standard",
                "Cloud-Modell – nicht lokal, nicht wählbar"
                if cloud
                else " · ".join(
                    str(x)
                    for x in (
                        model["parameters"],
                        model["quantization"],
                        f"Digest {model['digest'][:12]}" if model["digest"] else None,
                    )
                    if x
                ),
            )
        )
    info.note = (
        "Lokale Modelle: Auswahl immer manuell; Empfehlungen nur aus importierten Messungen. "
        "Unverschlüsselt im Heimnetz."
        if status.get("plain_http")
        else ""
    )
    return info
