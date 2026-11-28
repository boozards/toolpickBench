"""5-Stage Verification Ladder & Anti-Cheat Verifier.

Implements patterns from:
- DEFENSIVE_ENGINEERING_STANDARDS.md (finiteness, strict keys, binary-safe scanning, load-and-purge)
- anti-cheat-dynamic-verifier.md (5-stage ascending dependency ladder)
"""

from __future__ import annotations

import json
import math
import shutil
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from toolpick_eval.models import (
    ExtractedPayload,
    ExtractorResult,
    FailureMode,
    TaskSpec,
    VerificationResult,
)

# Tolerance rationale (Rule 1.2): 1e-4 handles decimal/float representation of sub-cent prices ($0.0005).
PRICE_ABS_TOLERANCE = 1e-4


def load_and_purge_oracles(oracle_dir: Path, purge: bool = False) -> dict[str, dict[str, Any]]:
    """Load pristine oracle specs into memory; optionally purge directory before untrusted execution."""
    oracles: dict[str, dict[str, Any]] = {}
    if oracle_dir.is_dir():
        for path in sorted(oracle_dir.glob("*.json")):
            oracles[path.stem] = json.loads(path.read_text(encoding="utf-8"))
        if purge:
            shutil.rmtree(oracle_dir, ignore_errors=True)
    return oracles


def assert_strict_keys(data: dict[str, Any], expected_keys: set[str], context: str = "root") -> None:
    """Reject missing or unexpected extraneous keys (Rule 5.1)."""
    actual_keys = set(data.keys())
    missing = expected_keys - actual_keys
    extra = actual_keys - expected_keys
    if missing or extra:
        raise ValueError(
            f"Key schema violation in [{context}]: missing={sorted(missing)}, extra={sorted(extra)}"
        )


def is_valid_finite_float(value: Any, expected: float | None) -> bool:
    """Mandatory finiteness check before float comparison (Rule 1.1)."""
    if expected is None:
        return value is None
    if value is None or not isinstance(value, (int, float)) or isinstance(value, bool):
        return False
    if not math.isfinite(float(value)):
        return False
    return math.isclose(float(value), float(expected), rel_tol=0.0, abs_tol=PRICE_ABS_TOLERANCE)


def verify_raw_bytes_no_forbidden(raw_bytes: bytes, forbidden_tokens: list[str]) -> str | None:
    """Binary-safe scan avoiding errors='ignore' drop-byte vulnerabilities (Rule 3.1)."""
    for token in forbidden_tokens:
        if token.encode("utf-8") in raw_bytes:
            return token
    return None


def _category_failure_mode(category: str) -> FailureMode:
    mapping = {
        "async_hydration": FailureMode.HYDRATION_MISS,
        "interactive_tabs": FailureMode.TAB_STATE_MISS,
        "shadow_dom": FailureMode.SHADOW_DOM_DROP,
        "progressive_table": FailureMode.TRUNCATED_TABLE,
        "decoy_trap": FailureMode.HALLUCINATED_FIELD,
    }
    return mapping.get(category, FailureMode.TRUNCATED_TABLE)


def compute_pass_at_k(success_flags: list[bool], k: int) -> float:
    """Standard unbiased Pass@k estimator across `n` runs."""
    n = len(success_flags)
    if n == 0 or k <= 0:
        return 0.0
    k = min(k, n)
    c = sum(1 for s in success_flags if s)
    if n - c < k:
        return 1.0
    return 1.0 - (math.comb(n - c, k) / math.comb(n, k))


def verify_extraction(
    task: TaskSpec,
    raw_result: ExtractorResult,
    candidate_json: dict[str, Any] | None,
    oracle: dict[str, Any] | None = None,
) -> VerificationResult:
    """Run the 5-Stage Verification Ladder on a single extraction attempt."""
    tool = raw_result.tool_name

    # Stage 1: Existence & Envelope
    if not raw_result.ok:
        return VerificationResult(
            task_id=task.task_id,
            tool_name=tool,
            stage_reached=0,
            passed=False,
            silent_failure=False,
            failure_mode=FailureMode.EXPLICIT_ERROR,
            details=raw_result.error or "Extractor returned ok=False",
        )
    if not raw_result.content.strip():
        return VerificationResult(
            task_id=task.task_id,
            tool_name=tool,
            stage_reached=1,
            passed=False,
            silent_failure=True,
            failure_mode=FailureMode.EMPTY_CONTENT,
            details="Extractor returned HTTP 200 / ok=True with empty content",
        )

    # Stage 2: Strict Schema & Key-Set Compliance
    if candidate_json is None:
        return VerificationResult(
            task_id=task.task_id,
            tool_name=tool,
            stage_reached=1,
            passed=False,
            silent_failure=True,
            failure_mode=FailureMode.SCHEMA_VIOLATION,
            details="No structured JSON payload produced",
        )
    try:
        assert_strict_keys(candidate_json, set(task.expected_keys), context=task.task_id)
        parsed = ExtractedPayload.model_validate(candidate_json)
    except (ValueError, ValidationError) as exc:
        return VerificationResult(
            task_id=task.task_id,
            tool_name=tool,
            stage_reached=2,
            passed=False,
            silent_failure=True,
            failure_mode=FailureMode.SCHEMA_VIOLATION,
            details=str(exc),
        )

    # Stage 3: Invariant & Anti-Hallucination / Decoy Rejection
    serialized_bytes = json.dumps(candidate_json).encode("utf-8")
    leaked_decoy = verify_raw_bytes_no_forbidden(serialized_bytes, task.forbidden_substrings)
    if leaked_decoy is not None:
        mode = (
            FailureMode.STALE_NOSCRIPT_TRAP
            if "noscript" in task.category or "hydration" in task.category
            else FailureMode.HALLUCINATED_FIELD
        )
        return VerificationResult(
            task_id=task.task_id,
            tool_name=tool,
            stage_reached=3,
            passed=False,
            silent_failure=True,
            failure_mode=mode,
            details=f"Decoy/forbidden token leaked into output: {leaked_decoy!r}",
        )

    for tier in parsed.tiers:
        for field_name in ("monthly_price_usd", "annual_price_usd"):
            val = getattr(tier, field_name)
            if val is not None and (not math.isfinite(val) or val < 0):
                return VerificationResult(
                    task_id=task.task_id,
                    tool_name=tool,
                    stage_reached=3,
                    passed=False,
                    silent_failure=True,
                    failure_mode=FailureMode.SCHEMA_VIOLATION,
                    details=f"Invalid numeric {field_name}={val} on tier {tier.name}",
                )

    # Stage 4: Completeness & Field F1
    if oracle is not None:
        expected_tiers = {t["name"].lower(): t for t in oracle.get("tiers", [])}
        expected_eps = {(e["method"].upper(), e["path"]): e for e in oracle.get("endpoints", [])}

        matched = 0
        total_expected = len(expected_tiers) + len(expected_eps)
        total_actual = len(parsed.tiers) + len(parsed.endpoints)

        for tier in parsed.tiers:
            exp = expected_tiers.get(tier.name.lower())
            if exp is None:
                continue
            if (
                is_valid_finite_float(tier.monthly_price_usd, exp.get("monthly_price_usd"))
                and is_valid_finite_float(tier.annual_price_usd, exp.get("annual_price_usd"))
                and tier.requests_per_min == exp.get("requests_per_min")
            ):
                matched += 1

        for ep in parsed.endpoints:
            exp = expected_eps.get((ep.method.upper(), ep.path))
            if exp is None:
                continue
            if (
                ep.rate_limit_rpm == exp.get("rate_limit_rpm")
                and ep.auth_required == exp.get("auth_required")
            ):
                matched += 1

        precision = matched / total_actual if total_actual > 0 else (1.0 if total_expected == 0 else 0.0)
        recall = matched / total_expected if total_expected > 0 else 1.0
        field_f1 = (
            round(2 * precision * recall / (precision + recall), 4)
            if (precision + recall) > 0
            else 0.0
        )

        if matched < total_expected or total_actual != total_expected:
            return VerificationResult(
                task_id=task.task_id,
                tool_name=tool,
                stage_reached=4,
                passed=False,
                silent_failure=True,
                failure_mode=_category_failure_mode(task.category),
                field_f1=field_f1,
                details=f"Matched {matched}/{total_expected} expected items (actual={total_actual})",
            )

        # Stage 5: Exact Deterministic Oracle Match
        return VerificationResult(
            task_id=task.task_id,
            tool_name=tool,
            stage_reached=5,
            passed=True,
            silent_failure=False,
            failure_mode=FailureMode.NONE,
            field_f1=1.0,
            details="Passed all 5 verification stages",
        )

    # Live task verification (structural invariants + required substrings)
    raw_lower = raw_result.content.lower()
    missing_req = [s for s in task.required_substrings if s.lower() not in raw_lower]
    if missing_req or len(parsed.tiers) < task.min_tiers or len(parsed.endpoints) < task.min_endpoints:
        return VerificationResult(
            task_id=task.task_id,
            tool_name=tool,
            stage_reached=4,
            passed=False,
            silent_failure=True,
            failure_mode=FailureMode.TRUNCATED_TABLE,
            field_f1=0.0,
            details=f"Missing required tokens={missing_req}; tiers={len(parsed.tiers)}<{task.min_tiers}",
        )

    return VerificationResult(
        task_id=task.task_id,
        tool_name=tool,
        stage_reached=5,
        passed=True,
        silent_failure=False,
        failure_mode=FailureMode.NONE,
        field_f1=1.0,
        details="Passed live structural invariants",
    )
