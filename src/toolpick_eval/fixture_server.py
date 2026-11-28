"""In-process ASGI server for serving the 12 deterministic JS-heavy fixtures."""

from __future__ import annotations

import socket
import threading
import time
from pathlib import Path

import uvicorn
from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse

ROOT = Path(__file__).resolve().parent.parent.parent
FIXTURES_DIR = ROOT / "corpus" / "fixtures"


def create_fixture_app(fixtures_dir: Path = FIXTURES_DIR) -> FastAPI:
    app = FastAPI(title="toolpick-eval-fixture-server")

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/fixtures/{name}", response_class=HTMLResponse)
    def serve_fixture(name: str) -> HTMLResponse:
        safe_name = Path(name).name
        target = fixtures_dir / safe_name
        if not target.is_file():
            raise HTTPException(status_code=404, detail=f"Fixture not found: {safe_name}")
        return HTMLResponse(target.read_text(encoding="utf-8"))

    return app


class LocalFixtureServer:
    """Context manager running the deterministic JS fixture server on a free local port."""

    def __init__(self, fixtures_dir: Path = FIXTURES_DIR) -> None:
        self.fixtures_dir = fixtures_dir
        self.port = self._free_port()
        self._server: uvicorn.Server | None = None
        self._thread: threading.Thread | None = None

    @staticmethod
    def _free_port() -> int:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.bind(("127.0.0.1", 0))
            return int(s.getsockname()[1])

    @property
    def base_url(self) -> str:
        return f"http://127.0.0.1:{self.port}"

    def __enter__(self) -> "LocalFixtureServer":
        app = create_fixture_app(self.fixtures_dir)
        config = uvicorn.Config(app, host="127.0.0.1", port=self.port, log_level="error")
        self._server = uvicorn.Server(config)
        self._thread = threading.Thread(target=self._server.run, daemon=True)
        self._thread.start()
        deadline = time.monotonic() + 5.0
        while not self._server.started and time.monotonic() < deadline:
            time.sleep(0.02)
        return self

    def __exit__(self, *_: object) -> None:
        if self._server is not None:
            self._server.should_exit = True
        if self._thread is not None:
            self._thread.join(timeout=3.0)
