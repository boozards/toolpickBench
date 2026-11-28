"""Extractor backends for Firecrawl, Parallel, Jina Reader, and Playwright."""

from toolpick_eval.extractors.base import BaseExtractor, estimate_tokens
from toolpick_eval.extractors.firecrawl_client import FirecrawlExtractor
from toolpick_eval.extractors.jina_client import JinaExtractor
from toolpick_eval.extractors.parallel_client import ParallelExtractor
from toolpick_eval.extractors.playwright_client import PlaywrightExtractor

__all__ = [
    "BaseExtractor",
    "FirecrawlExtractor",
    "JinaExtractor",
    "ParallelExtractor",
    "PlaywrightExtractor",
    "estimate_tokens",
]
