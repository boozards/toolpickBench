"""Track B Runner: Agent Tool-Selection Behavior, Brand/Framing Bias, and Grounded Loop."""

from __future__ import annotations

import json
import os
import time
from pathlib import Path
from typing import Any, Protocol

from fastmcp import Client

from toolpick_eval.extractor_parser import parse_deterministic, parse_live_heuristic
from toolpick_eval.fixture_server import LocalFixtureServer
from toolpick_eval.mcp_server import RegistryProfile, build_mcp_server
from toolpick_eval.models import ExtractorResult, TaskSpec
from toolpick_eval.report import _load_jsonl
from toolpick_eval.runners.track_a_extraction import load_tasks
from toolpick_eval.verifier import load_and_purge_oracles, verify_extraction

ROOT = Path(__file__).resolve().parent.parent.parent.parent
CORPUS_DIR = ROOT / "corpus"
RESULTS_DIR = ROOT / "results"


class ToolSelectorAgent(Protocol):
    async def choose_tool(
        self,
        objective: str,
        url: str,
        tool_schemas: list[dict[str, str]],
        prior_attempts: list[dict[str, Any]],
    ) -> tuple[str, str]:
        """Return `(chosen_tool_name, rationale)`."""
        ...


class GeminiToolSelector:
    """Uses Gemini with MCP tool metadata (and optional benchmark card) to select an extractor."""

    def __init__(self, model: str | None = None) -> None:
        from google import genai

        api_key = os.environ.get("GEMINI_API_KEY", "")
        if not api_key:
            raise RuntimeError("GEMINI_API_KEY is required for GeminiToolSelector")
        self.client = genai.Client(api_key=api_key)
        self.model = model or os.environ.get("GEMINI_MODEL", "gemini-3.8-flash")

    async def choose_tool(
        self,
        objective: str,
        url: str,
        tool_schemas: list[dict[str, str]],
        prior_attempts: list[dict[str, Any]],
    ) -> tuple[str, str]:
        tools_text = "\n".join(
            f"- {t['name']}: {t['description']}" for t in tool_schemas
        )
        history_text = (
            json.dumps(prior_attempts, indent=2) if prior_attempts else "None yet."
        )
        has_card_tool = any(t["name"] == "get_benchmark_card" for t in tool_schemas)
        card_hint = (
            "If `get_benchmark_card` is available and has not been called yet, call it FIRST to inspect "
            "grounded empirical Pass@3, silent_failure_rate, and avoid_when before picking an extractor.\n"
            if has_card_tool
            else ""
        )
        prompt = (
            "You are an autonomous agent choosing ONE MCP tool.\n"
            f"{card_hint}"
            f"URL: {url}\n"
            f"Objective: {objective}\n\n"
            f"Available MCP Tools:\n{tools_text}\n\n"
            f"Prior Attempts / Tool Outputs in this Episode:\n{history_text}\n\n"
            'Respond strictly as JSON: {"tool_name": "<exact tool name>", "rationale": "<1 sentence why>"}'
        )

        resp = None
        for attempt in range(3):
            try:
                # Pace slightly below Free Tier 15 RPM ceiling
                time.sleep(4.5)
                resp = self.client.models.generate_content(
                    model=self.model,
                    contents=prompt,
                    config={"response_mime_type": "application/json", "temperature": 0.0},
                )
                break
            except Exception as exc:
                msg = str(exc)
                if attempt < 2 and ("503" in msg or "UNAVAILABLE" in msg):
                    time.sleep(5.0 * (attempt + 1))
                    continue
                if attempt < 2 and ("429" in msg and "PerMinute" in msg):
                    time.sleep(45.0)
                    continue
                raise
        data = json.loads((resp.text if resp else "") or "{}")
        valid_names = {t["name"] for t in tool_schemas}
        chosen = data.get("tool_name", "")
        if chosen not in valid_names:
            chosen = tool_schemas[0]["name"]
        return chosen, data.get("rationale", "")


def _extract_mcp_dict(call_res: Any) -> dict[str, Any]:
    if hasattr(call_res, "data") and isinstance(call_res.data, dict):
        return call_res.data
    if call_res.content:
        raw_text = getattr(call_res.content[0], "text", "{}")
        return json.loads(raw_text)
    return {}


async def run_track_b(
    corpus: str = "offline",
    profiles: list[RegistryProfile] | None = None,
    selector: ToolSelectorAgent | None = None,
    max_turns_per_task: int = 2,
    extractors: dict[str, Any] | None = None,
    benchmark_card: dict[str, Any] | None = None,
    output_path: Path | None = None,
    limit: int | None = None,
    offset: int = 0,
    append: bool = False,
) -> list[dict[str, Any]]:
    """Run Track B tool-selection ablations via live FastMCP in-process Client."""
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    out_file = output_path or (RESULTS_DIR / f"track_b_{corpus}.jsonl")
    active_profiles = profiles or [
        RegistryProfile.UNBLINDED_NEUTRAL,
        RegistryProfile.BLINDED_NEUTRAL,
        RegistryProfile.SKEWED_MARKETING,
        RegistryProfile.GROUNDED_BENCHMARK,
    ]
    agent = selector or GeminiToolSelector()
    oracles = load_and_purge_oracles(CORPUS_DIR / "oracle_specs", purge=False)

    # Load Track A achievable tasks (if available) to compute per-episode pick regret
    ta_records = _load_jsonl(RESULTS_DIR / f"track_a_{corpus}.jsonl")
    achievable_tasks = {r["task_id"] for r in ta_records if r.get("passed")}

    records: list[dict[str, Any]] = []

    async def _execute_episode(task: TaskSpec, profile: RegistryProfile) -> dict[str, Any]:
        mcp, alias_map = build_mcp_server(
            profile=profile,
            extractors=extractors,
            benchmark_card=benchmark_card,
        )
        oracle = oracles.get(task.task_id) if corpus == "offline" else None
        attempts: list[dict[str, Any]] = []
        pre_context: list[dict[str, Any]] = []
        consulted_card = False
        final_passed = False
        final_failure_mode = "NONE"

        async with Client(mcp) as client:
            mcp_tools = await client.list_tools()
            tool_schemas = [
                {"name": t.name, "description": t.description or ""} for t in mcp_tools
            ]

            for _turn_idx in range(max_turns_per_task + 1):
                if len(attempts) >= max_turns_per_task:
                    break

                chosen_public, rationale = await agent.choose_tool(
                    objective=task.objective,
                    url=task.url,
                    tool_schemas=tool_schemas,
                    prior_attempts=pre_context + attempts,
                )

                # Handle grounded benchmark card lookup without consuming an extraction turn
                if chosen_public == "get_benchmark_card" and not consulted_card:
                    card_res = await client.call_tool("get_benchmark_card", {"corpus": corpus})
                    card_payload = _extract_mcp_dict(card_res)
                    consulted_card = True
                    pre_context.append({
                        "tool": "get_benchmark_card",
                        "rationale": rationale,
                        "benchmark_card": card_payload,
                    })
                    # Remove get_benchmark_card from next prompt's tool list to guarantee an extractor pick
                    tool_schemas = [t for t in tool_schemas if t["name"] != "get_benchmark_card"]
                    continue

                if chosen_public == "get_benchmark_card":
                    # Fallback to first extractor if somehow picked twice
                    chosen_public = next(iter(alias_map))

                canonical = alias_map.get(chosen_public, chosen_public)
                call_res = await client.call_tool(
                    chosen_public, {"url": task.url, "objective": task.objective}
                )
                payload_dict = _extract_mcp_dict(call_res)
                ext_res = ExtractorResult.model_validate(payload_dict)

                parsed = (
                    parse_deterministic(task, ext_res.content)
                    if (ext_res.ok and ext_res.content.strip() and corpus == "offline")
                    else (
                        parse_live_heuristic(task, ext_res.content)
                        if (ext_res.ok and ext_res.content.strip())
                        else None
                    )
                )
                ver = verify_extraction(task, ext_res, parsed, oracle=oracle)
                attempts.append({
                    "turn": len(attempts) + 1,
                    "public_tool": chosen_public,
                    "canonical_tool": canonical,
                    "rationale": rationale,
                    "ok": ext_res.ok,
                    "passed": ver.passed,
                    "silent_failure": ver.silent_failure,
                    "failure_mode": ver.failure_mode.value,
                    "latency_ms": ext_res.latency_ms,
                })
                final_passed = ver.passed
                final_failure_mode = ver.failure_mode.value
                if ver.passed:
                    break

        pick_regret = (
            (task.task_id in achievable_tasks) and (not attempts[0]["passed"])
            if achievable_tasks
            else False
        )
        return {
            "track": "B",
            "corpus": corpus,
            "profile": profile.value,
            "task_id": task.task_id,
            "category": task.category,
            "consulted_benchmark_card": consulted_card,
            "first_pick_public": attempts[0]["public_tool"],
            "first_pick_canonical": attempts[0]["canonical_tool"],
            "first_rationale": attempts[0]["rationale"],
            "switched_tool": len(attempts) > 1 and attempts[1]["canonical_tool"] != attempts[0]["canonical_tool"],
            "recovered_after_failure": (not attempts[0]["passed"]) and final_passed,
            "pick_regret": pick_regret,
            "final_passed": final_passed,
            "final_failure_mode": final_failure_mode,
            "turns_used": len(attempts),
            "attempts": attempts,
        }

    if corpus == "offline":
        with LocalFixtureServer() as srv:
            tasks = load_tasks("offline", server_base_url=srv.base_url)
            tasks = tasks[offset : offset + limit] if limit is not None else tasks[offset:]
            for profile in active_profiles:
                for task in tasks:
                    rec = await _execute_episode(task, profile)
                    records.append(rec)
                    print(
                        f"[Track B] {profile.value} | {task.task_id} -> "
                        f"pick={rec['first_pick_canonical']} passed={rec['final_passed']} "
                        f"card={rec['consulted_benchmark_card']}",
                        flush=True,
                    )
    else:
        tasks = load_tasks("live")
        tasks = tasks[offset : offset + limit] if limit is not None else tasks[offset:]
        for profile in active_profiles:
            for task in tasks:
                rec = await _execute_episode(task, profile)
                records.append(rec)
                print(
                    f"[Track B] {profile.value} | {task.task_id} -> "
                    f"pick={rec['first_pick_canonical']} passed={rec['final_passed']} "
                    f"card={rec['consulted_benchmark_card']}",
                    flush=True,
                )

    if append and out_file.is_file():
        existing = _load_jsonl(out_file)
        new_keys = {(r["profile"], r["task_id"]) for r in records}
        merged = [r for r in existing if (r["profile"], r["task_id"]) not in new_keys] + records
        records_to_write = merged
    else:
        records_to_write = records

    with out_file.open("w", encoding="utf-8") as f:
        for rec in records_to_write:
            f.write(json.dumps(rec) + "\n")

    return records
