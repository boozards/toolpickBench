"""Tests for FastAPI dashboard endpoints and static GitHub Pages docs/index.html export."""

from __future__ import annotations

import json
from pathlib import Path

from fastapi.testclient import TestClient

from toolpick_eval.report import generate_report
from toolpick_eval.web import create_web_app


def test_web_dashboard_and_results_endpoint() -> None:
    app = create_web_app()
    client = TestClient(app)

    r_html = client.get("/")
    assert r_html.status_code == 200
    assert "toolpick-eval" in r_html.text

    r_api = client.get("/api/results")
    assert r_api.status_code == 200
    data = r_api.json()
    assert "offline" in data and "live" in data


def test_static_docs_index_html_export(tmp_path: Path) -> None:
    results_dir = tmp_path / "results"
    docs_dir = tmp_path / "docs"
    results_dir.mkdir()

    (results_dir / "track_a_offline.jsonl").write_text(
        json.dumps({
            "track": "A",
            "corpus": "offline",
            "task_id": "t1",
            "category": "async_hydration",
            "tool": "playwright",
            "run_idx": 1,
            "ok": True,
            "passed": True,
            "stage_reached": 5,
            "silent_failure": False,
            "failure_mode": "NONE",
            "field_f1": 1.0,
            "latency_ms": 120.0,
            "est_tokens": 50,
            "pass_at_1": 1.0,
            "pass_at_k": 1.0,
        }) + "\n",
        encoding="utf-8",
    )

    report_path = generate_report(results_dir=results_dir, docs_dir=docs_dir)
    assert report_path.is_file()
    html_out = docs_dir / "index.html"
    assert html_out.is_file()
    text = html_out.read_text(encoding="utf-8")
    assert "/*__EMBEDDED_JSON__*/null" not in text
    assert '"best_tool": "playwright"' in text
