# toolpick-eval

A reproducible **FastMCP** micro-benchmark evaluating **Firecrawl**, **Parallel**, **Jina Reader**, and **raw Playwright** on JS-heavy web extraction, silent failure modes, drift detection, and **agent tool-selection bias**.

## Why This Exists
AI agents increasingly choose between web extraction APIs at runtime. Standard scraping benchmarks only measure happy-path accuracy on static HTML. `toolpick-eval` measures:
1. **Track A — Grounding & Silent Failures:** `Pass@1`, `Pass@3`, field-level F1, latency (`p50`/`p95`), token overhead, and **silent failure rates** (HTTP 200 responses that miss async JS hydration, Shadow DOMs, interactive tabs, or leak `display:none` / `<noscript>` decoys).
2. **Track B — Agent Tool-Selection Behavior:** Runs an LLM agent (`Gemini` via `FastMCP`) with all 4 tools registered under three controlled profiles:
   - `unblinded_neutral`: real tool names + identical neutral descriptions
   - `blinded_neutral`: anonymized aliases (`web_tool_alpha..delta`) to isolate pretraining brand bias
   - `skewed_marketing`: marketing-skewed descriptions to measure choice flip rate and accuracy regret

## Architecture
- **12 Deterministic JS-Heavy Fixtures** (`scripts/generate_corpus.py`): Async hydration delays, `<noscript>` stale traps, `display:none` / `aria-hidden` honeypot prices, open Shadow DOM widgets, progressive tables, and fractional/`Unlimited` boundary values.
- **8 Live Public Targets** (`corpus/live_tasks.json`): Real SaaS pricing and API rate-limit docs (Firecrawl, Parallel, Stripe, Resend, Supabase, Vercel, Anthropic, Jina) with SHA-256 drift fingerprinting.
- **5-Stage Verification Ladder** (`src/toolpick_eval/verifier.py`): Envelope existence -> Strict Pydantic/key-set schema -> Decoy & numerical finiteness (`abs=1e-4`) -> Field F1 -> Exact deterministic oracle match.

## Quickstart

```bash
# 1. Install dependencies & headless Chromium
uv sync --extra dev
uv run playwright install chromium

# 2. Generate deterministic JS corpus & run offline verification suite (11/11 tests)
uv run python scripts/generate_corpus.py
uv run pytest -v
```

## Running the Live Benchmark

```bash
cp .env.example .env
# Fill in FIRECRAWL_API_KEY, PARALLEL_API_KEY, GEMINI_API_KEY (and optional JINA_API_KEY)

# Track A: 12 deterministic JS fixtures (Playwright + Jina + Firecrawl + Parallel)
uv run python -m toolpick_eval.run --track a --corpus offline --runs 3

# Track A: 8 live public pricing/API docs targets (with drift hashes)
uv run python -m toolpick_eval.run --track a --corpus live --runs 3

# Track B: Agent tool-selection ablation (unblinded vs blinded vs skewed)
uv run python -m toolpick_eval.run --track b --corpus live

# View aggregated Markdown tables
cat results/REPORT.md
```
# toolpickBench
