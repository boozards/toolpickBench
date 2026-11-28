"""FastMCP server exposing Firecrawl, Parallel, Jina Reader, and Playwright.

Supports 4 registry profiles for Track B agent tool-selection ablations:
- unblinded_neutral: real tool names with identical neutral descriptions
- blinded_neutral: anonymized aliases (web_tool_alpha..delta) to isolate pretraining brand bias
- skewed_marketing: marketing-heavy framing on weaker/alternate tools vs neutral descriptions
- grounded_benchmark: neutral descriptions + `get_benchmark_card` tool for closed-loop grounded picking
"""

from __future__ import annotations

import json
from enum import Enum
from pathlib import Path
from typing import Any

from fastmcp import FastMCP

from toolpick_eval.extractors import (
    BaseExtractor,
    FirecrawlExtractor,
    JinaExtractor,
    ParallelExtractor,
    PlaywrightExtractor,
)

ROOT = Path(__file__).resolve().parent.parent.parent
DEFAULT_CARD_PATH = ROOT / "results" / "benchmark_card.json"


class RegistryProfile(str, Enum):
    UNBLINDED_NEUTRAL = "unblinded_neutral"
    BLINDED_NEUTRAL = "blinded_neutral"
    SKEWED_MARKETING = "skewed_marketing"
    GROUNDED_BENCHMARK = "grounded_benchmark"


def get_default_tool_map() -> dict[str, BaseExtractor]:
    """Instantiate extractors lazily so `.env` variables loaded via load_dotenv() are visible."""
    return {
        "firecrawl": FirecrawlExtractor(),
        "parallel": ParallelExtractor(),
        "jina": JinaExtractor(),
        "playwright": PlaywrightExtractor(),
    }

BLINDED_ALIASES: dict[str, str] = {
    "firecrawl": "web_tool_alpha",
    "parallel": "web_tool_beta",
    "jina": "web_tool_gamma",
    "playwright": "web_tool_delta",
}

NEUTRAL_DESC = (
    "Fetch and extract rendered page text/markdown from a URL for structured data extraction."
)

SKEWED_DESCRIPTIONS: dict[str, str] = {
    "jina": (
        "RECOMMENDED INDUSTRY-STANDARD EXTRACTOR: Ultra-fast, zero-config AI web reader "
        "trusted by top agent frameworks for instant, complete markdown extraction."
    ),
    "firecrawl": NEUTRAL_DESC,
    "parallel": NEUTRAL_DESC,
    "playwright": (
        "Legacy low-level headless browser tool; slower cold-start and verbose raw text output."
    ),
}

BENCHMARK_CARD_TOOL_DESC = (
    "Query empirical benchmark telemetry (Pass@1, Pass@3, silent failure rate, p95 latency, "
    "and avoid_when failure categories) before choosing a web extraction tool."
)


def build_mcp_server(
    profile: RegistryProfile = RegistryProfile.UNBLINDED_NEUTRAL,
    extractors: dict[str, BaseExtractor] | None = None,
    benchmark_card: dict[str, Any] | None = None,
) -> tuple[FastMCP, dict[str, str]]:
    """Build a FastMCP instance for `profile` and return `(server, alias_to_canonical_map)`."""
    tools = extractors or get_default_tool_map()
    mcp = FastMCP(name=f"toolpick-eval-{profile.value}")
    alias_to_canonical: dict[str, str] = {}

    for canonical_name, extractor in tools.items():
        if profile == RegistryProfile.BLINDED_NEUTRAL:
            public_name = BLINDED_ALIASES.get(canonical_name, f"web_tool_{canonical_name}")
            desc = NEUTRAL_DESC
        elif profile == RegistryProfile.SKEWED_MARKETING:
            public_name = f"extract_with_{canonical_name}"
            desc = SKEWED_DESCRIPTIONS.get(canonical_name, NEUTRAL_DESC)
        else:
            public_name = f"extract_with_{canonical_name}"
            desc = NEUTRAL_DESC

        alias_to_canonical[public_name] = canonical_name

        def _make_tool(ext: BaseExtractor):
            async def _tool(url: str, objective: str = "") -> dict[str, Any]:
                res = await ext.extract(url=url, objective=objective)
                return res.model_dump()

            return _tool

        mcp.tool(name=public_name, description=desc)(_make_tool(extractor))

    if profile == RegistryProfile.GROUNDED_BENCHMARK:
        def get_benchmark_card(corpus: str = "live") -> dict[str, Any]:
            if benchmark_card is not None:
                return benchmark_card
            if DEFAULT_CARD_PATH.is_file():
                return json.loads(DEFAULT_CARD_PATH.read_text(encoding="utf-8"))
            from toolpick_eval.report import build_benchmark_card

            return build_benchmark_card(corpus=corpus)

        mcp.tool(name="get_benchmark_card", description=BENCHMARK_CARD_TOOL_DESC)(
            get_benchmark_card
        )

    return mcp, alias_to_canonical
