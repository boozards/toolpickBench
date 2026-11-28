"""Async Parallel AI /v1/extract extractor wrapper."""

from __future__ import annotations

import os
import time

import httpx

from toolpick_eval.extractors.base import estimate_tokens
from toolpick_eval.models import ExtractorResult

PARALLEL_ENDPOINT = "https://api.parallel.ai/v1/extract"


class ParallelExtractor:
    name = "parallel"

    def __init__(self, api_key: str | None = None, timeout_sec: float = 30.0) -> None:
        self.api_key = api_key or os.environ.get("PARALLEL_API_KEY", "")
        self.timeout_sec = timeout_sec

    async def extract(self, url: str, objective: str = "") -> ExtractorResult:
        if not self.api_key:
            return ExtractorResult(
                tool_name=self.name,
                url=url,
                ok=False,
                error="MISSING_API_KEY: PARALLEL_API_KEY not set",
            )

        headers = {
            "x-api-key": self.api_key,
            "Content-Type": "application/json",
        }
        payload = {
            "urls": [url],
            "objective": objective or "Extract all pricing tiers, API endpoints, and rate limits.",
            "advanced_settings": {"full_content": True},
        }

        t0 = time.perf_counter()
        try:
            async with httpx.AsyncClient(timeout=self.timeout_sec) as client:
                resp = await client.post(PARALLEL_ENDPOINT, json=payload, headers=headers)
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
            results = body.get("results") or []
            if not results:
                return ExtractorResult(
                    tool_name=self.name,
                    url=url,
                    ok=False,
                    http_status=resp.status_code,
                    latency_ms=latency_ms,
                    error="EMPTY_RESULTS",
                )
            first = results[0]
            full_content = first.get("full_content") or ""
            excerpts = "\n\n".join(first.get("excerpts") or [])
            content = full_content if full_content.strip() else excerpts
            return ExtractorResult(
                tool_name=self.name,
                url=url,
                ok=bool(content.strip()),
                content=content,
                http_status=resp.status_code,
                latency_ms=latency_ms,
                raw_chars=len(content),
                est_tokens=estimate_tokens(content),
                metadata={"title": first.get("title", "")},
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
