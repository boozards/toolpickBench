"""CLI entrypoint for running Track A, Track B, and report generation."""

from __future__ import annotations

import argparse
import asyncio

from dotenv import load_dotenv

load_dotenv()

from toolpick_eval.report import generate_report
from toolpick_eval.runners.track_a_extraction import run_track_a
from toolpick_eval.runners.track_b_selection import GeminiToolSelector, run_track_b


def main() -> None:
    parser = argparse.ArgumentParser(description="toolpick-eval benchmark runner")
    parser.add_argument("--track", choices=["a", "b", "all"], default="a")
    parser.add_argument("--corpus", choices=["offline", "live"], default="offline")
    parser.add_argument("--runs", type=int, default=3)
    parser.add_argument("--tools", nargs="*", default=None, help="Subset of tools for Track A")
    parser.add_argument("--limit", type=int, default=None, help="Max tasks to run for Track B")
    parser.add_argument("--offset", type=int, default=0, help="Task start offset for Track B")
    parser.add_argument("--append", action="store_true", help="Merge Track B slice into existing JSONL")
    parser.add_argument("--model", type=str, default=None, help="Override Gemini model for Track B")
    args = parser.parse_args()

    if args.track in {"a", "all"}:
        asyncio.run(run_track_a(corpus=args.corpus, runs=args.runs, tools=args.tools))
    if args.track in {"b", "all"}:
        selector = GeminiToolSelector(model=args.model) if args.model else None
        asyncio.run(
            run_track_b(
                corpus=args.corpus,
                selector=selector,
                limit=args.limit,
                offset=args.offset,
                append=args.append,
            )
        )

    report_path = generate_report()
    print(f"Benchmark complete. Report written to {report_path}")


if __name__ == "__main__":
    main()
