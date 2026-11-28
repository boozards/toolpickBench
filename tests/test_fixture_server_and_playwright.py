"""End-to-end deterministic corpus & Playwright verification against LocalFixtureServer."""

from __future__ import annotations

from pathlib import Path

import httpx
import pytest

from toolpick_eval.extractor_parser import parse_deterministic
from toolpick_eval.extractors.playwright_client import PlaywrightExtractor
from toolpick_eval.fixture_server import LocalFixtureServer
from toolpick_eval.runners.track_a_extraction import load_tasks
from toolpick_eval.verifier import load_and_purge_oracles, verify_extraction

ROOT = Path(__file__).resolve().parent.parent


def test_raw_http_fails_hydration_while_playwright_passes_all_12() -> None:
    oracles = load_and_purge_oracles(ROOT / "corpus" / "oracle_specs", purge=False)
    assert len(oracles) == 12

    with LocalFixtureServer() as srv:
        tasks = load_tasks("offline", server_base_url=srv.base_url)
        # Confirm raw HTTP (stripping <script>/<style> without JS execution) hits hydration trap
        raw_resp = httpx.get(tasks[0].url, timeout=5.0)
        assert raw_resp.status_code == 200
        import re
        no_js_html = re.sub(r"<(script|style)[^>]*>.*?</\1>", "", raw_resp.text, flags=re.S | re.I)
        assert "Loading pricing plans" in no_js_html
        assert "$29" not in no_js_html


@pytest.mark.asyncio
async def test_playwright_passes_all_12_deterministic_tasks() -> None:
    oracles = load_and_purge_oracles(ROOT / "corpus" / "oracle_specs", purge=False)
    ext = PlaywrightExtractor(wait_ms=500)

    with LocalFixtureServer() as srv:
        tasks = load_tasks("offline", server_base_url=srv.base_url)
        for task in tasks:
            res = await ext.extract(task.url, objective=task.objective)
            assert res.ok, f"Playwright failed on {task.task_id}: {res.error}"
            parsed = parse_deterministic(task, res.content)
            ver = verify_extraction(task, res, parsed, oracle=oracles[task.task_id])
            assert ver.passed, (
                f"{task.task_id} failed at stage {ver.stage_reached} ({ver.failure_mode}): {ver.details}"
            )
