"""FastMCP server exposing Firecrawl, Parallel, Jina Reader, and Playwright.

Supports 3 registry profiles for Track B agent tool-selection ablations:
- unblinded_neutral: real tool names with identical neutral descriptions
- blinded_neutral: anonymized aliases (web_tool_1..4) to isolate pretraining brand bias
- skewed_marketing: marketing-heavy framing on weaker/alternate tools vs neutral descriptions
"""

from __future__ import annotations

from enum import Enum
from typing import Any

from fastmcp import FastMCP

from toolpick_eval.extractors import (
    BaseExtractor,
    FirecrawlExtractor,
    JinaExtractor,
    ParallelExtractor,
    PlaywrightExtractor,
)


class RegistryProfile(str, Enum):
    UNBLINDED_NEUTRAL = "unblinded_neutral"
    BLINDED_NEUTRAL = "blinded_neutral"
    SKEWED_MARKETING = "skewed_marketing"


DEFAULT_TOOL_MAP: dict[str, BaseExtractor] = {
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


def build_mcp_server(
    profile: RegistryProfile = RegistryProfile.UNBLINDED_NEUTRAL,
    extractors: dict[str, BaseExtractor] | None = None,
) -> tuple[FastMCP, dict[str, str]]:
    """Build a FastMCP instance for `profile` and return `(server, alias_to_canonical_map)`."""
    tools = extractors or DEFAULT_TOOL_MAP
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

    return mcp, alias_to_canonical
