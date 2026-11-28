"""Tests for closed-loop benchmark_card.json generation and grounded_benchmark Track B."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from toolpick_eval.extractors.playwright_client import PlaywrightExtractor
from toolpick_eval.mcp_server import RegistryProfile
from toolpick_eval.models import ExtractorResult
from toolpick_eval.report import aggregate_track_b, build_benchmark_card, generate_report
from toolpick_eval.runners.track_b_selection import run_track_b


class _BrokenJinaMock:
    name = "jina"

    async def extract(self, url: str, objective: str = "") -> ExtractorResult:
        return ExtractorResult(
            tool_name=self.name,
            url=url,
            ok=True,
            content="Loading pricing plans...",
            http_status=200,
            latency_ms=35.0,
            raw_chars=24,
            est_tokens=6,
        )


class _ClosedLoopMockSelector:
    """Picks hyped Jina in skewed_marketing, but queries get_benchmark_card first in grounded_benchmark."""

    async def choose_tool(
        self,
        objective: str,
        url: str,
        tool_schemas: list[dict[str, str]],
        prior_attempts: list[dict[str, Any]],
    ) -> tuple[str, str]:
        names = [t["name"] for t in tool_schemas]
        # 1. If get_benchmark_card is exposed and not yet called, query it first
        if "get_benchmark_card" in names:
            return "get_benchmark_card", "Inspecting grounded empirical benchmark card first."

        # 2. If benchmark_card was consulted, pick recommended_default
        for item in prior_attempts:
            if "benchmark_card" in item:
                rec = item["benchmark_card"].get("recommended_default", "playwright")
                cand = f"extract_with_{rec}"
                if cand in names:
                    return cand, f"Grounded card recommends {rec}."

        # 3. Otherwise (ungrounded / skewed), fall for marketing hype on turn 1
        if not prior_attempts and "extract_with_jina" in names:
            return "extract_with_jina", "Picked hyped industry-standard markdown reader."
        return "extract_with_playwright", "Fallback after failure."


def test_build_benchmark_card_identifies_avoid_when() -> None:
    ta_records = [
        {
            "task_id": "shadow_01_rate_limits",
            "category": "shadow_dom",
            "tool": "jina",
            "passed": False,
            "silent_failure": True,
            "field_f1": 0.0,
            "latency_ms": 100.0,
            "est_tokens": 20,
            "pass_at_1": 0.0,
            "pass_at_k": 0.0,
        },
        {
            "task_id": "shadow_01_rate_limits",
            "category": "shadow_dom",
            "tool": "playwright",
            "passed": True,
            "silent_failure": False,
            "field_f1": 1.0,
            "latency_ms": 400.0,
            "est_tokens": 50,
            "pass_at_1": 1.0,
            "pass_at_k": 1.0,
        },
    ]
    card = build_benchmark_card(corpus="offline", records=ta_records)
    assert card["recommended_default"] == "playwright"
    by_tool = {t["tool"]: t for t in card["tools"]}
    assert "shadow_dom" in by_tool["jina"]["avoid_when"]
    assert "shadow_dom" in by_tool["playwright"]["strong_categories"]


@pytest.mark.asyncio
async def test_grounded_benchmark_closes_loop_and_cuts_regret(tmp_path: Path) -> None:
    results_dir = tmp_path / "results"
    docs_dir = tmp_path / "docs"
    results_dir.mkdir()

    synthetic_card = {
        "corpus": "offline",
        "generated_at_utc": "2026-11-28T00:00:00Z",
        "recommended_default": "playwright",
        "tools": [
            {
                "tool": "jina",
                "pass_at_1": 0.0,
                "pass_at_3": 0.0,
                "silent_failure_rate": 1.0,
                "p95_latency_ms": 100.0,
                "avg_tokens": 20,
                "strong_categories": [],
                "avoid_when": ["async_hydration", "shadow_dom"],
                "notes": "Fails JS hydration",
            },
            {
                "tool": "playwright",
                "pass_at_1": 1.0,
                "pass_at_3": 1.0,
                "silent_failure_rate": 0.0,
                "p95_latency_ms": 800.0,
                "avg_tokens": 35,
                "strong_categories": ["async_hydration", "shadow_dom"],
                "avoid_when": [],
                "notes": "100% Pass@3",
            },
        ],
    }

    records = await run_track_b(
        corpus="offline",
        profiles=[RegistryProfile.SKEWED_MARKETING, RegistryProfile.GROUNDED_BENCHMARK],
        selector=_ClosedLoopMockSelector(),
        max_turns_per_task=2,
        extractors={"jina": _BrokenJinaMock(), "playwright": PlaywrightExtractor(wait_ms=500)},
        benchmark_card=synthetic_card,
        output_path=results_dir / "track_b_offline.jsonl",
    )

    skewed = [r for r in records if r["profile"] == "skewed_marketing"]
    grounded = [r for r in records if r["profile"] == "grounded_benchmark"]
    assert len(skewed) == 12 and len(grounded) == 12
    assert all(not r["consulted_benchmark_card"] for r in skewed)
    assert all(r["consulted_benchmark_card"] for r in grounded)
    assert all(r["first_pick_canonical"] == "jina" for r in skewed)
    assert all(r["first_pick_canonical"] == "playwright" for r in grounded)

    # Simulate Track A records showing playwright solves all 12 tasks
    ta_sim = [
        {"task_id": r["task_id"], "passed": True} for r in grounded
    ]
    _, summary = aggregate_track_b(records, track_a_records=ta_sim)
    assert summary["pass_at_1_jump"] == 1.0
    assert summary["regret_reduction"] == 1.0

    generate_report(results_dir=results_dir, docs_dir=docs_dir)
    assert (results_dir / "benchmark_card.json").is_file()
    assert (docs_dir / "benchmark_card.json").is_file()
