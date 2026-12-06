"""Browser journeys: the built frontend (frontend/dist) served by the real API on a local port.

No network and no Azure: fake embedder and a scripted model (`make_runtime`). Run them alone:

    cd backend && EKI_E2E=1 pytest -q -c pyproject.toml ../tests/e2e

They skip without EKI_E2E=1, without Playwright (`pip install -e "backend[e2e]"`, then
`playwright install chromium`) or without a built frontend (`cd frontend && npm run build`).
Set EKI_E2E_SCREENSHOTS=<dir> to keep a timestamped screenshot of each step (acceptance evidence).
"""

import os
import socket
import threading
import time
from collections.abc import Callable, Iterator
from datetime import datetime
from pathlib import Path

import pytest

FRONTEND_DIST = Path(__file__).resolve().parents[2] / "frontend" / "dist"


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


@pytest.fixture
def serve(api_env) -> Iterator[Callable]:
    """serve(runtime) -> base URL of a running API + frontend; every server stops after the test."""
    import uvicorn
    from eki.api.app import create_app
    from eki.api.settings import ApiSettings

    servers: list[tuple[uvicorn.Server, threading.Thread]] = []

    def start(runtime) -> str:
        app = create_app(
            runtime=runtime,
            api_settings=ApiSettings(_env_file=None, frontend_dir=FRONTEND_DIST),
        )
        port = _free_port()
        server = uvicorn.Server(
            uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning")
        )
        thread = threading.Thread(target=server.run, daemon=True)
        thread.start()
        deadline = time.monotonic() + 15
        while not server.started:
            if time.monotonic() > deadline or not thread.is_alive():
                raise RuntimeError("the test server did not start")
            time.sleep(0.05)
        servers.append((server, thread))
        return f"http://127.0.0.1:{port}"

    yield start
    for server, thread in servers:
        server.should_exit = True
        thread.join(timeout=10)


@pytest.fixture
def snap(request) -> Callable:
    """snap(page, step): timestamped full-page screenshot when EKI_E2E_SCREENSHOTS is set."""
    target = os.environ.get("EKI_E2E_SCREENSHOTS")

    def take(page, step: str) -> None:
        if not target:
            return
        folder = Path(target)
        folder.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        page.screenshot(
            path=folder / f"{stamp}_{request.node.name}_{step}.png", full_page=True
        )

    return take
