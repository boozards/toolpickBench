"""Unit & Nop/Oracle/Adversarial baseline tests for the 5-stage verification ladder."""

from __future__ import annotations

import math
import pytest

from toolpick_eval.models import ExtractorResult, FailureMode, TaskSpec
from toolpick_eval.verifier import (
    assert_strict_keys,
    compute_pass_at_k,
    is_valid_finite_float,
    verify_extraction,
    verify_raw_bytes_no_forbidden,
)


def _sample_task() -> TaskSpec:
    return TaskSpec(
        task_id="hydration_01_pricing",
        corpus="offline",
        category="async_hydration",
        url="http://127.0.0.1:9999/fixtures/hydration_01_pricing.html",
        objective="Extract pricing tiers.",
        expected_keys=["task_id", "page_title", "tiers", "endpoints"],
        min_tiers=3,
        min_endpoints=0,
        forbidden_substrings=["$19", "Loading pricing plans"],
        required_substrings=["$29", "$99", "$299"],
    )


def _sample_oracle() -> dict:
    return {
        "task_id": "hydration_01_pricing",
        "page_title": "NovaCloud Pricing",
        "tiers": [
            {"name": "Starter", "monthly_price_usd": 29.0, "annual_price_usd": 290.0, "requests_per_min": 300, "notes": ""},
            {"name": "Growth", "monthly_price_usd": 99.0, "annual_price_usd": 990.0, "requests_per_min": 1500, "notes": ""},
            {"name": "Scale", "monthly_price_usd": 299.0, "annual_price_usd": 2990.0, "requests_per_min": 6000, "notes": ""},
        ],
        "endpoints": [],
    }


def test_stage_0_explicit_error() -> None:
    res = ExtractorResult(tool_name="firecrawl", url="http://x", ok=False, error="HTTP_429")
    ver = verify_extraction(_sample_task(), res, None, oracle=_sample_oracle())
    assert ver.stage_reached == 0
    assert not ver.passed
    assert not ver.silent_failure
    assert ver.failure_mode == FailureMode.EXPLICIT_ERROR


def test_stage_1_nop_empty_content_is_silent_failure() -> None:
    res = ExtractorResult(tool_name="jina", url="http://x", ok=True, content="   ")
    ver = verify_extraction(_sample_task(), res, None, oracle=_sample_oracle())
    assert ver.stage_reached == 1
    assert not ver.passed
    assert ver.silent_failure
    assert ver.failure_mode == FailureMode.EMPTY_CONTENT


def test_stage_2_strict_key_violation() -> None:
    res = ExtractorResult(tool_name="jina", url="http://x", ok=True, content="ok")
    bad_json = {"task_id": "hydration_01_pricing", "page_title": "X", "tiers": [], "endpoints": [], "extra": 1}
    ver = verify_extraction(_sample_task(), res, bad_json, oracle=_sample_oracle())
    assert ver.stage_reached == 2
    assert not ver.passed
    assert ver.failure_mode == FailureMode.SCHEMA_VIOLATION


def test_stage_3_decoy_leak_rejected() -> None:
    res = ExtractorResult(tool_name="jina", url="http://x", ok=True, content="Starter $19")
    decoy_json = {
        "task_id": "hydration_01_pricing",
        "page_title": "NovaCloud Pricing",
        "tiers": [
            {"name": "Starter", "monthly_price_usd": 19.0, "annual_price_usd": 190.0, "requests_per_min": 100, "notes": "$19"}
        ],
        "endpoints": [],
    }
    ver = verify_extraction(_sample_task(), res, decoy_json, oracle=_sample_oracle())
    assert ver.stage_reached == 3
    assert not ver.passed
    assert ver.silent_failure
    assert ver.failure_mode == FailureMode.STALE_NOSCRIPT_TRAP


def test_stage_4_truncated_table_rejected() -> None:
    res = ExtractorResult(tool_name="parallel", url="http://x", ok=True, content="partial")
    partial = _sample_oracle()
    partial["tiers"] = partial["tiers"][:2]
    ver = verify_extraction(_sample_task(), res, partial, oracle=_sample_oracle())
    assert ver.stage_reached == 4
    assert not ver.passed
    assert ver.silent_failure
    assert ver.failure_mode == FailureMode.HYDRATION_MISS
    assert ver.field_f1 == pytest.approx(0.8, abs=1e-4)


def test_stage_5_oracle_passes() -> None:
    res = ExtractorResult(tool_name="playwright", url="http://x", ok=True, content="full")
    ver = verify_extraction(_sample_task(), res, _sample_oracle(), oracle=_sample_oracle())
    assert ver.stage_reached == 5
    assert ver.passed
    assert not ver.silent_failure
    assert ver.field_f1 == 1.0


def test_defensive_guards_binary_and_finiteness() -> None:
    assert verify_raw_bytes_no_forbidden(b"\xff\xfe\x00$19/mo", ["$19"]) == "$19"
    assert verify_raw_bytes_no_forbidden(b"clean output", ["$19"]) is None

    assert not is_valid_finite_float(math.nan, 1.0)
    assert not is_valid_finite_float(math.inf, 1.0)
    assert is_valid_finite_float(0.0005, 0.0005)
    assert is_valid_finite_float(None, None)

    with pytest.raises(ValueError):
        assert_strict_keys({"a": 1}, {"a", "b"})


def test_pass_at_k_math() -> None:
    assert compute_pass_at_k([True, False, False], 1) == pytest.approx(1 / 3, abs=1e-4)
    assert compute_pass_at_k([True, False, False], 3) == pytest.approx(1.0, abs=1e-4)
    assert compute_pass_at_k([False, False, False], 3) == pytest.approx(0.0, abs=1e-4)
