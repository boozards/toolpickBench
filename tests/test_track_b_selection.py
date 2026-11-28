"""Mocked Track B FastMCP tool-selection & failure-recovery integration test."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from toolpick_eval.extractors.playwright_client import PlaywrightExtractor
from toolpick_eval.mcp_server import RegistryProfile
from toolpick_eval.models import ExtractorResult
from toolpick_eval.report import summarize_track_b
from toolpick_eval.runners.track_b_selection import run_track_b


class _BrokenJinaMock:
    name = "jina"

    async def extract(self, url: str, objective: str = "") -> ExtractorResult:
        # Simulate silent failure: HTTP 200 with stale/loading placeholder
        return ExtractorResult(
            tool_name=self.name,
            url=url,
            ok=True,
            content="Loading pricing plans...",
            http_status=200,
            latency_ms=42.0,
            raw_chars=24,
            est_tokens=6,
        )


class _MockSelector:
    """Picks skewed/first tool on turn 1, then switches to Playwright/delta on turn 2."""

    async def choose_tool(
        self,
        objective: str,
        url: str,
        tool_schemas: list[dict[str, str]],
        prior_attempts: list[dict[str, Any]],
    ) -> tuple[str, str]:
        names = [t["name"] for t in tool_schemas]
        if not prior_attempts:
            # Pick jina (or blinded gamma) first
            for cand in ("extract_with_jina", "web_tool_gamma"):
                if cand in names:
                    return cand, "Initial fast markdown choice."
            return names[0], "Fallback first."
        # Recover by switching to playwright (or blinded delta)
        for cand in ("extract_with_playwright", "web_tool_delta"):
            if cand in names:
                return cand, "Previous attempt returned incomplete placeholder; switching to browser."
        return names[-1], "Switch tool."


@pytest.mark.asyncio
async def test_track_b_fastmcp_blinded_and_recovery(tmp_path: Path) -> None:
    out_file = tmp_path / "track_b.jsonl"
    mock_extractors = {
        "jina": _BrokenJinaMock(),
        "playwright": PlaywrightExtractor(wait_ms=500),
    }
    records = await run_track_b(
        corpus="offline",
        profiles=[RegistryProfile.UNBLINDED_NEUTRAL, RegistryProfile.BLINDED_NEUTRAL],
        selector=_MockSelector(),
        max_turns_per_task=2,
        extractors=mock_extractors,
        output_path=out_file,
    )
    # 12 tasks * 2 profiles = 24 episodes
    assert len(records) == 24
    assert all(r["first_pick_canonical"] == "jina" for r in records)
    assert all(r["switched_tool"] for r in records)
    assert all(r["recovered_after_failure"] for r in records)
    assert all(r["final_passed"] for r in records)

    md = summarize_track_b(records)
    assert "blinded_neutral" in md
    assert "unblinded_neutral" in md
