"""Controlled start of the local Uvicorn server on a loopback socket.

AIDO binds the listening socket itself so that only a validated loopback
address is ever used and bind errors (port in use, address unavailable) can be
reported clearly before Uvicorn starts.
"""

from __future__ import annotations

import ipaddress
import socket

import uvicorn
from fastapi import FastAPI

from aido.config import is_loopback_host


class ServerError(Exception):
    """Raised when the dashboard server cannot be started safely."""


# Exit code of `aido serve` that asks the launcher to (re)start the installed version.
RESTART_EXIT_CODE = 75


class Lifecycle:
    """Lets the app end the server gracefully so the launcher can switch versions."""

    def __init__(self) -> None:
        self.restart_requested = False
        self.server: uvicorn.Server | None = None

    def request_restart(self) -> None:
        self.restart_requested = True
        if self.server is not None:
            self.server.should_exit = True


def bind_address(host: str) -> tuple[socket.AddressFamily, str]:
    """Map a configured loopback host to a socket family and literal address."""
    if not is_loopback_host(host):
        raise ServerError(f"refusing to listen on non-loopback host {host!r}")
    host = host.strip()
    # Bind the literal address so a modified hosts file cannot redirect "localhost".
    if host.lower() == "localhost":
        return socket.AF_INET, "127.0.0.1"
    address = ipaddress.ip_address(host)
    family = socket.AF_INET6 if address.version == 6 else socket.AF_INET
    return family, str(address)


def server_url(host: str, port: int) -> str:
    _, address = bind_address(host)
    if ":" in address:
        address = f"[{address}]"
    return f"http://{address}:{port}"


def bind_socket(host: str, port: int) -> socket.socket:
    """Create a TCP socket bound to the loopback ``host`` and ``port``."""
    family, address = bind_address(host)
    sock = socket.socket(family, socket.SOCK_STREAM)
    try:
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            # Windows: prevent other processes from binding the same port.
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        else:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.bind((address, port))
        sock.listen()
    except OSError as exc:
        sock.close()
        reason = exc.strerror or exc.__class__.__name__
        raise ServerError(f"cannot listen on {server_url(host, port)}: {reason}") from exc
    return sock


def run_server(
    app: FastAPI,
    sock: socket.socket,
    host: str,
    port: int,
    lifecycle: Lifecycle | None = None,
) -> None:
    """Serve ``app`` on the pre-bound socket until interrupted or a restart is requested."""
    config = uvicorn.Config(
        app,
        host=host,
        port=port,
        log_level="info",
        lifespan="off",
        proxy_headers=False,
        server_header=False,
        workers=1,
    )
    server = uvicorn.Server(config)
    if lifecycle is not None:
        lifecycle.server = server
    server.run(sockets=[sock])
