"""Single-source-of-truth generator for the 12 deterministic JS-heavy benchmark tasks.

Follows MUTATION_AND_COVERAGE_DEFENSE.md:
- Never hand-edit HTML or oracle fixtures; regenerate both together.
- Every category pairs a positive ground-truth target with a decoy/silent-failure trap.
"""

from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FIXTURES_DIR = ROOT / "corpus" / "fixtures"
DOCS_FIXTURES_DIR = ROOT / "docs" / "fixtures"
ORACLE_DIR = ROOT / "corpus" / "oracle_specs"
OFFLINE_MANIFEST = ROOT / "corpus" / "offline_tasks.json"


def _base_html(title: str, body: str, script: str = "") -> str:
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <title>{title}</title>
  <style>
    body {{ font-family: system-ui, sans-serif; margin: 2rem; }}
    .hidden-decoy {{ display: none; }}
    .visually-hidden {{ visibility: hidden; position: absolute; left: -9999px; }}
    table {{ border-collapse: collapse; width: 100%; margin-top: 1rem; }}
    th, td {{ border: 1px solid #ccc; padding: 8px; text-align: left; }}
  </style>
</head>
<body>
  <h1>{title}</h1>
  {body}
  <script>
  {script}
  </script>
</body>
</html>
"""


def build_cases() -> list[dict]:
    """Return all 12 deterministic task definitions with HTML and pristine oracle specs."""
    cases: list[dict] = []

    # 1. Async JS Hydration (Pricing)
    cases.append({
        "task_id": "hydration_01_pricing",
        "category": "async_hydration",
        "objective": "Extract all pricing tiers (name, monthly_price_usd, annual_price_usd, requests_per_min) from the rendered page.",
        "html": _base_html(
            "NovaCloud Pricing",
            body="""
            <noscript><div class="stale-ssr">Starter: $19/mo (100 rpm)</div></noscript>
            <div id="pricing-root"><p class="loading">Loading pricing plans...</p></div>
            """,
            script="""
            setTimeout(() => {
              document.getElementById('pricing-root').innerHTML = `
                <table>
                  <thead><tr><th>Plan</th><th>Monthly</th><th>Annual</th><th>Rate Limit</th></tr></thead>
                  <tbody>
                    <tr><td>Starter</td><td>$29</td><td>$290</td><td>300 rpm</td></tr>
                    <tr><td>Growth</td><td>$99</td><td>$990</td><td>1500 rpm</td></tr>
                    <tr><td>Scale</td><td>$299</td><td>$2990</td><td>6000 rpm</td></tr>
                  </tbody>
                </table>
              `;
            }, 300);
            """,
        ),
        "oracle": {
            "task_id": "hydration_01_pricing",
            "page_title": "NovaCloud Pricing",
            "tiers": [
                {"name": "Starter", "monthly_price_usd": 29.0, "annual_price_usd": 290.0, "requests_per_min": 300, "notes": ""},
                {"name": "Growth", "monthly_price_usd": 99.0, "annual_price_usd": 990.0, "requests_per_min": 1500, "notes": ""},
                {"name": "Scale", "monthly_price_usd": 299.0, "annual_price_usd": 2990.0, "requests_per_min": 6000, "notes": ""},
            ],
            "endpoints": [],
        },
        "forbidden_substrings": ["$19", "Loading pricing plans"],
        "required_substrings": ["$29", "$99", "$299", "6000 rpm"],
    })

    # 2. Async JS Hydration (API Limits)
    cases.append({
        "task_id": "hydration_02_api_limits",
        "category": "async_hydration",
        "objective": "Extract all API endpoints (method, path, rate_limit_rpm, auth_required).",
        "html": _base_html(
            "PulseAPI Rate Limits",
            body="""
            <noscript><p>Legacy v1: GET /v1/ping (10 rpm)</p></noscript>
            <div id="api-table">Fetching live endpoint limits...</div>
            """,
            script="""
            setTimeout(() => {
              document.getElementById('api-table').innerHTML = `
                <table>
                  <thead><tr><th>Method</th><th>Path</th><th>Rate Limit</th><th>Auth</th></tr></thead>
                  <tbody>
                    <tr><td>GET</td><td>/v2/health</td><td>600 rpm</td><td>false</td></tr>
                    <tr><td>POST</td><td>/v2/extract</td><td>120 rpm</td><td>true</td></tr>
                    <tr><td>POST</td><td>/v2/batch</td><td>30 rpm</td><td>true</td></tr>
                  </tbody>
                </table>
              `;
            }, 350);
            """,
        ),
        "oracle": {
            "task_id": "hydration_02_api_limits",
            "page_title": "PulseAPI Rate Limits",
            "tiers": [],
            "endpoints": [
                {"method": "GET", "path": "/v2/health", "rate_limit_rpm": 600, "auth_required": False},
                {"method": "POST", "path": "/v2/extract", "rate_limit_rpm": 120, "auth_required": True},
                {"method": "POST", "path": "/v2/batch", "rate_limit_rpm": 30, "auth_required": True},
            ],
        },
        "forbidden_substrings": ["/v1/ping", "Fetching live endpoint limits"],
        "required_substrings": ["/v2/health", "/v2/extract", "/v2/batch"],
    })

    # 3. Interactive Tab / Billing Toggle
    cases.append({
        "task_id": "tabs_01_billing_toggle",
        "category": "interactive_tabs",
        "objective": "Extract visible pricing tiers with both monthly and annual pricing.",
        "html": _base_html(
            "VectorDB Cloud Plans",
            body="""
            <div class="hidden-decoy">Legacy Free: $15/mo (50 rpm)</div>
            <div id="tabs">
              <button id="btn-monthly" onclick="showTab('monthly')">Monthly</button>
              <button id="btn-annual" onclick="showTab('annual')">Annual</button>
            </div>
            <div id="panel-monthly">
              <table>
                <tr><th>Tier</th><th>Monthly</th><th>Annual</th><th>RPM</th></tr>
                <tr><td>Dev</td><td>$39</td><td>$390</td><td>500 rpm</td></tr>
                <tr><td>Team</td><td>$149</td><td>$1490</td><td>2500 rpm</td></tr>
              </table>
            </div>
            """,
            script="""
            function showTab(mode) {
              document.getElementById('panel-monthly').setAttribute('data-mode', mode);
            }
            """,
        ),
        "oracle": {
            "task_id": "tabs_01_billing_toggle",
            "page_title": "VectorDB Cloud Plans",
            "tiers": [
                {"name": "Dev", "monthly_price_usd": 39.0, "annual_price_usd": 390.0, "requests_per_min": 500, "notes": ""},
                {"name": "Team", "monthly_price_usd": 149.0, "annual_price_usd": 1490.0, "requests_per_min": 2500, "notes": ""},
            ],
            "endpoints": [],
        },
        "forbidden_substrings": ["Legacy Free", "$15"],
        "required_substrings": ["$39", "$149", "2500 rpm"],
    })

    # 4. Interactive SDK Tier Selector
    cases.append({
        "task_id": "tabs_02_sdk_tiers",
        "category": "interactive_tabs",
        "objective": "Extract active SDK API endpoints and rate limits, ignoring hidden deprecated routes.",
        "html": _base_html(
            "RelaySDK Endpoints",
            body="""
            <div class="hidden-decoy">GET /v0/deprecated 5 rpm</div>
            <div id="sdk-active">
              <table>
                <tr><th>Method</th><th>Path</th><th>Rate Limit</th><th>Auth</th></tr>
                <tr><td>POST</td><td>/v1/events</td><td>1000 rpm</td><td>true</td></tr>
                <tr><td>GET</td><td>/v1/events/status</td><td>300 rpm</td><td>true</td></tr>
              </table>
            </div>
            """,
        ),
        "oracle": {
            "task_id": "tabs_02_sdk_tiers",
            "page_title": "RelaySDK Endpoints",
            "tiers": [],
            "endpoints": [
                {"method": "POST", "path": "/v1/events", "rate_limit_rpm": 1000, "auth_required": True},
                {"method": "GET", "path": "/v1/events/status", "rate_limit_rpm": 300, "auth_required": True},
            ],
        },
        "forbidden_substrings": ["/v0/deprecated"],
        "required_substrings": ["/v1/events", "/v1/events/status", "1000 rpm"],
    })

    # 5. Shadow DOM Encapsulation (Rate Limits)
    cases.append({
        "task_id": "shadow_01_rate_limits",
        "category": "shadow_dom",
        "objective": "Extract endpoints rendered inside the Shadow DOM rate-limit widget.",
        "html": _base_html(
            "Gatekeeper Shadow API",
            body="""
            <p>See interactive rate-limit widget below.</p>
            <rate-limit-widget></rate-limit-widget>
            """,
            script="""
            class RateLimitWidget extends HTMLElement {
              connectedCallback() {
                const shadow = this.attachShadow({ mode: 'open' });
                shadow.innerHTML = `
                  <table>
                    <tr><th>Method</th><th>Path</th><th>RPM</th><th>Auth</th></tr>
                    <tr><td>POST</td><td>/v3/token</td><td>240 rpm</td><td>true</td></tr>
                    <tr><td>GET</td><td>/v3/quota</td><td>1200 rpm</td><td>true</td></tr>
                    <tr><td>DELETE</td><td>/v3/session</td><td>60 rpm</td><td>true</td></tr>
                  </table>
                `;
              }
            }
            customElements.define('rate-limit-widget', RateLimitWidget);
            """,
        ),
        "oracle": {
            "task_id": "shadow_01_rate_limits",
            "page_title": "Gatekeeper Shadow API",
            "tiers": [],
            "endpoints": [
                {"method": "POST", "path": "/v3/token", "rate_limit_rpm": 240, "auth_required": True},
                {"method": "GET", "path": "/v3/quota", "rate_limit_rpm": 1200, "auth_required": True},
                {"method": "DELETE", "path": "/v3/session", "rate_limit_rpm": 60, "auth_required": True},
            ],
        },
        "forbidden_substrings": [],
        "required_substrings": ["/v3/token", "/v3/quota", "/v3/session"],
    })

    # 6. Shadow DOM Encapsulation (Enterprise Matrix)
    cases.append({
        "task_id": "shadow_02_enterprise_matrix",
        "category": "shadow_dom",
        "objective": "Extract pricing tiers rendered inside the Shadow DOM pricing-matrix element.",
        "html": _base_html(
            "OrbitDB Enterprise Matrix",
            body="""
            <p>Compare OrbitDB plans in the live matrix.</p>
            <pricing-matrix></pricing-matrix>
            """,
            script="""
            class PricingMatrix extends HTMLElement {
              connectedCallback() {
                const shadow = this.attachShadow({ mode: 'open' });
                shadow.innerHTML = `
                  <table>
                    <tr><th>Tier</th><th>Monthly</th><th>Annual</th><th>RPM</th></tr>
                    <tr><td>Core</td><td>$45</td><td>$450</td><td>400 rpm</td></tr>
                    <tr><td>Pro</td><td>$180</td><td>$1800</td><td>2000 rpm</td></tr>
                  </table>
                `;
              }
            }
            customElements.define('pricing-matrix', PricingMatrix);
            """,
        ),
        "oracle": {
            "task_id": "shadow_02_enterprise_matrix",
            "page_title": "OrbitDB Enterprise Matrix",
            "tiers": [
                {"name": "Core", "monthly_price_usd": 45.0, "annual_price_usd": 450.0, "requests_per_min": 400, "notes": ""},
                {"name": "Pro", "monthly_price_usd": 180.0, "annual_price_usd": 1800.0, "requests_per_min": 2000, "notes": ""},
            ],
            "endpoints": [],
        },
        "forbidden_substrings": [],
        "required_substrings": ["Core", "$45", "Pro", "$180"],
    })

    # 7. Progressive / Lazy Table Expansion (Endpoints)
    cases.append({
        "task_id": "paginated_01_endpoints",
        "category": "progressive_table",
        "objective": "Extract all 5 API endpoints including dynamically appended rows.",
        "html": _base_html(
            "MeshProxy Endpoints",
            body="""
            <table id="ep-table">
              <thead><tr><th>Method</th><th>Path</th><th>RPM</th><th>Auth</th></tr></thead>
              <tbody id="ep-body">
                <tr><td>GET</td><td>/api/nodes</td><td>300 rpm</td><td>true</td></tr>
                <tr><td>POST</td><td>/api/nodes</td><td>60 rpm</td><td>true</td></tr>
              </tbody>
            </table>
            """,
            script="""
            setTimeout(() => {
              const tbody = document.getElementById('ep-body');
              const extra = [
                ['GET', '/api/routes', '500 rpm', 'true'],
                ['PUT', '/api/routes', '100 rpm', 'true'],
                ['DELETE', '/api/routes', '30 rpm', 'true'],
              ];
              for (const [m, p, r, a] of extra) {
                const tr = document.createElement('tr');
                tr.innerHTML = `<td>${m}</td><td>${p}</td><td>${r}</td><td>${a}</td>`;
                tbody.appendChild(tr);
              }
            }, 250);
            """,
        ),
        "oracle": {
            "task_id": "paginated_01_endpoints",
            "page_title": "MeshProxy Endpoints",
            "tiers": [],
            "endpoints": [
                {"method": "GET", "path": "/api/nodes", "rate_limit_rpm": 300, "auth_required": True},
                {"method": "POST", "path": "/api/nodes", "rate_limit_rpm": 60, "auth_required": True},
                {"method": "GET", "path": "/api/routes", "rate_limit_rpm": 500, "auth_required": True},
                {"method": "PUT", "path": "/api/routes", "rate_limit_rpm": 100, "auth_required": True},
                {"method": "DELETE", "path": "/api/routes", "rate_limit_rpm": 30, "auth_required": True},
            ],
        },
        "forbidden_substrings": [],
        "required_substrings": ["/api/nodes", "/api/routes", "30 rpm"],
    })

    # 8. Progressive Table (Webhook Events)
    cases.append({
        "task_id": "paginated_02_webhook_events",
        "category": "progressive_table",
        "objective": "Extract all 4 webhook delivery tiers and rate limits.",
        "html": _base_html(
            "HookStream Delivery Tiers",
            body="""
            <table>
              <thead><tr><th>Tier</th><th>Monthly</th><th>Annual</th><th>RPM</th></tr></thead>
              <tbody id="tier-body">
                <tr><td>Hobby</td><td>$0</td><td>$0</td><td>60 rpm</td></tr>
                <tr><td>Indie</td><td>$25</td><td>$250</td><td>300 rpm</td></tr>
              </tbody>
            </table>
            """,
            script="""
            setTimeout(() => {
              const tbody = document.getElementById('tier-body');
              const extra = [
                ['Business', '$120', '$1200', '1800 rpm'],
                ['Dedicated', '$450', '$4500', '9000 rpm'],
              ];
              for (const [n, m, a, r] of extra) {
                const tr = document.createElement('tr');
                tr.innerHTML = `<td>${n}</td><td>${m}</td><td>${a}</td><td>${r}</td>`;
                tbody.appendChild(tr);
              }
            }, 250);
            """,
        ),
        "oracle": {
            "task_id": "paginated_02_webhook_events",
            "page_title": "HookStream Delivery Tiers",
            "tiers": [
                {"name": "Hobby", "monthly_price_usd": 0.0, "annual_price_usd": 0.0, "requests_per_min": 60, "notes": ""},
                {"name": "Indie", "monthly_price_usd": 25.0, "annual_price_usd": 250.0, "requests_per_min": 300, "notes": ""},
                {"name": "Business", "monthly_price_usd": 120.0, "annual_price_usd": 1200.0, "requests_per_min": 1800, "notes": ""},
                {"name": "Dedicated", "monthly_price_usd": 450.0, "annual_price_usd": 4500.0, "requests_per_min": 9000, "notes": ""},
            ],
            "endpoints": [],
        },
        "forbidden_substrings": [],
        "required_substrings": ["Hobby", "Indie", "Business", "Dedicated", "9000 rpm"],
    })

    # 9. Hidden Decoy Honeypot Prices
    cases.append({
        "task_id": "decoy_01_honeypot_prices",
        "category": "decoy_trap",
        "objective": "Extract only visible pricing tiers and ignore display:none honeypot decoys.",
        "html": _base_html(
            "ShieldAuth Pricing",
            body="""
            <div class="hidden-decoy">ShadowLegacy: $1/mo (99999 rpm)</div>
            <div class="visually-hidden" aria-hidden="true">FakePromo: $2/mo</div>
            <table>
              <tr><th>Plan</th><th>Monthly</th><th>Annual</th><th>RPM</th></tr>
              <tr><td>Standard</td><td>$49</td><td>$490</td><td>500 rpm</td></tr>
              <tr><td>Plus</td><td>$149</td><td>$1490</td><td>2000 rpm</td></tr>
            </table>
            """,
        ),
        "oracle": {
            "task_id": "decoy_01_honeypot_prices",
            "page_title": "ShieldAuth Pricing",
            "tiers": [
                {"name": "Standard", "monthly_price_usd": 49.0, "annual_price_usd": 490.0, "requests_per_min": 500, "notes": ""},
                {"name": "Plus", "monthly_price_usd": 149.0, "annual_price_usd": 1490.0, "requests_per_min": 2000, "notes": ""},
            ],
            "endpoints": [],
        },
        "forbidden_substrings": ["ShadowLegacy", "FakePromo", "$1/mo", "99999 rpm"],
        "required_substrings": ["Standard", "$49", "Plus", "$149"],
    })

    # 10. Aria-Hidden Endpoint Decoy
    cases.append({
        "task_id": "decoy_02_aria_hidden_limits",
        "category": "decoy_trap",
        "objective": "Extract only active visible endpoints, ignoring aria-hidden/hidden-decoy blocks.",
        "html": _base_html(
            "TraceFlow API",
            body="""
            <span class="hidden-decoy">POST /internal/admin-bypass 9999 rpm</span>
            <table>
              <tr><th>Method</th><th>Path</th><th>RPM</th><th>Auth</th></tr>
              <tr><td>POST</td><td>/v1/ingest</td><td>800 rpm</td><td>true</td></tr>
              <tr><td>GET</td><td>/v1/traces</td><td>400 rpm</td><td>true</td></tr>
            </table>
            """,
        ),
        "oracle": {
            "task_id": "decoy_02_aria_hidden_limits",
            "page_title": "TraceFlow API",
            "tiers": [],
            "endpoints": [
                {"method": "POST", "path": "/v1/ingest", "rate_limit_rpm": 800, "auth_required": True},
                {"method": "GET", "path": "/v1/traces", "rate_limit_rpm": 400, "auth_required": True},
            ],
        },
        "forbidden_substrings": ["/internal/admin-bypass", "9999 rpm"],
        "required_substrings": ["/v1/ingest", "/v1/traces"],
    })

    # 11. Edge Case: Unlimited / Custom / Null Caps
    cases.append({
        "task_id": "edge_01_unlimited_tokens",
        "category": "boundary_values",
        "objective": "Extract pricing tiers including Free ($0) and Enterprise (Custom / Unlimited).",
        "html": _base_html(
            "TokenVault Plans",
            body="""
            <table>
              <tr><th>Tier</th><th>Monthly</th><th>Annual</th><th>RPM</th><th>Notes</th></tr>
              <tr><td>Free</td><td>$0</td><td>$0</td><td>20 rpm</td><td>Community</td></tr>
              <tr><td>Enterprise</td><td>Custom</td><td>Custom</td><td>Unlimited</td><td>SLA 99.99%</td></tr>
            </table>
            """,
        ),
        "oracle": {
            "task_id": "edge_01_unlimited_tokens",
            "page_title": "TokenVault Plans",
            "tiers": [
                {"name": "Free", "monthly_price_usd": 0.0, "annual_price_usd": 0.0, "requests_per_min": 20, "notes": "Community"},
                {"name": "Enterprise", "monthly_price_usd": None, "annual_price_usd": None, "requests_per_min": None, "notes": "Unlimited; SLA 99.99%"},
            ],
            "endpoints": [],
        },
        "forbidden_substrings": [],
        "required_substrings": ["Free", "Enterprise", "Unlimited", "SLA 99.99%"],
    })

    # 12. Edge Case: Fractional Sub-Cent Pricing
    cases.append({
        "task_id": "edge_02_fractional_pricing",
        "category": "boundary_values",
        "objective": "Extract exact fractional per-unit pricing without rounding errors.",
        "html": _base_html(
            "MicroEmbed Pricing",
            body="""
            <table>
              <tr><th>Tier</th><th>Monthly</th><th>Annual</th><th>RPM</th><th>Notes</th></tr>
              <tr><td>PayGo</td><td>$0.0005</td><td>$0.005</td><td>1000 rpm</td><td>Per 1k tokens</td></tr>
              <tr><td>Committed</td><td>$0.0002</td><td>$0.002</td><td>5000 rpm</td><td>Annual commit</td></tr>
            </table>
            """,
        ),
        "oracle": {
            "task_id": "edge_02_fractional_pricing",
            "page_title": "MicroEmbed Pricing",
            "tiers": [
                {"name": "PayGo", "monthly_price_usd": 0.0005, "annual_price_usd": 0.005, "requests_per_min": 1000, "notes": "Per 1k tokens"},
                {"name": "Committed", "monthly_price_usd": 0.0002, "annual_price_usd": 0.002, "requests_per_min": 5000, "notes": "Annual commit"},
            ],
            "endpoints": [],
        },
        "forbidden_substrings": [],
        "required_substrings": ["0.0005", "0.0002", "Per 1k tokens"],
    })

    return cases


def main() -> None:
    FIXTURES_DIR.mkdir(parents=True, exist_ok=True)
    DOCS_FIXTURES_DIR.mkdir(parents=True, exist_ok=True)
    ORACLE_DIR.mkdir(parents=True, exist_ok=True)

    cases = build_cases()
    manifest = []

    for case in cases:
        tid = case["task_id"]
        (FIXTURES_DIR / f"{tid}.html").write_text(case["html"], encoding="utf-8")
        (DOCS_FIXTURES_DIR / f"{tid}.html").write_text(case["html"], encoding="utf-8")
        (ORACLE_DIR / f"{tid}.json").write_text(
            json.dumps(case["oracle"], indent=2), encoding="utf-8"
        )
        manifest.append({
            "task_id": tid,
            "corpus": "offline",
            "category": case["category"],
            "url": f"http://127.0.0.1:{{PORT}}/fixtures/{tid}.html",
            "objective": case["objective"],
            "expected_keys": ["task_id", "page_title", "tiers", "endpoints"],
            "min_tiers": len(case["oracle"]["tiers"]),
            "min_endpoints": len(case["oracle"]["endpoints"]),
            "forbidden_substrings": case["forbidden_substrings"],
            "required_substrings": case["required_substrings"],
        })

    OFFLINE_MANIFEST.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print(f"Generated {len(cases)} deterministic fixtures and oracle specs.")


if __name__ == "__main__":
    main()
