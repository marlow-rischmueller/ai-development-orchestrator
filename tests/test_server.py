from __future__ import annotations

import socket
from typing import Any

import pytest
from fastapi import FastAPI

import aido.web.server as server_module
from aido.web.server import ServerError, bind_address, bind_socket, run_server, server_url


@pytest.mark.parametrize(
    ("host", "family", "address"),
    [
        ("127.0.0.1", socket.AF_INET, "127.0.0.1"),
        ("localhost", socket.AF_INET, "127.0.0.1"),
        ("LocalHost", socket.AF_INET, "127.0.0.1"),
        ("127.0.0.2", socket.AF_INET, "127.0.0.2"),
        ("::1", socket.AF_INET6, "::1"),
    ],
)
def test_bind_address_for_loopback_hosts(
    host: str, family: socket.AddressFamily, address: str
) -> None:
    assert bind_address(host) == (family, address)


@pytest.mark.parametrize("host", ["0.0.0.0", "::", "192.168.1.10", "example.com", ""])  # noqa: S104
def test_bind_address_rejects_non_loopback(host: str) -> None:
    with pytest.raises(ServerError, match="non-loopback"):
        bind_address(host)


def test_server_url() -> None:
    assert server_url("localhost", 8000) == "http://127.0.0.1:8000"
    assert server_url("::1", 8123) == "http://[::1]:8123"


def test_bind_socket_listens_on_loopback_only() -> None:
    with bind_socket("127.0.0.1", 0) as sock:
        address, port = sock.getsockname()
        assert address == "127.0.0.1"
        assert port > 0


def test_bind_socket_reports_port_in_use() -> None:
    with bind_socket("127.0.0.1", 0) as first:
        port = first.getsockname()[1]
        with pytest.raises(ServerError, match=f"cannot listen on http://127.0.0.1:{port}"):
            bind_socket("127.0.0.1", port)


def test_bind_socket_refuses_non_loopback_before_creating_a_socket(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def forbidden(*args: object, **kwargs: object) -> None:
        raise AssertionError("no socket may be created")

    monkeypatch.setattr(server_module.socket, "socket", forbidden)
    with pytest.raises(ServerError):
        bind_socket("0.0.0.0", 8000)  # noqa: S104


def test_run_server_uses_safe_uvicorn_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    captured: dict[str, Any] = {}

    class FakeServer:
        def __init__(self, config: Any) -> None:
            captured["config"] = config

        def run(self, sockets: list[socket.socket]) -> None:
            captured["sockets"] = sockets

    monkeypatch.setattr(server_module.uvicorn, "Server", FakeServer)
    app = FastAPI()
    with bind_socket("127.0.0.1", 0) as sock:
        run_server(app, sock, "127.0.0.1", sock.getsockname()[1])
        assert captured["sockets"] == [sock]
    config = captured["config"]
    assert config.app is app
    assert config.host == "127.0.0.1"
    assert config.proxy_headers is False
    assert config.server_header is False
    assert config.workers == 1
    assert config.reload is False
