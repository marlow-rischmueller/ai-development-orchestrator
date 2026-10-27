"""Browser test of the dashboard: real server, real Git, mock agents, installed Edge/Chrome.

Skipped unless Playwright is installed and a Chromium-based browser is available
(``AIDO_E2E_BROWSER`` = msedge (default) or chrome). Screenshots go to
``AIDO_E2E_SCREENSHOTS`` if set.
"""

from __future__ import annotations

import os
import socket
import threading
import time
from collections.abc import Iterator
from pathlib import Path

import pytest

playwright_api = pytest.importorskip("playwright.sync_api")

from aido.config import AidoConfig, AidoPaths  # noqa: E402
from aido.engine.factory import build_orchestrator  # noqa: E402
from aido.engine.service import SchedulerService  # noqa: E402
from aido.storage import initialize_database  # noqa: E402
from aido.web.app import create_app  # noqa: E402

from engine_helpers import git, make_repo  # noqa: E402

# Needs a loopback connection (asyncio/TestClient/server), which AIDO's sandbox blocks:
# runs in the loopback check, see docs/SELF_DEVELOPMENT.md.
pytestmark = pytest.mark.loopback


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


@pytest.fixture
def server(tmp_path: Path) -> Iterator[tuple[str, Path]]:
    import uvicorn

    port = free_port()
    paths = AidoPaths(config_dir=tmp_path / "home", data_dir=tmp_path / "home")
    config = AidoConfig(port=port)
    database = initialize_database(paths.data_dir)
    orchestrator = build_orchestrator(config, paths, database)
    service = SchedulerService(orchestrator, idle_seconds=0.3)
    app = create_app(
        config=config, paths=paths, database=database, orchestrator=orchestrator, service=service
    )
    uv = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
    thread = threading.Thread(target=uv.run, daemon=True)
    thread.start()
    for _ in range(100):
        if uv.started:
            break
        time.sleep(0.05)
    service.start()
    repo = make_repo(tmp_path / "kontakte")
    try:
        yield f"http://127.0.0.1:{port}", repo
    finally:
        service.stop()
        uv.should_exit = True
        thread.join(10)


@pytest.fixture
def page(server):  # noqa: ANN001, ANN201
    channel = os.environ.get("AIDO_E2E_BROWSER", "msedge")
    with playwright_api.sync_playwright() as p:
        try:
            browser = p.chromium.launch(channel=channel, headless=True)
        except Exception as exc:  # browser not installed
            pytest.skip(f"no {channel} browser: {exc}")
        context = browser.new_context(viewport={"width": 1440, "height": 950}, locale="de-DE")
        page = context.new_page()
        errors: list[str] = []
        page.on("pageerror", lambda exc: errors.append(str(exc)))
        page.on("console", lambda msg: errors.append(msg.text) if msg.type == "error" else None)
        page.on(
            "response", lambda r: errors.append(f"{r.status} {r.url}") if r.status >= 400 else None
        )
        page.errors = errors
        pending: dict[str, float] = {}
        page.on("request", lambda r: pending.__setitem__(r.url, time.monotonic()))
        page.on("requestfinished", lambda r: pending.pop(r.url, None))
        page.on("requestfailed", lambda r: pending.pop(r.url, None))
        page.pending_requests = pending
        yield page
        browser.close()


def shot(page, name: str) -> None:  # noqa: ANN001
    folder = os.environ.get("AIDO_E2E_SCREENSHOTS")
    if folder:
        Path(folder).mkdir(parents=True, exist_ok=True)
        page.screenshot(path=str(Path(folder) / f"{name}.png"), full_page=True)


def test_complete_user_journey(server, page) -> None:  # noqa: ANN001
    base, repo = server
    expect = playwright_api.expect
    main_before = git(repo, "rev-parse", "main")
    page.goto(base + "/")
    # No project yet: the first-start view asks for one.
    try:
        expect(page.get_by_role("heading", name="Erste Schritte")).to_be_visible()
    except AssertionError as exc:
        pending = {
            url: round(time.monotonic() - start, 2) for url, start in page.pending_requests.items()
        }
        raise AssertionError(
            f"{exc}\nBrowser errors: {page.errors}\nPending requests (s): {pending}"
        ) from exc
    page.get_by_label("Ordner eines Git-Projekts (Hauptverzeichnis)").fill(str(repo))
    page.get_by_role("button", name="Registrieren").click()
    expect(page.get_by_role("heading", name="Einstellungen")).to_be_visible()
    shot(page, "01-einstellungen")

    # Settings: test command, no isolation for this trusted fixture, save.
    page.get_by_label("Freigegebener Testbefehl").select_option("python-unittest")
    page.get_by_text("Ohne Isolation", exact=True).click()
    page.get_by_text("Ich vertraue diesem Projekt").click()
    page.get_by_role("button", name="Speichern").click()
    expect(page.get_by_text("Gespeichert (Version")).to_be_visible()

    # Import the downloadable template: preview first, then import.
    page.get_by_role("link", name="Planen & Importieren").click()
    template = page.request.get(base + "/api/templates/aufgaben-vorlage.md").text()
    page.get_by_label("Inhalt", exact=True).fill(template)
    page.get_by_role("button", name="Vorschau").click()
    expect(page.get_by_text("3 Aufgabe(n) werden angelegt")).to_be_visible()
    expect(page.get_by_role("cell", name="wartet auf T1")).to_be_visible()
    shot(page, "02-import-vorschau")
    page.get_by_role("button", name="Importieren").click()
    expect(page.get_by_text("Angelegt: T1, T2, T3")).to_be_visible()

    # Board: T1 ready, T2/T3 waiting.
    page.get_by_role("link", name="Board").click()
    expect(page.locator(".col-ready .task-card")).to_have_count(1)
    expect(page.locator(".col-planned .task-card")).to_have_count(2)
    expect(page.locator(".col-planned").get_by_text("wartet auf T2")).to_be_visible()
    shot(page, "03-board")
    page.locator(".task-card", has_text="Kontakte als CSV").click()
    expect(page.get_by_role("heading", name="Kontakte als CSV speichern und laden")).to_be_visible()
    page.get_by_placeholder("Hinweis, Ergänzung oder Antwort an den Agenten …").fill(
        "Bitte UTF-8 verwenden."
    )
    page.get_by_role("button", name="Senden").click()
    expect(page.get_by_text("mitgegeben")).to_be_visible()
    page.get_by_role("button", name="Details schließen").click()

    # Overview: attention is calm, start the run and wait for the automatic summary.
    page.get_by_role("link", name="Übersicht").click()
    expect(page.get_by_text("Nichts zu tun")).to_be_visible()
    page.get_by_role("button", name="Run starten").click()
    expect(page.get_by_role("heading", name="Run beendet – was ist passiert?")).to_be_visible(
        timeout=60_000
    )
    expect(page.get_by_text("3 von 3 bearbeiteten Aufgaben erledigt")).to_be_visible()
    expect(page.locator(".timeline").get_by_text("Mock-Worker setzt T1 um")).to_be_visible()
    shot(page, "04-uebersicht-nach-run")

    # The only attention item is the decision to transfer the checked work into main.
    expect(
        page.get_by_role("heading", name="Geprüfte Änderungen in main übernehmen?")
    ).to_be_visible()
    assert git(repo, "rev-parse", "main") == main_before
    page.get_by_role("button", name="In main übernehmen").first.click()
    expect(page.get_by_role("dialog")).to_be_visible()
    shot(page, "05-bestaetigung")
    page.get_by_role("dialog").get_by_role("button", name="In main übernehmen").click()
    expect(page.get_by_text("main zeigt jetzt auf")).to_be_visible()
    assert git(repo, "rev-parse", "main") != main_before
    assert (repo / "aido-mock" / "T3.md").is_file()

    # Agents, report, Git clean-up.
    page.get_by_role("link", name="Agenten").click()
    expect(page.locator(".session-item")).to_have_count(6)
    shot(page, "06-agenten")
    page.get_by_role("link", name="Berichte").click()
    expect(page.get_by_role("heading", name="Was ist passiert?")).to_be_visible()
    shot(page, "07-bericht")
    page.get_by_role("link", name="Git").click()
    expect(page.locator(".table").get_by_text("In main übernommen")).to_be_visible()
    shot(page, "08-git")
    page.get_by_role("button", name="Ausgewählte löschen").click()
    page.get_by_role("dialog").get_by_role("button", name="Löschen").click()
    expect(page.get_by_text("Branch(es) gelöscht")).to_be_visible()
    assert git(repo, "branch", "--list", "aido/*") == ""

    # Technical mode shows raw event types.
    page.get_by_role("link", name="Übersicht").click()
    page.get_by_role("button", name="Technisch").click()
    expect(page.locator(".timeline summary").filter(has_text="task_started").first).to_be_visible()
    assert page.errors == [], page.errors
