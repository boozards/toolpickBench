"""Lightweight FastAPI dashboard + SSE runner for toolpick-eval."""

from __future__ import annotations

import asyncio
import json
import uuid
from pathlib import Path
from typing import Any

import uvicorn
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse, StreamingResponse
from pydantic import BaseModel

from toolpick_eval.report import (
    TEMPLATE_PATH,
    build_benchmark_card,
    compute_dashboard_payload,
    generate_report,
)
from toolpick_eval.runners.track_a_extraction import run_track_a
from toolpick_eval.runners.track_b_selection import run_track_b


class RunRequest(BaseModel):
    track: str = "a"
    corpus: str = "offline"
    runs: int = 3


_JOBS: dict[str, asyncio.Queue[dict[str, Any] | None]] = {}


def create_web_app() -> FastAPI:
    load_dotenv()
    app = FastAPI(title="toolpick-eval Dashboard")

    @app.get("/", response_class=HTMLResponse)
    def index() -> HTMLResponse:
        return HTMLResponse(TEMPLATE_PATH.read_text(encoding="utf-8"))

    @app.get("/api/results")
    def get_results() -> dict[str, Any]:
        return compute_dashboard_payload()

    @app.get("/api/benchmark-card")
    def get_benchmark_card_endpoint(corpus: str = "live") -> dict[str, Any]:
        return build_benchmark_card(corpus=corpus)

    @app.post("/api/run")
    async def trigger_run(req: RunRequest) -> dict[str, str]:
        if req.track not in {"a", "b", "all"} or req.corpus not in {"offline", "live"}:
            raise HTTPException(status_code=400, detail="Invalid track or corpus")
        job_id = uuid.uuid4().hex[:10]
        q: asyncio.Queue[dict[str, Any] | None] = asyncio.Queue()
        _JOBS[job_id] = q

        async def _worker() -> None:
            try:
                if req.track in {"a", "all"}:
                    await q.put({"status": "running", "message": f"Running Track A ({req.corpus}, k={req.runs})..."})
                    recs_a = await run_track_a(corpus=req.corpus, runs=req.runs)
                    await q.put({"status": "running", "message": f"Track A finished ({len(recs_a)} records)."})
                if req.track in {"b", "all"}:
                    await q.put({"status": "running", "message": f"Running Track B ({req.corpus})..."})
                    recs_b = await run_track_b(corpus=req.corpus)
                    await q.put({"status": "running", "message": f"Track B finished ({len(recs_b)} episodes)."})
                generate_report()
                await q.put({"status": "done", "message": "Report & docs/index.html updated."})
            except Exception as exc:
                await q.put({"status": "error", "message": f"{type(exc).__name__}: {exc}"})
            finally:
                await q.put(None)

        asyncio.create_task(_worker())
        return {"job_id": job_id}

    @app.get("/api/events/{job_id}")
    async def stream_events(job_id: str) -> StreamingResponse:
        q = _JOBS.get(job_id)
        if q is None:
            raise HTTPException(status_code=404, detail="Unknown job_id")

        async def _gen():
            while True:
                item = await q.get()
                if item is None:
                    break
                yield f"data: {json.dumps(item)}\n\n"

        return StreamingResponse(_gen(), media_type="text/event-stream")

    return app


def main() -> None:
    app = create_web_app()
    uvicorn.run(app, host="127.0.0.1", port=8765)


if __name__ == "__main__":
    main()
