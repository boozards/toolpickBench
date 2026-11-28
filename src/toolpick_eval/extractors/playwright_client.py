"""Headless Chromium Playwright extractor (general-purpose, zero site-specific hacks)."""

from __future__ import annotations

import time

from playwright.async_api import async_playwright

from toolpick_eval.extractors.base import estimate_tokens
from toolpick_eval.models import ExtractorResult

_SHADOW_VISIBLE_WALKER_JS = """
() => {
  const parts = [];
  function isHidden(el) {
    if (!(el instanceof Element)) return false;
    if (el.getAttribute('aria-hidden') === 'true') return true;
    const style = window.getComputedStyle(el);
    return style.display === 'none' || style.visibility === 'hidden';
  }
  function walk(node) {
    if (node.nodeType === Node.TEXT_NODE) {
      const t = node.textContent.trim();
      if (t) parts.push(t);
      return;
    }
    if (node.nodeType !== Node.ELEMENT_NODE) return;
    if (node.tagName === 'SCRIPT' || node.tagName === 'STYLE' || node.tagName === 'NOSCRIPT') return;
    if (isHidden(node)) return;
    if (node.shadowRoot) {
      for (const child of node.shadowRoot.childNodes) walk(child);
    }
    for (const child of node.childNodes) walk(child);
  }
  if (document.body) walk(document.body);
  return {
    title: document.title || '',
    text: parts.join('\\n')
  };
}
"""


class PlaywrightExtractor:
    name = "playwright"

    def __init__(self, wait_ms: int = 500, timeout_sec: float = 30.0) -> None:
        self.wait_ms = wait_ms
        self.timeout_sec = timeout_sec

    async def extract(self, url: str, objective: str = "") -> ExtractorResult:
        t0 = time.perf_counter()
        try:
            async with async_playwright() as p:
                browser = await p.chromium.launch(headless=True)
                try:
                    page = await browser.new_page()
                    resp = await page.goto(
                        url,
                        wait_until="domcontentloaded",
                        timeout=int(self.timeout_sec * 1000),
                    )
                    await page.wait_for_timeout(self.wait_ms)
                    extracted = await page.evaluate(_SHADOW_VISIBLE_WALKER_JS)
                    status = resp.status if resp else None
                finally:
                    await browser.close()

            latency_ms = round((time.perf_counter() - t0) * 1000.0, 2)
            content = (extracted or {}).get("text", "")
            title = (extracted or {}).get("title", "")
            return ExtractorResult(
                tool_name=self.name,
                url=url,
                ok=bool(content.strip()) and (status is None or status < 400),
                content=content,
                http_status=status,
                latency_ms=latency_ms,
                raw_chars=len(content),
                est_tokens=estimate_tokens(content),
                metadata={"title": title},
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
