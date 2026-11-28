"""Deterministic structured parser (for offline corpus) + optional Gemini JSON normalizer."""

from __future__ import annotations

import json
import os
import re
from typing import Any

from toolpick_eval.models import ExtractedPayload, TaskSpec


def _parse_price(cell: str) -> float | None:
    cleaned = cell.strip()
    if not cleaned or cleaned.lower() in {"custom", "unlimited", "n/a", "-"}:
        return None
    m = re.search(r"\$?([0-9]+(?:\.[0-9]+)?)", cleaned)
    return float(m.group(1)) if m else None


def _parse_rpm(cell: str) -> int | None:
    cleaned = cell.strip().lower()
    if not cleaned or "unlimited" in cleaned or "custom" in cleaned:
        return None
    m = re.search(r"([0-9]+)\s*rpm", cleaned)
    if m:
        return int(m.group(1))
    m2 = re.search(r"^([0-9]+)$", cleaned)
    return int(m2.group(1)) if m2 else None


def _extract_table_rows_from_text(content: str) -> list[list[str]]:
    """Extract rows from markdown tables OR line-grouped Playwright DOM text."""
    rows: list[list[str]] = []
    for line in content.splitlines():
        stripped = line.strip()
        if "|" in stripped and not re.match(r"^\|?[\s\-:|]+\|?$", stripped):
            cells = [c.strip() for c in stripped.strip("|").split("|")]
            if len(cells) >= 3:
                rows.append(cells)
    if rows:
        return rows

    # Fallback: line-by-line Playwright text (header + 4-col or 5-col cell groups)
    lines = [ln.strip() for ln in content.splitlines() if ln.strip()]
    # Detect pricing or endpoint rows by pattern
    i = 0
    while i < len(lines):
        tok = lines[i]
        if tok in {"GET", "POST", "PUT", "DELETE", "PATCH"} and i + 3 < len(lines):
            rows.append(lines[i : i + 4])
            i += 4
            continue
        if (
            i + 3 < len(lines)
            and (lines[i + 1].startswith("$") or lines[i + 1] == "Custom")
            and (lines[i + 2].startswith("$") or lines[i + 2] == "Custom")
        ):
            # Check for optional 5th notes column
            if i + 4 < len(lines) and not (
                lines[i + 4].startswith("$")
                or (i + 5 < len(lines) and (lines[i + 5].startswith("$") or lines[i + 5] == "Custom"))
            ):
                rows.append(lines[i : i + 5])
                i += 5
            else:
                rows.append(lines[i : i + 4])
                i += 4
            continue
        i += 1
    return rows


def parse_deterministic(task: TaskSpec, content: str) -> dict[str, Any]:
    """Parse markdown or rendered text into ExtractedPayload deterministically (zero LLM variance)."""
    rows = _extract_table_rows_from_text(content)
    tiers: list[dict[str, Any]] = []
    endpoints: list[dict[str, Any]] = []
    title = ""
    for line in content.splitlines():
        s = line.strip().lstrip("#").strip()
        if s:
            title = s
            break

    for row in rows:
        head = row[0].strip()
        if head.lower() in {"plan", "tier", "method"}:
            continue
        if head.upper() in {"GET", "POST", "PUT", "DELETE", "PATCH"} and len(row) >= 4:
            rpm = _parse_rpm(row[2])
            if rpm is None:
                continue
            endpoints.append({
                "method": head.upper(),
                "path": row[1].strip(),
                "rate_limit_rpm": rpm,
                "auth_required": row[3].strip().lower() == "true",
            })
        elif len(row) >= 4:
            notes = row[4].strip() if len(row) >= 5 else ""
            if "unlimited" in row[3].lower() and "unlimited" not in notes.lower():
                notes = f"Unlimited; {notes}".strip("; ")
            tiers.append({
                "name": head,
                "monthly_price_usd": _parse_price(row[1]),
                "annual_price_usd": _parse_price(row[2]),
                "requests_per_min": _parse_rpm(row[3]),
                "notes": notes,
            })

    return {
        "task_id": task.task_id,
        "page_title": title or task.task_id,
        "tiers": tiers,
        "endpoints": endpoints,
    }


def _gemini_safe_schema(schema: dict[str, Any]) -> dict[str, Any]:
    """Strip JSON Schema keys (e.g. additionalProperties) rejected by Gemini response_schema."""
    cleaned: dict[str, Any] = {}
    for k, v in schema.items():
        if k == "additionalProperties":
            continue
        if isinstance(v, dict):
            cleaned[k] = _gemini_safe_schema(v)
        elif isinstance(v, list):
            cleaned[k] = [_gemini_safe_schema(i) if isinstance(i, dict) else i for i in v]
        else:
            cleaned[k] = v
    return cleaned


def parse_live_heuristic(task: TaskSpec, content: str) -> dict[str, Any]:
    """Deterministic fallback parser for live SaaS pricing/API docs (zero LLM quota)."""
    base = parse_deterministic(task, content)
    if base["tiers"] or base["endpoints"]:
        return base

    tiers: list[dict[str, Any]] = []
    seen_names: set[str] = set()
    tier_keywords = (
        "free", "hobby", "starter", "launch", "standard", "growth",
        "pro", "team", "scale", "business", "enterprise", "paid",
    )
    lines = [ln.strip() for ln in content.splitlines() if ln.strip()]
    for idx, line in enumerate(lines):
        low = line.lower().lstrip("#*- ").strip()
        for kw in tier_keywords:
            if low == kw or low.startswith(f"{kw} ") or low.startswith(f"{kw}:"):
                window = " ".join(lines[idx : idx + 5])
                m = re.search(r"\$([0-9]+(?:\.[0-9]+)?)", window)
                price = float(m.group(1)) if m else (0.0 if kw == "free" else None)
                if kw not in seen_names:
                    seen_names.add(kw)
                    tiers.append({
                        "name": kw.title(),
                        "monthly_price_usd": price,
                        "annual_price_usd": None,
                        "requests_per_min": None,
                        "notes": window[:120],
                    })
                break

    base["tiers"] = tiers
    return base


def parse_with_gemini(task: TaskSpec, content: str, model: str | None = None) -> dict[str, Any] | None:
    """Use Gemini structured output to normalize messy live-web markdown into ExtractedPayload."""
    api_key = os.environ.get("GEMINI_API_KEY", "")
    if not api_key or not content.strip():
        return None
    from google import genai

    client = genai.Client(api_key=api_key)
    model_name = model or os.environ.get("GEMINI_MODEL", "gemini-3.8-flash")
    prompt = (
        f"Task ID: {task.task_id}\n"
        f"Objective: {task.objective}\n\n"
        "Extract ONLY facts explicitly present in the content below. "
        "Do NOT invent or guess missing prices or endpoints.\n\n"
        f"CONTENT:\n{content[:20000]}"
    )
    import time

    resp = None
    for attempt in range(3):
        try:
            resp = client.models.generate_content(
                model=model_name,
                contents=prompt,
                config={
                    "response_mime_type": "application/json",
                    "response_schema": _gemini_safe_schema(ExtractedPayload.model_json_schema()),
                    "temperature": 0.0,
                },
            )
            break
        except Exception as exc:
            msg = str(exc)
            if attempt < 2 and ("503" in msg or "429" in msg or "UNAVAILABLE" in msg or "RESOURCE_EXHAUSTED" in msg):
                time.sleep(2 ** (attempt + 1))
                continue
            raise
    if resp is None or not resp.text:
        return None
    data = json.loads(resp.text)
    data["task_id"] = task.task_id
    return data
