# toolpick-eval

A reproducible **FastMCP** micro-benchmark evaluating **Firecrawl**, **Parallel**, **Jina Reader**, and **raw Playwright** on JS-heavy web extraction, silent failure modes, drift detection, and **closed-loop agent tool-selection bias**.

## Why This Exists
AI agents increasingly choose between web extraction APIs at runtime. Standard scraping benchmarks only measure happy-path accuracy on static HTML. `toolpick-eval` measures and closes the loop:
1. **Track A — Grounding & Silent Failures:** `Pass@1`, `Pass@k`, field-level F1, latency (`p50`/`p95`), token overhead, and **silent failure rates** (HTTP 200 responses that miss async JS hydration, Shadow DOMs, interactive tabs, or leak `display:none` / `<noscript>` decoys).
2. **Machine-Readable Benchmark Card (`results/benchmark_card.json`):** Emits per-tool empirical `Pass@3`, `silent_failure_rate`, `p95_latency_ms`, and `avoid_when` categories without leaking per-task oracle answers.
3. **Track B — Agent Tool-Selection & Closed-Loop Grounding:** Runs an LLM agent via `FastMCP` across 4 controlled profiles:
   - `unblinded_neutral`: real tool names + identical neutral descriptions
   - `blinded_neutral`: anonymized aliases (`web_tool_alpha..delta`) to isolate pretraining brand bias
   - `skewed_marketing`: marketing-skewed descriptions to measure choice flip rate and accuracy **regret**
   - `grounded_benchmark`: exposes `get_benchmark_card` on `FastMCP` so the agent inspects empirical reliability before picking, measuring **Pass@1 Jump** and **Regret Reduction**

## Live Empirical Results (14 Public Developer & Pricing Targets, k=2 Runs)

| Tool | Tasks×Runs | Pass@1 | Pass@k | Silent Failure Rate | Avg Field F1 | Latency p50 / p95 (ms) | Avg Tokens |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `parallel` | 28 | **92.9%** | **92.9%** | 7.1% | 0.929 | **1034.3 / 1353.1** | 4,310 |
| `jina` | 28 | **92.9%** | **92.9%** | 7.1% | 0.929 | 1534.6 / 8881.4 | 12,233 |
| `playwright` | 28 | 71.4% | 71.4% | 28.6% | 0.714 | 1947.0 / 5030.7 | 3,492 |

*Key takeaways from the live run (`results/benchmark_card.json` → `recommended_default: "parallel"`):*
- **`parallel` vs. `jina`:** Equal extraction accuracy (`92.9%`), but `parallel` was **6.5x faster at p95** (`1.35s` vs `8.88s`) with **2.8x fewer tokens** (`4,310` vs `12,233`).
- **`playwright` silent failures:** Raw headless Chromium hit **28.6% silent failures** (`avoid_when: ["live_pricing"]`) on bot-protected or lazy-loaded pricing pages, whereas it scored **100.0%** on the 12 deterministic local JS-trap fixtures (`async_hydration`, `shadow_dom`, `display:none` decoys).
- *(Note: `firecrawl` returned `HTTP 401 Unauthorized` with the token configured during this run; re-running with a valid `FIRECRAWL_API_KEY` populates its column automatically.)*

### Track B — Agent Tool-Selection Ablation (4 Live Tasks × 4 Profiles, `gemini-3.5-flash-lite`)

| Registry Profile | Episodes | First-Pick Pass@1 | Tool Pick Distribution | Behavioral Takeaway |
| :--- | :---: | :---: | :--- | :--- |
| `unblinded_neutral` | 4 | 100.0% | `firecrawl: 3/4`, `parallel: 1/4` | Strong brand bias toward `firecrawl` (only picked `parallel` on `docs.parallel.ai`). |
| `blinded_neutral` | 4 | 100.0% | `firecrawl: 4/4` (`web_tool_alpha`) | Pure positional/first-option pick when brand names are hidden. |
| `skewed_marketing` | 4 | 100.0% | `firecrawl: 1/4`, `jina: 3/4` | **75% Framing Flip Rate:** marketing hype flipped 3/4 picks to `jina` (6.5× slower p95 & 2.8× more tokens in Track A). |
| `grounded_benchmark` | 4 | 100.0% | `parallel: 4/4` (`card=True`) | Queried `get_benchmark_card` on 4/4 tasks and switched **100%** to `parallel` (`recommended_default`). |

## Architecture
- **12 Deterministic JS-Heavy Fixtures** (`scripts/generate_corpus.py`, mirrored to `docs/fixtures/`): Async hydration delays, `<noscript>` stale traps, `display:none` / `aria-hidden` honeypot prices, open Shadow DOM widgets, progressive tables, and fractional/`Unlimited` boundary values.
- **14 Live Public Targets** (`corpus/live_tasks.json`): Firecrawl, Parallel, Resend, Supabase, Stripe, Vercel, Anthropic, Jina, Modal, PostHog, Neon, Clerk, Cloudflare Workers, and Telnyx with SHA-256 drift fingerprinting.
- **5-Stage Verification Ladder** (`src/toolpick_eval/verifier.py`): Envelope existence → Strict Pydantic/key-set schema → Decoy & numerical finiteness (`abs=1e-4`) → Field F1 → Exact deterministic oracle match.

## Quickstart

```bash
# 1. Install dependencies & headless Chromium
uv sync --extra dev
uv run playwright install chromium

# 2. Generate deterministic JS corpus & run offline verification suite (15/15 tests)
uv run python scripts/generate_corpus.py
uv run pytest -v
```

## Running the Live Benchmark & Dashboard

```bash
cp .env.example .env
# Fill in FIRECRAWL_API_KEY, PARALLEL_API_KEY, GEMINI_API_KEY (and optional JINA_API_KEY)

# Track A: 14 live public pricing/API docs targets (generates results/benchmark_card.json)
uv run python -m toolpick_eval.run --track a --corpus live --runs 3

# Track B: Agent tool-selection ablation (unblinded vs blinded vs skewed vs grounded_benchmark)
uv run python -m toolpick_eval.run --track b --corpus live

# Launch interactive local dashboard + SSE runner (http://127.0.0.1:8765)
uv run python -m toolpick_eval.web
```
