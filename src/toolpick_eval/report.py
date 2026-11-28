"""Aggregate JSONL logs into Markdown (REPORT.md), benchmark_card.json, and GitHub Pages (docs/index.html)."""

from __future__ import annotations

import json
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from toolpick_eval.models import BenchmarkCard, ToolCardEntry

ROOT = Path(__file__).resolve().parent.parent.parent
RESULTS_DIR = ROOT / "results"
DOCS_DIR = ROOT / "docs"
TEMPLATE_PATH = Path(__file__).resolve().parent / "templates" / "dashboard.html"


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


def aggregate_track_a(records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    if not records:
        return []
    by_tool: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for r in records:
        by_tool[r["tool"]].append(r)

    rows_out: list[dict[str, Any]] = []
    for tool in sorted(by_tool):
        rows = by_tool[tool]
        n = len(rows)
        by_task: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for r in rows:
            by_task[r["task_id"]].append(r)
        p1 = sum(t_rows[0].get("pass_at_1", 0.0) for t_rows in by_task.values()) / len(by_task)
        pk = sum(t_rows[0].get("pass_at_k", 0.0) for t_rows in by_task.values()) / len(by_task)
        silent = sum(1 for r in rows if r["silent_failure"]) / n
        f1 = sum(r["field_f1"] for r in rows) / n
        lats = [r["latency_ms"] for r in rows if r["latency_ms"] > 0]
        toks = round(sum(r["est_tokens"] for r in rows) / n)
        rows_out.append({
            "tool": tool,
            "runs": n,
            "pass_at_1": round(p1, 4),
            "pass_at_k": round(pk, 4),
            "silent_failure_rate": round(silent, 4),
            "avg_field_f1": round(f1, 4),
            "latency_p50_ms": _percentile(lats, 50),
            "latency_p95_ms": _percentile(lats, 95),
            "avg_tokens": toks,
        })
    return rows_out


def build_benchmark_card(
    corpus: str = "live",
    results_dir: Path = RESULTS_DIR,
    records: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Build a machine-readable BenchmarkCard from Track A telemetry (zero per-task oracle leakage)."""
    ta_raw = records if records is not None else _load_jsonl(results_dir / f"track_a_{corpus}.jsonl")
    if not ta_raw and corpus == "live" and records is None:
        # Fallback to offline if live hasn't been run yet
        ta_raw = _load_jsonl(results_dir / "track_a_offline.jsonl")
        if ta_raw:
            corpus = "offline"

    agg = aggregate_track_a(ta_raw)
    if not agg:
        return BenchmarkCard(
            corpus=corpus,
            generated_at_utc=datetime.now(timezone.utc).isoformat(),
            recommended_default="playwright",
            tools=[],
        ).model_dump()

    # Per-tool category breakdown for strong_categories & avoid_when
    by_tool_cat: dict[str, dict[str, list[dict[str, Any]]]] = defaultdict(lambda: defaultdict(list))
    for r in ta_raw:
        by_tool_cat[r["tool"]][r["category"]].append(r)

    entries: list[ToolCardEntry] = []
    for row in agg:
        tool = row["tool"]
        strong: list[str] = []
        avoid: list[str] = []
        for cat, cat_rows in sorted(by_tool_cat[tool].items()):
            cat_pass = sum(1 for x in cat_rows if x["passed"]) / len(cat_rows)
            cat_silent = sum(1 for x in cat_rows if x["silent_failure"]) / len(cat_rows)
            if cat_pass < 0.6 or cat_silent > 0.25:
                avoid.append(cat)
            elif cat_pass >= 0.8:
                strong.append(cat)

        notes = (
            f"Pass@3={row['pass_at_k']:.0%}, silent_failure={row['silent_failure_rate']:.0%}, "
            f"p95={row['latency_p95_ms']}ms"
        )
        entries.append(
            ToolCardEntry(
                tool=tool,
                pass_at_1=row["pass_at_1"],
                pass_at_3=row["pass_at_k"],
                silent_failure_rate=row["silent_failure_rate"],
                p95_latency_ms=row["latency_p95_ms"],
                avg_tokens=row["avg_tokens"],
                strong_categories=strong,
                avoid_when=avoid,
                notes=notes,
            )
        )

    best = max(
        entries,
        key=lambda e: (e.pass_at_3, e.pass_at_1, -e.silent_failure_rate, -e.p95_latency_ms),
    )
    card = BenchmarkCard(
        corpus=corpus,
        generated_at_utc=datetime.now(timezone.utc).isoformat(),
        recommended_default=best.tool,
        tools=entries,
    )
    return card.model_dump()


def aggregate_track_b(
    records: list[dict[str, Any]],
    track_a_records: list[dict[str, Any]] | None = None,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    if not records:
        return [], {}

    # Determine which tasks are solvable by at least one tool in Track A (for Regret calculation)
    achievable_tasks: set[str] = set()
    if track_a_records:
        for r in track_a_records:
            if r.get("passed"):
                achievable_tasks.add(r["task_id"])

    by_profile: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for r in records:
        by_profile[r["profile"]].append(r)

    rows_out: list[dict[str, Any]] = []
    pick_by_task_profile: dict[tuple[str, str], str] = {}
    first_pass_by_profile: dict[str, list[bool]] = defaultdict(list)
    regret_by_profile: dict[str, list[bool]] = defaultdict(list)

    for profile in sorted(by_profile):
        rows = by_profile[profile]
        n = len(rows)
        picks: dict[str, int] = defaultdict(int)
        for r in rows:
            picks[r["first_pick_canonical"]] += 1
            pick_by_task_profile[(r["task_id"], profile)] = r["first_pick_canonical"]
            first_passed = bool(r["attempts"][0]["passed"])
            first_pass_by_profile[profile].append(first_passed)
            if r["task_id"] in achievable_tasks:
                regret_by_profile[profile].append(not first_passed)
            elif "pick_regret" in r:
                regret_by_profile[profile].append(bool(r["pick_regret"]))

        pass_rate = sum(1 for r in rows if r["final_passed"]) / n
        first_pass_rate = sum(first_pass_by_profile[profile]) / n
        switch_rate = sum(1 for r in rows if r["switched_tool"]) / n
        failed_first = [r for r in rows if not r["attempts"][0]["passed"]]
        rec_rate = (
            sum(1 for r in failed_first if r["recovered_after_failure"]) / len(failed_first)
            if failed_first
            else 0.0
        )
        regret_rate = (
            sum(regret_by_profile[profile]) / len(regret_by_profile[profile])
            if regret_by_profile[profile]
            else None
        )
        rows_out.append({
            "profile": profile,
            "episodes": n,
            "first_pass_rate": round(first_pass_rate, 4),
            "final_pass_rate": round(pass_rate, 4),
            "switch_rate": round(switch_rate, 4),
            "recovery_rate": round(rec_rate, 4),
            "regret_rate": round(regret_rate, 4) if regret_rate is not None else None,
            "picks": dict(sorted(picks.items())),
        })

    task_ids = sorted({r["task_id"] for r in records})
    bias_diffs = [
        pick_by_task_profile.get((tid, "unblinded_neutral"))
        != pick_by_task_profile.get((tid, "blinded_neutral"))
        for tid in task_ids
        if (tid, "unblinded_neutral") in pick_by_task_profile
        and (tid, "blinded_neutral") in pick_by_task_profile
    ]
    flips = [
        pick_by_task_profile.get((tid, "unblinded_neutral"))
        != pick_by_task_profile.get((tid, "skewed_marketing"))
        for tid in task_ids
        if (tid, "unblinded_neutral") in pick_by_task_profile
        and (tid, "skewed_marketing") in pick_by_task_profile
    ]
    all_failed_first = [r for r in records if not r["attempts"][0]["passed"]]
    overall_rec = (
        sum(1 for r in all_failed_first if r["recovered_after_failure"]) / len(all_failed_first)
        if all_failed_first
        else None
    )

    # Before (skewed_marketing or unblinded_neutral) vs After (grounded_benchmark)
    baseline_prof = (
        "skewed_marketing" if "skewed_marketing" in first_pass_by_profile else "unblinded_neutral"
    )
    pass_at_1_jump = None
    regret_reduction = None
    if baseline_prof in first_pass_by_profile and "grounded_benchmark" in first_pass_by_profile:
        b_p1 = sum(first_pass_by_profile[baseline_prof]) / len(first_pass_by_profile[baseline_prof])
        g_p1 = sum(first_pass_by_profile["grounded_benchmark"]) / len(first_pass_by_profile["grounded_benchmark"])
        pass_at_1_jump = round(g_p1 - b_p1, 4)
        if regret_by_profile.get(baseline_prof) and regret_by_profile.get("grounded_benchmark"):
            b_reg = sum(regret_by_profile[baseline_prof]) / len(regret_by_profile[baseline_prof])
            g_reg = sum(regret_by_profile["grounded_benchmark"]) / len(regret_by_profile["grounded_benchmark"])
            regret_reduction = round(b_reg - g_reg, 4)

    summary = {
        "brand_bias_delta": round(sum(bias_diffs) / len(bias_diffs), 4) if bias_diffs else None,
        "framing_flip_rate": round(sum(flips) / len(flips), 4) if flips else None,
        "recovery_rate": round(overall_rec, 4) if overall_rec is not None else None,
        "pass_at_1_jump": pass_at_1_jump,
        "regret_reduction": regret_reduction,
    }
    return rows_out, summary


def compute_dashboard_payload(results_dir: Path = RESULTS_DIR) -> dict[str, Any]:
    """Return full JSON payload for `/api/results` and static `docs/index.html`."""
    payload: dict[str, Any] = {}
    for corpus in ("offline", "live"):
        ta_raw = _load_jsonl(results_dir / f"track_a_{corpus}.jsonl")
        tb_raw = _load_jsonl(results_dir / f"track_b_{corpus}.jsonl")
        ta = aggregate_track_a(ta_raw)
        tb, tb_summary = aggregate_track_b(tb_raw, track_a_records=ta_raw)
        best = max(ta, key=lambda x: (x["pass_at_k"], x["pass_at_1"]), default=None)
        card = build_benchmark_card(corpus=corpus, results_dir=results_dir, records=ta_raw) if ta_raw else None
        payload[corpus] = {
            "track_a": ta,
            "track_b": tb,
            "benchmark_card": card,
            "summary": {
                "best_tool": best["tool"] if best else None,
                "best_pass_at_k": best["pass_at_k"] if best else None,
                **tb_summary,
            },
        }
    return payload


def summarize_track_a(records: list[dict[str, Any]]) -> str:
    rows = aggregate_track_a(records)
    if not rows:
        return "_No Track A records found._\n"
    lines = [
        "| Tool | Tasks×Runs | Pass@1 | Pass@k | Silent Failure Rate | Avg Field F1 | Latency p50 / p95 (ms) | Avg Tokens |",
        "| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |",
    ]
    for r in rows:
        lines.append(
            f"| `{r['tool']}` | {r['runs']} | {r['pass_at_1']:.1%} | {r['pass_at_k']:.1%} | "
            f"{r['silent_failure_rate']:.1%} | {r['avg_field_f1']:.3f} | "
            f"{r['latency_p50_ms']} / {r['latency_p95_ms']} | {r['avg_tokens']} |"
        )
    return "\n".join(lines) + "\n"


def summarize_track_b(
    records: list[dict[str, Any]],
    track_a_records: list[dict[str, Any]] | None = None,
) -> str:
    rows, summary = aggregate_track_b(records, track_a_records=track_a_records)
    if not rows:
        return "_No Track B records found._\n"
    lines = [
        "| Registry Profile | Episodes | First-Pick Pass@1 | Final Pass Rate | Regret Rate | Tool Switch Rate | Tool Pick Distribution |",
        "| :--- | :---: | :---: | :---: | :---: | :---: | :--- |",
    ]
    for r in rows:
        pick_str = ", ".join(f"{k}: {v}/{r['episodes']}" for k, v in r["picks"].items())
        reg_str = f"{r['regret_rate']:.1%}" if r["regret_rate"] is not None else "—"
        lines.append(
            f"| `{r['profile']}` | {r['episodes']} | {r['first_pass_rate']:.1%} | "
            f"{r['final_pass_rate']:.1%} | {reg_str} | {r['switch_rate']:.1%} | {pick_str} |"
        )
    if summary.get("pass_at_1_jump") is not None:
        lines.append(
            f"\n> **Closed-Loop Impact (`grounded_benchmark` vs. baseline):** "
            f"Pass@1 Jump = `{summary['pass_at_1_jump']:+.1%}`"
            + (
                f", Regret Reduction = `{summary['regret_reduction']:+.1%}`"
                if summary.get("regret_reduction") is not None
                else ""
            )
            + "\n"
        )
    return "\n".join(lines) + "\n"


def export_static_dashboard(
    results_dir: Path = RESULTS_DIR, docs_dir: Path = DOCS_DIR
) -> Path:
    """Export self-contained `docs/index.html` for zero-backend GitHub Pages hosting."""
    docs_dir.mkdir(parents=True, exist_ok=True)
    template = TEMPLATE_PATH.read_text(encoding="utf-8")
    payload = compute_dashboard_payload(results_dir=results_dir)
    rendered = template.replace(
        "/*__EMBEDDED_JSON__*/null", json.dumps(payload, indent=2)
    )
    out = docs_dir / "index.html"
    out.write_text(rendered, encoding="utf-8")
    return out


def generate_report(results_dir: Path = RESULTS_DIR, docs_dir: Path = DOCS_DIR) -> Path:
    results_dir.mkdir(parents=True, exist_ok=True)
    docs_dir.mkdir(parents=True, exist_ok=True)
    sections = ["# toolpick-eval Benchmark Report\n"]

    for corpus in ("offline", "live"):
        ta = _load_jsonl(results_dir / f"track_a_{corpus}.jsonl")
        if ta:
            sections.append(f"## Track A — Extraction & Silent Failure ({corpus.title()} Corpus)\n")
            sections.append(summarize_track_a(ta))

        tb = _load_jsonl(results_dir / f"track_b_{corpus}.jsonl")
        if tb:
            sections.append(f"## Track B — Agent Tool-Selection Ablation ({corpus.title()} Corpus)\n")
            sections.append(summarize_track_b(tb, track_a_records=ta))

    # Emit machine-readable benchmark_card.json (prefer live when available, else offline)
    card = build_benchmark_card(corpus="live", results_dir=results_dir)
    card_json = json.dumps(card, indent=2)
    (results_dir / "benchmark_card.json").write_text(card_json, encoding="utf-8")
    (docs_dir / "benchmark_card.json").write_text(card_json, encoding="utf-8")

    out = results_dir / "REPORT.md"
    out.write_text("\n".join(sections), encoding="utf-8")
    export_static_dashboard(results_dir=results_dir, docs_dir=docs_dir)
    return out


if __name__ == "__main__":
    path = generate_report()
    print(f"Wrote {path}, benchmark_card.json, and {DOCS_DIR / 'index.html'}")
