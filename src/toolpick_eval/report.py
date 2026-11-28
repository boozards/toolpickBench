"""Aggregate JSONL benchmark logs into founder-ready Markdown tables (results/REPORT.md)."""

from __future__ import annotations

import json
from collections import defaultdict
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent.parent
RESULTS_DIR = ROOT / "results"


def _load_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.is_file():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def _percentile(values: list[float], pct: float) -> float:
    if not values:
        return 0.0
    s = sorted(values)
    idx = min(len(s) - 1, max(0, int(round((pct / 100.0) * (len(s) - 1)))))
    return round(s[idx], 1)


def summarize_track_a(records: list[dict[str, Any]]) -> str:
    if not records:
        return "_No Track A records found._\n"

    by_tool: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for r in records:
        by_tool[r["tool"]].append(r)

    lines = [
        "| Tool | Tasks×Runs | Pass@1 | Pass@k | Silent Failure Rate | Avg Field F1 | Latency p50 / p95 (ms) | Avg Tokens |",
        "| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |",
    ]
    for tool in sorted(by_tool):
        rows = by_tool[tool]
        n = len(rows)
        # Group by task_id for Pass@1 and Pass@k
        by_task: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for r in rows:
            by_task[r["task_id"]].append(r)
        p1 = sum(t_rows[0].get("pass_at_1", 0.0) for t_rows in by_task.values()) / len(by_task)
        pk = sum(t_rows[0].get("pass_at_k", 0.0) for t_rows in by_task.values()) / len(by_task)
        silent = sum(1 for r in rows if r["silent_failure"]) / n
        f1 = sum(r["field_f1"] for r in rows) / n
        lats = [r["latency_ms"] for r in rows if r["latency_ms"] > 0]
        p50, p95 = _percentile(lats, 50), _percentile(lats, 95)
        toks = round(sum(r["est_tokens"] for r in rows) / n)
        lines.append(
            f"| `{tool}` | {n} | {p1:.1%} | {pk:.1%} | {silent:.1%} | {f1:.3f} | {p50} / {p95} | {toks} |"
        )
    return "\n".join(lines) + "\n"


def summarize_track_b(records: list[dict[str, Any]]) -> str:
    if not records:
        return "_No Track B records found._\n"

    by_profile: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for r in records:
        by_profile[r["profile"]].append(r)

    lines = [
        "| Registry Profile | Episodes | Tool Pick Distribution | Final Pass Rate | Tool Switch Rate | Failure Recovery |",
        "| :--- | :---: | :--- | :---: | :---: | :---: |",
    ]
    for profile in sorted(by_profile):
        rows = by_profile[profile]
        n = len(rows)
        picks: dict[str, int] = defaultdict(int)
        for r in rows:
            picks[r["first_pick_canonical"]] += 1
        pick_str = ", ".join(f"{k}: {v}/{n}" for k, v in sorted(picks.items()))
        pass_rate = sum(1 for r in rows if r["final_passed"]) / n
        switch_rate = sum(1 for r in rows if r["switched_tool"]) / n
        failed_first = [r for r in rows if not r["attempts"][0]["passed"]]
        rec_rate = (
            sum(1 for r in failed_first if r["recovered_after_failure"]) / len(failed_first)
            if failed_first
            else 0.0
        )
        lines.append(
            f"| `{profile}` | {n} | {pick_str} | {pass_rate:.1%} | {switch_rate:.1%} | {rec_rate:.1%} |"
        )
    return "\n".join(lines) + "\n"


def generate_report() -> Path:
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    sections = ["# toolpick-eval Benchmark Report\n"]

    for corpus in ("offline", "live"):
        ta = _load_jsonl(RESULTS_DIR / f"track_a_{corpus}.jsonl")
        if ta:
            sections.append(f"## Track A — Extraction & Silent Failure ({corpus.title()} Corpus)\n")
            sections.append(summarize_track_a(ta))

        tb = _load_jsonl(RESULTS_DIR / f"track_b_{corpus}.jsonl")
        if tb:
            sections.append(f"## Track B — Agent Tool-Selection Ablation ({corpus.title()} Corpus)\n")
            sections.append(summarize_track_b(tb))

    out = RESULTS_DIR / "REPORT.md"
    out.write_text("\n".join(sections), encoding="utf-8")
    return out


if __name__ == "__main__":
    path = generate_report()
    print(f"Wrote {path}")
