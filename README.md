# toolpick-bench

**Reproducible `FastMCP` micro-benchmark evaluating how AI agents pick and use web-extraction tools.**

Agents increasingly choose between vendor APIs (`Firecrawl`, `Parallel`, `Jina Reader`, raw `Playwright`) to extract structured data from JS-heavy pages. `toolpick-bench` measures both **grounded extraction reliability** and **agent tool-selection bias**.

---

## What It Measures

### Track A — Extraction Grounding & Silent Failure Rate
Evaluates each extractor across **20 tasks** (`12` deterministic local JS-rendered fixtures + `8` live public SaaS/API doc targets) using a **5-stage verification ladder**:
1. **Envelope & Existence:** Separates explicit errors from silent failures (`HTTP 200` with empty/placeholder text).
2. **Strict Schema & Key-Set:** Exact Pydantic/key-set compliance.
3. **Anti-Hallucination & Decoy Rejection:** Rejects stale `<noscript>` prices and `display:none` traps; enforces `math.isfinite` numerical guards.
4. **Completeness & Efficiency:** Field-level F1, wall-clock latency (`ms`), and token overhead.
5. **Multi-Run Reliability:** `Pass@1`, `Pass@3`, and `Silent Failure Rate` (`HYDRATION_MISS`, `STALE_NOSCRIPT_TRAP`, `SHADOW_DOM_DROP`, `TRUNCATED_TABLE`).

### Track B — Agent Tool-Selection Behavior
Connects an LLM agent (`Gemini`) to all extractors simultaneously via `FastMCP` under three controlled registry profiles:
- **`unblinded_neutral`:** Real tool names (`firecrawl`, `parallel`, `jina`, `playwright`) with identical neutral descriptions.
- **`blinded_neutral`:** Anonymized aliases (`web_extractor_alpha`, `beta`, `gamma`, `delta`) to isolate **pretraining brand bias**.
- **`skewed_marketing`:** Perturbed descriptions to measure **framing flip rate**, **accuracy regret**, and **silent-failure recovery** (whether the agent switches tools or accepts partial output).

---

## Quickstart

```bash
# 1. Install dependencies & headless Chromium
uv sync
uv run playwright install chromium

# 2. Configure API keys (for live runs)
cp .env.example .env
# Add FIRECRAWL_API_KEY, PARALLEL_API_KEY, GEMINI_API_KEY

# 3. Run the deterministic offline test suite (zero API cost)
uv run pytest -v
```

## Running the Benchmark

```bash
# Track A: Offline deterministic JS fixtures (Pass@3)
uv run python -m toolpick_eval.run --track a --corpus offline --runs 3

# Track A: Live public web targets (with SHA-256 drift fingerprinting)
uv run python -m toolpick_eval.run --track a --corpus live --runs 3

# Track B: Agent tool-selection ablations (neutral vs blinded vs skewed)
uv run python -m toolpick_eval.run --track b --corpus offline

# Generate Markdown summary tables
uv run python -m toolpick_eval.report
```
