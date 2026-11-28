"""Track A Runner: Grounded Extraction & Silent Failure Benchmark across 4 tools."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from toolpick_eval.extractor_parser import parse_deterministic, parse_live_heuristic
from toolpick_eval.extractors import (
    BaseExtractor,
    FirecrawlExtractor,
    JinaExtractor,
    ParallelExtractor,
    PlaywrightExtractor,
)
from toolpick_eval.fixture_server import LocalFixtureServer
from toolpick_eval.models import TaskSpec
from toolpick_eval.verifier import compute_pass_at_k, load_and_purge_oracles, verify_extraction

ROOT = Path(__file__).resolve().parent.parent.parent.parent
CORPUS_DIR = ROOT / "corpus"
RESULTS_DIR = ROOT / "results"


def load_tasks(corpus: str, server_base_url: str = "") -> list[TaskSpec]:
    path = CORPUS_DIR / ("offline_tasks.json" if corpus == "offline" else "live_tasks.json")
    raw = json.loads(path.read_text(encoding="utf-8"))
    tasks = []
    for item in raw:
        if server_base_url and "{PORT}" in item["url"]:
            port = server_base_url.rsplit(":", 1)[-1]
            item["url"] = item["url"].replace("{PORT}", port)
        tasks.append(TaskSpec.model_validate(item))
    return tasks


async def run_track_a(
    corpus: str = "offline",
    runs: int = 3,
    tools: list[str] | None = None,
    extractors: dict[str, BaseExtractor] | None = None,
    output_path: Path | None = None,
) -> list[dict[str, Any]]:
    """Run Track A across `runs` repetitions and log JSONL + Pass@1/Pass@3 metrics."""
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    out_file = output_path or (RESULTS_DIR / f"track_a_{corpus}.jsonl")

    all_extractors: dict[str, BaseExtractor] = extractors or {
        "firecrawl": FirecrawlExtractor(),
        "parallel": ParallelExtractor(),
        "jina": JinaExtractor(),
        "playwright": PlaywrightExtractor(),
    }
    if tools:
        all_extractors = {k: v for k, v in all_extractors.items() if k in tools}

    oracles = load_and_purge_oracles(CORPUS_DIR / "oracle_specs", purge=False)
    records: list[dict[str, Any]] = []

    def _run_with_tasks(tasks: list[TaskSpec]) -> Any:
        async def _inner() -> list[dict[str, Any]]:
            nonlocal records
            for task in tasks:
                oracle = oracles.get(task.task_id) if corpus == "offline" else None
                for tool_name, ext in all_extractors.items():
                    run_passes: list[bool] = []
                    for run_idx in range(1, runs + 1):
                        res = await ext.extract(task.url, objective=task.objective)
                        if res.ok and res.content.strip():
                            parsed = (
                                parse_deterministic(task, res.content)
                                if corpus == "offline"
                                else parse_live_heuristic(task, res.content)
                            )
                        else:
                            parsed = None

                        ver = verify_extraction(task, res, parsed, oracle=oracle)
                        run_passes.append(ver.passed)
                        content_sha = (
                            hashlib.sha256(res.content.encode("utf-8")).hexdigest()[:16]
                            if res.content
                            else ""
                        )
                        records.append({
                            "track": "A",
                            "corpus": corpus,
                            "task_id": task.task_id,
                            "category": task.category,
                            "tool": tool_name,
                            "run_idx": run_idx,
                            "ok": res.ok,
                            "passed": ver.passed,
                            "stage_reached": ver.stage_reached,
                            "silent_failure": ver.silent_failure,
                            "failure_mode": ver.failure_mode.value,
                            "field_f1": ver.field_f1,
                            "latency_ms": res.latency_ms,
                            "est_tokens": res.est_tokens,
                            "content_sha256": content_sha,
                            "details": ver.details,
                        })
                    # Annotate Pass@1 and Pass@k on the final run record for convenience
                    p1 = compute_pass_at_k(run_passes, 1)
                    pk = compute_pass_at_k(run_passes, runs)
                    for rec in records[-runs:]:
                        rec["pass_at_1"] = round(p1, 4)
                        rec["pass_at_k"] = round(pk, 4)
            return records

        return _inner()

    if corpus == "offline":
        with LocalFixtureServer() as srv:
            tasks = load_tasks("offline", server_base_url=srv.base_url)
            await _run_with_tasks(tasks)
    else:
        tasks = load_tasks("live")
        await _run_with_tasks(tasks)

    with out_file.open("w", encoding="utf-8") as f:
        for rec in records:
            f.write(json.dumps(rec) + "\n")

    return records
