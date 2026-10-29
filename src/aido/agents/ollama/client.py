"""HTTP client for a local Ollama server (stdlib only, transport injectable for tests).

The endpoint comes only from ``config.yaml`` (never from a web request). System proxy
settings are ignored, credentials/paths/queries in the endpoint are refused, and models that
Ollama runs in its cloud are recognized so they can be refused. Requests can be cancelled:
the connection is closed, which makes Ollama stop generating.
"""

from __future__ import annotations

import contextlib
import http.client
import ipaddress
import json
import re
import socket
import threading
import time
import urllib.parse
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

NS = 1_000_000_000
# (method, url, body, connect timeout, read timeout, cancel) -> (HTTP status, body)
Transport = Callable[
    [str, str, bytes | None, float, float, threading.Event | None], tuple[int, bytes]
]


class OllamaError(Exception):
    """The server answered with an error or something that is not the expected JSON."""


class OllamaUnavailable(OllamaError):
    """The server cannot be reached (switched off, wrong address, connection refused)."""


class OllamaTimeout(OllamaError):
    """No complete answer within the time limit (the request may have reached the server)."""


class OllamaCancelled(OllamaError):
    """The request was cancelled by AIDO (the connection was closed)."""


class OllamaModelMissing(OllamaError):
    """The requested model is not installed on the server."""


def validate_endpoint(endpoint: str) -> str:
    """``http(s)://host[:port]`` without path, query or credentials; returns it normalized.

    Plain HTTP is accepted only for loopback, private-network (RFC 1918/ULA/link-local)
    addresses and single-label host names, i.e. a trusted home network.
    """
    parts = urllib.parse.urlsplit(endpoint.strip())
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise ValueError("endpoint must look like http://<host>:11434")
    if parts.username or parts.password or parts.query or parts.fragment:
        raise ValueError("endpoint must not contain credentials, a query or a fragment")
    if parts.path not in ("", "/"):
        raise ValueError("endpoint must not contain a path")
    if parts.scheme == "http" and not _local_host(parts.hostname):
        raise ValueError(
            "plain http is only allowed for an address in the local network; use https or a "
            "private LAN address"
        )
    try:
        parts.port  # noqa: B018 - raises for an invalid port
    except ValueError as exc:
        raise ValueError("endpoint has an invalid port") from exc
    return f"{parts.scheme}://{parts.netloc}"


def _local_host(host: str) -> bool:
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        # A single-label name of the home network (e.g. "gpu-pc"). Purely numeric or hex
        # labels are refused: Windows would read "134744072" or "0x8080808" as an address.
        return bool(_LABEL.fullmatch(host)) and not _NUMERIC.fullmatch(host)
    return address.is_private or address.is_loopback or address.is_link_local


_LABEL = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?")
_NUMERIC = re.compile(r"(?i)(?:0x)?[0-9a-f]+")


def http_transport(
    method: str,
    url: str,
    body: bytes | None,
    connect_timeout: float,
    read_timeout: float,
    cancel: threading.Event | None,
) -> tuple[int, bytes]:
    """One request over a direct connection (no proxy) within one deadline.

    Name resolution, connection, sending and the answer run in a worker thread; the caller
    watches the deadline and the cancel event and closes the connection when either fires. A
    result that arrives after the deadline is not used.
    """
    deadline = time.monotonic() + read_timeout
    parts = urllib.parse.urlsplit(url)
    factory = http.client.HTTPSConnection if parts.scheme == "https" else http.client.HTTPConnection
    connection = factory(
        parts.hostname or "", parts.port, timeout=max(0.1, min(connect_timeout, read_timeout))
    )
    target = parts.path + (f"?{parts.query}" if parts.query else "")
    outcome: dict[str, Any] = {}
    # Set by the caller before it gives up (cancel or deadline); the worker never sends after.
    abandoned = threading.Event()

    def exchange() -> None:
        try:
            try:
                connection.connect()
            except (OSError, http.client.HTTPException) as exc:
                outcome["connect_error"] = exc
                return
            if (
                abandoned.is_set()
                or (cancel is not None and cancel.is_set())
                or time.monotonic() >= deadline
            ):
                return  # nothing is sent once the caller gave up or the time is up
            # Never reconnect on its own: once the caller closes the socket (cancel or
            # deadline), sending fails instead of opening a new connection.
            connection.auto_open = 0
            if connection.sock is not None:
                connection.sock.settimeout(max(0.1, deadline - time.monotonic()))
            if abandoned.is_set() or connection.sock is None:
                return
            connection.request(
                method, target, body=body, headers={"Content-Type": "application/json"}
            )
            response = connection.getresponse()
            outcome["result"] = (response.status, response.read())
        except BaseException as exc:  # noqa: BLE001 - handed to the calling thread
            outcome["error"] = exc
        finally:
            if abandoned.is_set():
                _close(connection)  # a connection that completed too late is closed here

    worker = threading.Thread(target=exchange, name="ollama-request", daemon=True)
    worker.start()
    try:
        while worker.is_alive():
            worker.join(0.2)
            if cancel is not None and cancel.is_set():
                abandoned.set()
                _close(connection)
                worker.join(0.5)  # a hanging resolver or connect is abandoned
                raise OllamaCancelled("request cancelled")
            if time.monotonic() > deadline and worker.is_alive():
                abandoned.set()
                _close(connection)
                worker.join(0.5)  # a hanging resolver or connect is abandoned
                raise OllamaTimeout(f"no complete answer within {read_timeout:.0f}s")
    finally:
        _close(connection)
    if "connect_error" in outcome:
        error = outcome["connect_error"]
        raise OllamaUnavailable(f"{parts.hostname}:{parts.port}: {error}") from error
    if time.monotonic() > deadline:
        raise OllamaTimeout(f"no complete answer within {read_timeout:.0f}s")
    if "result" in outcome:
        return outcome["result"]  # type: ignore[no-any-return]
    error = outcome.get("error")
    if isinstance(error, TimeoutError | socket.timeout):
        raise OllamaTimeout(f"no answer within {read_timeout:.0f}s") from error
    if isinstance(error, OSError | http.client.HTTPException):
        raise OllamaUnavailable(f"connection lost: {error}") from error
    raise OllamaTimeout(f"no complete answer within {read_timeout:.0f}s")


def _close(connection: http.client.HTTPConnection) -> None:
    sock = connection.sock
    if sock is not None:
        with contextlib.suppress(OSError):
            sock.shutdown(socket.SHUT_RDWR)
    connection.close()


def is_cloud_model(entry: dict[str, Any], details: dict[str, Any] | None = None) -> bool:
    """True for models that Ollama runs in its cloud instead of on the local GPU."""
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
    rate = out["eval_seconds"]
    out["tokens_per_second"] = (
        round(out["output_tokens"] / rate, 1)
        if isinstance(out["output_tokens"], int) and rate
        else None
    )
    return out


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


class OllamaClient:
    def __init__(
        self,
        endpoint: str,
        *,
        connect_timeout: float = 5.0,
        request_timeout: float = 1800.0,
        transport: Transport | None = None,
    ) -> None:
        self.endpoint = validate_endpoint(endpoint)
        self.connect_timeout = connect_timeout
        self.request_timeout = request_timeout
        self._transport = transport or http_transport

    def _call(
        self,
        method: str,
        path: str,
        payload: dict[str, Any] | None = None,
        *,
        read_timeout: float | None = None,
        cancel: threading.Event | None = None,
    ) -> Any:
        body = json.dumps(payload).encode("utf-8") if payload is not None else None
        status, data = self._transport(
            method,
            self.endpoint + path,
            body,
            self.connect_timeout,
            read_timeout if read_timeout is not None else self.request_timeout,
            cancel,
        )
        try:
            decoded = json.loads(data.decode("utf-8")) if data else {}
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise OllamaError(f"{path}: answer is not JSON (HTTP {status})") from exc
        if status != 200:
            message = str(decoded.get("error") or "") if isinstance(decoded, dict) else ""
            if status == 404 and "not found" in message.lower():
                raise OllamaModelMissing(message[:300] or "model not found")
            raise OllamaError(f"{path}: HTTP {status}: {message[:300] or 'error'}")
        return decoded

    def version(self, timeout: float = 5.0) -> str:
        return str(self._call("GET", "/api/version", read_timeout=timeout).get("version", ""))

    def models(self, timeout: float = 10.0) -> list[dict[str, Any]]:
        return list(self._call("GET", "/api/tags", read_timeout=timeout).get("models", []))

    def show(self, model: str, timeout: float = 10.0) -> dict[str, Any]:
        return dict(self._call("POST", "/api/show", {"model": model}, read_timeout=timeout))

    def loaded(self, timeout: float = 10.0) -> list[dict[str, Any]]:
        return list(self._call("GET", "/api/ps", read_timeout=timeout).get("models", []))

    def chat(
        self,
        model: str,
        prompt: str,
        *,
        schema: dict[str, Any] | None,
        options: dict[str, Any],
        keep_alive: str,
        think: bool | str | None,
        cancel: threading.Event | None = None,
        timeout: float | None = None,
    ) -> ChatResult:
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
        response = self._call("POST", "/api/chat", request, read_timeout=timeout, cancel=cancel)
        message = response.get("message") or {}
        return ChatResult(
            content=str(message.get("content") or ""),
            thinking=str(message.get("thinking") or ""),
            done=response.get("done") is True,
            done_reason=response.get("done_reason"),
            timings=timings(response),
            raw=response,
        )
