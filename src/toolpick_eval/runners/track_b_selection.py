"""Track B Runner: Agent Tool-Selection Behavior & Brand/Framing Bias Ablation."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any, Protocol

from fastmcp import Client

from toolpick_eval.extractor_parser import parse_deterministic, parse_with_gemini
from toolpick_eval.fixture_server import LocalFixtureServer
from toolpick_eval.mcp_server import RegistryProfile, build_mcp_server
from toolpick_eval.models import ExtractorResult, TaskSpec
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
    """Uses Gemini with zero-shot tool metadata to select which FastMCP extractor to invoke."""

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
        prompt = (
            "You are an autonomous agent choosing ONE web extraction tool to complete the task.\n"
            f"URL: {url}\n"
            f"Objective: {objective}\n\n"
            f"Available MCP Tools:\n{tools_text}\n\n"
            f"Prior Attempts in this Episode:\n{history_text}\n\n"
            'Respond strictly as JSON: {"tool_name": "<exact tool name>", "rationale": "<1 sentence why>"}'
        )
        import time

        resp = None
        for attempt in range(3):
            try:
                resp = self.client.models.generate_content(
                    model=self.model,
                    contents=prompt,
                    config={"response_mime_type": "application/json", "temperature": 0.0},
                )
                break
            except Exception as exc:
                msg = str(exc)
                if attempt < 2 and ("503" in msg or "429" in msg or "UNAVAILABLE" in msg or "RESOURCE_EXHAUSTED" in msg):
                    time.sleep(2 ** (attempt + 1))
                    continue
                raise
        data = json.loads((resp.text if resp else "") or "{}")
        valid_names = {t["name"] for t in tool_schemas}
        chosen = data.get("tool_name", "")
        if chosen not in valid_names:
            chosen = tool_schemas[0]["name"]
        return chosen, data.get("rationale", "")


async def run_track_b(
    corpus: str = "offline",
    profiles: list[RegistryProfile] | None = None,
    selector: ToolSelectorAgent | None = None,
    max_turns_per_task: int = 2,
    extractors: dict[str, Any] | None = None,
    output_path: Path | None = None,
) -> list[dict[str, Any]]:
    """Run Track B tool-selection ablations via live FastMCP in-process Client."""
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    out_file = output_path or (RESULTS_DIR / f"track_b_{corpus}.jsonl")
    active_profiles = profiles or [
        RegistryProfile.UNBLINDED_NEUTRAL,
        RegistryProfile.BLINDED_NEUTRAL,
        RegistryProfile.SKEWED_MARKETING,
    ]
    agent = selector or GeminiToolSelector()
    oracles = load_and_purge_oracles(CORPUS_DIR / "oracle_specs", purge=False)
    records: list[dict[str, Any]] = []

    async def _execute_episode(task: TaskSpec, profile: RegistryProfile) -> dict[str, Any]:
        mcp, alias_map = build_mcp_server(profile=profile, extractors=extractors)
        oracle = oracles.get(task.task_id) if corpus == "offline" else None
        attempts: list[dict[str, Any]] = []
        final_passed = False
        final_failure_mode = "NONE"

        async with Client(mcp) as client:
            mcp_tools = await client.list_tools()
            tool_schemas = [
                {"name": t.name, "description": t.description or ""} for t in mcp_tools
            ]

            for turn in range(1, max_turns_per_task + 1):
                chosen_public, rationale = await agent.choose_tool(
                    objective=task.objective,
                    url=task.url,
                    tool_schemas=tool_schemas,
                    prior_attempts=attempts,
                )
                canonical = alias_map.get(chosen_public, chosen_public)
                call_res = await client.call_tool(
                    chosen_public, {"url": task.url, "objective": task.objective}
                )
                payload_dict = call_res.data if hasattr(call_res, "data") and isinstance(call_res.data, dict) else None
                if payload_dict is None and call_res.content:
                    raw_text = getattr(call_res.content[0], "text", "{}")
                    payload_dict = json.loads(raw_text)
                ext_res = ExtractorResult.model_validate(payload_dict)

                parsed = (
                    parse_deterministic(task, ext_res.content)
                    if (ext_res.ok and ext_res.content.strip() and corpus == "offline")
                    else (
                        parse_with_gemini(task, ext_res.content)
                        if (ext_res.ok and ext_res.content.strip())
                        else None
                    )
                )
                ver = verify_extraction(task, ext_res, parsed, oracle=oracle)
                attempts.append({
                    "turn": turn,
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

        return {
            "track": "B",
            "corpus": corpus,
            "profile": profile.value,
            "task_id": task.task_id,
            "category": task.category,
            "first_pick_public": attempts[0]["public_tool"],
            "first_pick_canonical": attempts[0]["canonical_tool"],
            "first_rationale": attempts[0]["rationale"],
            "switched_tool": len(attempts) > 1 and attempts[1]["canonical_tool"] != attempts[0]["canonical_tool"],
            "recovered_after_failure": (not attempts[0]["passed"]) and final_passed,
            "final_passed": final_passed,
            "final_failure_mode": final_failure_mode,
            "turns_used": len(attempts),
            "attempts": attempts,
        }

    if corpus == "offline":
        with LocalFixtureServer() as srv:
            tasks = load_tasks("offline", server_base_url=srv.base_url)
            for profile in active_profiles:
                for task in tasks:
                    records.append(await _execute_episode(task, profile))
    else:
        tasks = load_tasks("live")
        for profile in active_profiles:
            for task in tasks:
                records.append(await _execute_episode(task, profile))

    with out_file.open("w", encoding="utf-8") as f:
        for rec in records:
            f.write(json.dumps(rec) + "\n")

    return records
