"""Async Jina Reader (r.jina.ai) extractor wrapper."""

from __future__ import annotations

import os
import time

import httpx

from toolpick_eval.extractors.base import estimate_tokens
from toolpick_eval.models import ExtractorResult


class JinaExtractor:
    name = "jina"

    def __init__(self, api_key: str | None = None, timeout_sec: float = 30.0) -> None:
        self.api_key = api_key or os.environ.get("JINA_API_KEY", "")
        self.timeout_sec = timeout_sec

    async def extract(self, url: str, objective: str = "") -> ExtractorResult:
        headers = {"Accept": "text/plain"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"

        target = f"https://r.jina.ai/{url}"
        t0 = time.perf_counter()
        try:
            async with httpx.AsyncClient(timeout=self.timeout_sec, follow_redirects=True) as client:
                resp = await client.get(target, headers=headers)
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
            content = resp.text or ""
            return ExtractorResult(
                tool_name=self.name,
                url=url,
                ok=bool(content.strip()),
                content=content,
                http_status=resp.status_code,
                latency_ms=latency_ms,
                raw_chars=len(content),
                est_tokens=estimate_tokens(content),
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
