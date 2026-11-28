"""Async Firecrawl /v1/scrape extractor wrapper."""

from __future__ import annotations

import os
import time

import httpx

from toolpick_eval.extractors.base import estimate_tokens
from toolpick_eval.models import ExtractorResult

FIRECRAWL_ENDPOINT = "https://api.firecrawl.dev/v1/scrape"


class FirecrawlExtractor:
    name = "firecrawl"

    def __init__(self, api_key: str | None = None, timeout_sec: float = 30.0) -> None:
        self.api_key = api_key or os.environ.get("FIRECRAWL_API_KEY", "")
        self.timeout_sec = timeout_sec

    async def extract(self, url: str, objective: str = "") -> ExtractorResult:
        if not self.api_key:
            return ExtractorResult(
                tool_name=self.name,
                url=url,
                ok=False,
                error="MISSING_API_KEY: FIRECRAWL_API_KEY not set",
            )

        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }
        payload = {
            "url": url,
            "formats": ["markdown"],
            "onlyMainContent": True,
            "waitFor": 500,
        }

        t0 = time.perf_counter()
        try:
            async with httpx.AsyncClient(timeout=self.timeout_sec) as client:
                resp = await client.post(FIRECRAWL_ENDPOINT, json=payload, headers=headers)
            latency_ms = round((time.perf_counter() - t0) * 1000.0, 2)
            if resp.status_code != 200:
                return ExtractorResult(
                    tool_name=self.name,
                    url=url,
                    ok=False,
                    http_status=resp.status_code,
                    latency_ms=latency_ms,
                    error=f"HTTP_{resp.status_code}: {resp.text[:300]}",
                )
            body = resp.json()
            data = body.get("data") or {}
            content = data.get("markdown") or ""
            return ExtractorResult(
                tool_name=self.name,
                url=url,
                ok=bool(body.get("success", True)) and bool(content.strip()),
                content=content,
                http_status=resp.status_code,
                latency_ms=latency_ms,
                raw_chars=len(content),
                est_tokens=estimate_tokens(content),
                metadata={"title": (data.get("metadata") or {}).get("title", "")},
            )
        except Exception as exc:
            latency_ms = round((time.perf_counter() - t0) * 1000.0, 2)
            return ExtractorResult(
                tool_name=self.name,
                url=url,
                ok=False,
                latency_ms=latency_ms,
                error=f"{type(exc).__name__}: {exc}",
            )
