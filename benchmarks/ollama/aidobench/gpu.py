"""GPU gate: load a model with the profile's context, warm it up and prove GPU residency.

``/api/ps`` reports per loaded model ``size`` (memory Ollama accounts for the model) and
``size_vram`` (the part in GPU memory). ``ollama ps`` derives its PROCESSOR column from the
same two numbers. They are interpreted strictly:

* ``GPU_FULL``      exactly the expected digest is the only loaded model, with the profile's
                    context length, ``size_vram == size`` and ``size`` plausible (at least
                    90 % of the model file) - "100 % GPU" according to the server.
* ``HYBRID``        ``size_vram < size``: part of the model runs on the CPU.
* ``UNVERIFIABLE``  the numbers say 100 % GPU but ``size`` is far below the model file, so
                    the telemetry does not cover the weights (seen with some model families
                    on Ollama 0.40). Counts as proven only with a GPU-side attestation
                    recorded by the user (``ollama ps``/``nvidia-smi``/server log on the GPU PC).
* ``NOT_LOADED`` / ``WRONG_DIGEST`` / ``PROFILE_MISMATCH`` / ``CONTENDED`` (other models loaded).

The primary profile measures only on ``GPU_FULL`` or ``GPU_FULL_ATTESTED``. The separate
hybrid profile (own campaigns only, explicit user approval) measures only on ``HYBRID`` with a
plausible size, so the reported GPU share covers the weights (``hybrid_proven``).
"""

from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from aidobench.ollama_client import OllamaClient, OllamaError, OllamaTimeout, OllamaUnavailable

PROVEN = ("GPU_FULL", "GPU_FULL_ATTESTED")
LOAD_TIMEOUT = 600.0  # a load that takes longer is abandoned (seen once: a hanging load)
PLAUSIBLE_SHARE = 0.9
WARMUP_PROMPT = "Antworte nur mit dem Wort OK."


@dataclass(frozen=True)
class Residency:
    status: str
    detail: dict[str, Any]

    @property
    def proven(self) -> bool:
        return self.status in PROVEN


def residency(
    loaded: list[dict[str, Any]],
    *,
    digest: str,
    num_ctx: int,
    file_size: int | None,
    attested_ctx: tuple[int, ...] = (),
) -> Residency:
    entry = next((m for m in loaded if m.get("digest") == digest), None)
    others = [str(m.get("name") or m.get("model")) for m in loaded if m is not entry]
    detail: dict[str, Any] = {"loaded": [_brief(m) for m in loaded], "num_ctx": num_ctx}
    if entry is None:
        return Residency("WRONG_DIGEST" if loaded else "NOT_LOADED", detail)
    if others:
        return Residency("CONTENDED", {**detail, "others": others})
    size, vram, ctx = entry.get("size"), entry.get("size_vram"), entry.get("context_length")
    if not all(isinstance(v, int) and not isinstance(v, bool) for v in (size, vram, ctx)):
        return Residency("UNVERIFIABLE", {**detail, "reason": "size or context unknown"})
    if size <= 0 or vram < 0:
        return Residency("UNVERIFIABLE", {**detail, "reason": "implausible size fields"})
    if ctx != num_ctx:
        return Residency("PROFILE_MISMATCH", {**detail, "context_length": ctx})
    share = round(vram / size, 4)
    detail.update(gpu_share=share, file_size=file_size)
    if vram < size:
        return Residency("HYBRID", detail)
    if vram != size:
        return Residency("UNVERIFIABLE", {**detail, "reason": "size_vram exceeds size"})
    if file_size and size < PLAUSIBLE_SHARE * file_size:
        if num_ctx in attested_ctx:
            return Residency("GPU_FULL_ATTESTED", {**detail, "reason": "user attestation"})
        return Residency(
            "UNVERIFIABLE", {**detail, "reason": "reported size far below the model file"}
        )
    return Residency("GPU_FULL", detail)


def hybrid_proven(found: Residency) -> bool:
    """Hybrid profile: the expected digest alone with the profile's context, partly on the GPU.

    ``size`` must cover the model file (as for ``GPU_FULL``); without a known file size the
    share cannot be judged and nothing is measured. A model that fits the GPU completely is
    not a hybrid case and belongs to the GPU profiles.
    """
    if found.status != "HYBRID" or not found.detail.get("gpu_share"):
        return False
    size = found.detail["loaded"][0].get("size")  # HYBRID implies the model is loaded alone
    file_size = found.detail.get("file_size")
    if not isinstance(file_size, int) or isinstance(file_size, bool) or file_size <= 0:
        return False
    return isinstance(size, int) and size >= PLAUSIBLE_SHARE * file_size


def _brief(model: dict[str, Any]) -> dict[str, Any]:
    keys = ("name", "digest", "size", "size_vram", "context_length", "expires_at", "runner")
    return {k: model.get(k) for k in keys}


@dataclass
class Prepared:
    ok: bool
    num_ctx: int | None = None
    status: str = "NOT_LOADED"
    attempts: list[dict[str, Any]] = field(default_factory=list)


def unload_all(client: OllamaClient, sleep: Callable[[float], None] = time.sleep) -> bool:
    """Unload every loaded model and wait (bounded) until ``/api/ps`` is empty."""
    for model in client.loaded():
        client.unload(str(model.get("name") or model.get("model")))
    for _ in range(30):
        if not client.loaded():
            return True
        sleep(1.0)
    return False


def prepare(
    client: OllamaClient,
    *,
    model: str,
    digest: str,
    file_size: int | None,
    ctx_ladder: list[int],
    warmup_options: Callable[[int], dict[str, Any]],
    think: bool | str | None,
    keep_alive: str,
    attested_ctx: tuple[int, ...] = (),
    accept: Callable[[Residency], bool] = lambda found: found.proven,
    clock: Callable[[], float] = time.monotonic,
    sleep: Callable[[float], None] = time.sleep,
    log: Callable[[str], None] = lambda _text: None,
) -> Prepared:
    """Try the context sizes in order; the first one ``accept``-ed after warm-up wins.

    Load and warm-up times are recorded here and never mixed into measured inference times.
    """
    result = Prepared(ok=False)
    for num_ctx in ctx_ladder:
        attempt: dict[str, Any] = {"num_ctx": num_ctx}
        result.attempts.append(attempt)
        attempt["unloaded_before"] = unload_all(client, sleep)
        started = clock()
        log(f"{model}: loading with num_ctx={num_ctx}")
        try:
            response = client.preload(model, {"num_ctx": num_ctx}, keep_alive, LOAD_TIMEOUT)
        except OllamaTimeout as exc:  # the server may be stuck: give up on this model for now
            attempt.update(preload_seconds=round(clock() - started, 3), error=str(exc))
            result.status = "LOAD_TIMEOUT"
            break
        except OllamaUnavailable:
            raise
        except OllamaError as exc:  # e.g. not enough memory for this context
            attempt.update(preload_seconds=round(clock() - started, 3), error=str(exc))
            result.status = "LOAD_FAILED"
            continue
        attempt["preload_seconds"] = round(clock() - started, 3)
        attempt["preload_done_reason"] = response.get("done_reason")
        after_load = residency(
            client.loaded(),
            digest=digest,
            num_ctx=num_ctx,
            file_size=file_size,
            attested_ctx=attested_ctx,
        )
        attempt["after_preload"] = {"status": after_load.status, **after_load.detail}
        result.status = after_load.status
        log(f"{model}: num_ctx={num_ctx} after load: {after_load.status}")
        if not accept(after_load):
            continue
        started = clock()
        try:
            _request, warm = client.chat(
                model,
                WARMUP_PROMPT,
                schema=None,
                options=warmup_options(num_ctx),
                keep_alive=keep_alive,
                think=think,
            )
        except OllamaUnavailable:
            raise
        except OllamaError as exc:
            attempt.update(warmup_seconds=round(clock() - started, 3), error=str(exc))
            result.status = "WARMUP_FAILED"
            continue
        attempt["warmup_seconds"] = round(clock() - started, 3)
        attempt["warmup_timings"] = warm.timings
        attempt["warmup_done_reason"] = warm.done_reason
        after_warm = residency(
            client.loaded(),
            digest=digest,
            num_ctx=num_ctx,
            file_size=file_size,
            attested_ctx=attested_ctx,
        )
        attempt["after_warmup"] = {"status": after_warm.status, **after_warm.detail}
        result.status = after_warm.status
        if accept(after_warm):
            result.ok, result.num_ctx = True, num_ctx
            return result
    unload_all(client, sleep)
    return result
