# toolpick-eval Benchmark Report

## Track A — Extraction & Silent Failure (Offline Corpus)

| Tool | Tasks×Runs | Pass@1 | Pass@k | Silent Failure Rate | Avg Field F1 | Latency p50 / p95 (ms) | Avg Tokens |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `firecrawl` | 12 | 0.0% | 0.0% | 0.0% | 0.000 | 980.1 / 1227.2 | 0 |
| `jina` | 12 | 0.0% | 0.0% | 0.0% | 0.000 | 445.6 / 563.4 | 0 |
| `parallel` | 12 | 0.0% | 0.0% | 0.0% | 0.000 | 1327.5 / 1844.5 | 0 |
| `playwright` | 12 | 100.0% | 100.0% | 0.0% | 1.000 | 867.5 / 937.0 | 33 |

## Track A — Extraction & Silent Failure (Live Corpus)

| Tool | Tasks×Runs | Pass@1 | Pass@k | Silent Failure Rate | Avg Field F1 | Latency p50 / p95 (ms) | Avg Tokens |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `firecrawl` | 28 | 0.0% | 0.0% | 0.0% | 0.000 | 906.8 / 1024.2 | 0 |
| `jina` | 28 | 92.9% | 92.9% | 7.1% | 0.929 | 1534.6 / 8881.4 | 12233 |
| `parallel` | 28 | 92.9% | 92.9% | 7.1% | 0.929 | 1034.3 / 1353.1 | 4310 |
| `playwright` | 28 | 71.4% | 71.4% | 28.6% | 0.714 | 1947.0 / 5030.7 | 3492 |

## Track B — Agent Tool-Selection Ablation (Live Corpus)

| Registry Profile | Episodes | First-Pick Pass@1 | Final Pass Rate | Regret Rate | Tool Switch Rate | Tool Pick Distribution |
| :--- | :---: | :---: | :---: | :---: | :---: | :--- |
| `blinded_neutral` | 4 | 100.0% | 100.0% | 0.0% | 0.0% | firecrawl: 4/4 |
| `grounded_benchmark` | 4 | 100.0% | 100.0% | 0.0% | 0.0% | parallel: 4/4 |
| `skewed_marketing` | 4 | 100.0% | 100.0% | 0.0% | 0.0% | firecrawl: 1/4, jina: 3/4 |
| `unblinded_neutral` | 4 | 100.0% | 100.0% | 0.0% | 0.0% | firecrawl: 3/4, parallel: 1/4 |

> **Closed-Loop Impact (`grounded_benchmark` vs. baseline):** Pass@1 Jump = `+0.0%`, Regret Reduction = `+0.0%`

