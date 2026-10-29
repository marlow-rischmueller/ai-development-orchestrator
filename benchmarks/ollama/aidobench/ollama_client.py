"""Minimal client for the Ollama HTTP API (stdlib only; transport injectable for tests).

There is no default endpoint: the address of the Ollama PC is configuration. System proxy
settings are ignored, so requests go only to the given host. Cloud-hosted models offered by
Ollama are recognized and refused - the benchmark measures local models only.
"""

from __future__ import annotations

import json
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

Transport = Callable[[str, str, bytes | None, float], tuple[int, bytes]]
NS = 1_000_000_000


class OllamaError(Exception):
    """The server answered with an error or something that is not the expected JSON."""


class OllamaUnavailable(OllamaError):
    """The server cannot be reached (switched off, wrong address, timeout)."""


class OllamaTimeout(OllamaUnavailable):
    """No complete answer within the time limit (the request may have reached the server)."""


def validate_endpoint(endpoint: str) -> str:
    """``http(s)://host[:port]`` without path, query or credentials; returns it normalized."""
    parts = urllib.parse.urlsplit(endpoint.strip())
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise ValueError("endpoint must look like http://<host>:11434")
    if parts.username or parts.password or parts.query or parts.fragment:
        raise ValueError("endpoint must not contain credentials, a query or a fragment")
    if parts.path not in ("", "/"):
        raise ValueError("endpoint must not contain a path")
    return f"{parts.scheme}://{parts.netloc}"


def urllib_transport(
    method: str, url: str, body: bytes | None, timeout: float
) -> tuple[int, bytes]:
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    request = urllib.request.Request(  # noqa: S310 - scheme checked in validate_endpoint
        url, data=body, method=method, headers={"Content-Type": "application/json"}
    )
    try:
        with opener.open(request, timeout=timeout) as response:
            return response.status, response.read()
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read()
    except TimeoutError as exc:
        raise OllamaTimeout(f"{url}: {exc}") from exc
    except urllib.error.URLError as exc:
        if isinstance(exc.reason, TimeoutError):
            raise OllamaTimeout(f"{url}: {exc}") from exc
        raise OllamaUnavailable(f"{url}: {exc}") from exc
    except ConnectionError as exc:
        raise OllamaUnavailable(f"{url}: {exc}") from exc


def is_cloud_model(entry: dict[str, Any], details: dict[str, Any] | None = None) -> bool:
    """True for models that Ollama runs on its cloud instead of the local GPU."""
    name = str(entry.get("name") or entry.get("model") or "")
    tag = name.rsplit(":", 1)[-1] if ":" in name else ""
    markers = ("remote_host", "remote_model")
    return (
        name.endswith("-cloud")
        or tag == "cloud"
        or tag.endswith("-cloud")
        or any(entry.get(m) for m in markers)
        or any((details or {}).get(m) for m in markers)
    )


@dataclass(frozen=True)
class ChatResult:
    content: str
    thinking: str
    done: bool
    done_reason: str | None
    timings: dict[str, Any]
    raw: dict[str, Any] = field(repr=False)

    @property
    def complete(self) -> bool:
        """True only for a finished generation that stopped normally (not cut off)."""
        return self.done and self.done_reason == "stop"


def timings(response: dict[str, Any]) -> dict[str, Any]:
    """Seconds and token rates from Ollama's nanosecond counters (None when not reported)."""

    def seconds(key: str) -> float | None:
        value = response.get(key)
        return round(value / NS, 3) if isinstance(value, int) else None

    out: dict[str, Any] = {
        "total_seconds": seconds("total_duration"),
        "load_seconds": seconds("load_duration"),
        "prompt_eval_seconds": seconds("prompt_eval_duration"),
        "eval_seconds": seconds("eval_duration"),
        "prompt_tokens": response.get("prompt_eval_count"),
        "output_tokens": response.get("eval_count"),
    }
    for rate, count, duration in (
        ("tokens_per_second", "output_tokens", "eval_seconds"),
        ("prompt_tokens_per_second", "prompt_tokens", "prompt_eval_seconds"),
    ):
        out[rate] = (
            round(out[count] / out[duration], 1)
            if isinstance(out[count], int) and out[duration]
            else None
        )
    return out


class OllamaClient:
    def __init__(
        self, endpoint: str, *, transport: Transport | None = None, timeout: float = 900.0
    ) -> None:
        self.endpoint = validate_endpoint(endpoint)
        self._transport = transport or urllib_transport
        self.timeout = timeout

    def _call(
        self,
        method: str,
        path: str,
        payload: dict[str, Any] | None = None,
        timeout: float | None = None,
    ) -> Any:
        body = json.dumps(payload).encode("utf-8") if payload is not None else None
        status, data = self._transport(
            method, self.endpoint + path, body, timeout if timeout is not None else self.timeout
        )
        try:
            decoded = json.loads(data.decode("utf-8")) if data else {}
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise OllamaError(f"{path}: answer is not JSON (HTTP {status})") from exc
        if status != 200:
            message = decoded.get("error") if isinstance(decoded, dict) else None
            raise OllamaError(f"{path}: HTTP {status}: {message or 'error'}")
        return decoded

    def version(self) -> str:
        return str(self._call("GET", "/api/version").get("version", ""))

    def models(self) -> list[dict[str, Any]]:
        return list(self._call("GET", "/api/tags").get("models", []))

    def show(self, model: str) -> dict[str, Any]:
        return dict(self._call("POST", "/api/show", {"model": model}))

    def loaded(self) -> list[dict[str, Any]]:
        return list(self._call("GET", "/api/ps").get("models", []))

    def unload(self, model: str) -> None:
        self._call("POST", "/api/generate", {"model": model, "keep_alive": 0})

    def preload(
        self,
        model: str,
        options: dict[str, Any],
        keep_alive: str,
        timeout: float | None = None,
    ) -> dict[str, Any]:
        """Load ``model`` with ``options`` (e.g. ``num_ctx``) without generating anything."""
        return dict(
            self._call(
                "POST",
                "/api/generate",
                {"model": model, "keep_alive": keep_alive, "options": options},
                timeout,
            )
        )

    def chat(
        self,
        model: str,
        prompt: str,
        *,
        schema: dict[str, Any] | None,
        options: dict[str, Any],
        keep_alive: str = "10m",
        think: bool | str | None = None,
    ) -> tuple[dict[str, Any], ChatResult]:
        """One non-streaming chat call; returns (request body, result)."""
        request = chat_request(model, prompt, schema, options, keep_alive, think)
        return request, self.send_chat(request)

    def send_chat(self, request: dict[str, Any]) -> ChatResult:
        response = self._call("POST", "/api/chat", request)
        message = response.get("message") or {}
        return ChatResult(
            content=str(message.get("content") or ""),
            thinking=str(message.get("thinking") or ""),
            done=response.get("done") is True,
            done_reason=response.get("done_reason"),
            timings=timings(response),
            raw=response,
        )


def chat_request(
    model: str,
    prompt: str,
    schema: dict[str, Any] | None,
    options: dict[str, Any],
    keep_alive: str,
    think: bool | str | None,
) -> dict[str, Any]:
    """The exact non-streaming ``/api/chat`` body (stored before it is sent)."""
    request: dict[str, Any] = {
        "model": model,
        "messages": [{"role": "user", "content": prompt}],
        "stream": False,
        "options": options,
        "keep_alive": keep_alive,
    }
    if schema is not None:
        request["format"] = schema
    if think is not None:
        request["think"] = think
    return request
