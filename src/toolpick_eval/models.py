"""Strict Pydantic v2 schemas for extraction tasks, tool telemetry, and verification."""

from __future__ import annotations

from enum import Enum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class FailureMode(str, Enum):
    NONE = "NONE"
    EXPLICIT_ERROR = "EXPLICIT_ERROR"
    EMPTY_CONTENT = "EMPTY_CONTENT"
    HYDRATION_MISS = "HYDRATION_MISS"
    STALE_NOSCRIPT_TRAP = "STALE_NOSCRIPT_TRAP"
    TAB_STATE_MISS = "TAB_STATE_MISS"
    SHADOW_DOM_DROP = "SHADOW_DOM_DROP"
    TRUNCATED_TABLE = "TRUNCATED_TABLE"
    SCHEMA_VIOLATION = "SCHEMA_VIOLATION"
    HALLUCINATED_FIELD = "HALLUCINATED_FIELD"


class ExtractorResult(BaseModel):
    """Uniform output envelope returned by every extractor backend."""

    model_config = ConfigDict(extra="forbid")

    tool_name: str
    url: str
    ok: bool
    content: str = ""
    http_status: int | None = None
    latency_ms: float = 0.0
    raw_chars: int = 0
    est_tokens: int = 0
    error: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class PricingTierSpec(BaseModel):
    """Canonical pricing tier schema used by both fixtures and verifier."""

    model_config = ConfigDict(extra="forbid")

    name: str
    monthly_price_usd: float | None = None
    annual_price_usd: float | None = None
    requests_per_min: int | None = None
    notes: str = ""


class EndpointSpec(BaseModel):
    """Canonical API endpoint rate-limit / method schema."""

    model_config = ConfigDict(extra="forbid")

    method: str
    path: str
    rate_limit_rpm: int
    auth_required: bool


class ExtractedPayload(BaseModel):
    """Strict output schema required from extraction / agent runs."""

    model_config = ConfigDict(extra="forbid")

    task_id: str
    page_title: str
    tiers: list[PricingTierSpec] = Field(default_factory=list)
    endpoints: list[EndpointSpec] = Field(default_factory=list)


class TaskSpec(BaseModel):
    """Definition of a single benchmark task (offline fixture or live target)."""

    model_config = ConfigDict(extra="forbid")

    task_id: str
    corpus: str  # "offline" | "live"
    category: str
    url: str
    objective: str
    expected_keys: list[str]
    min_tiers: int = 0
    min_endpoints: int = 0
    forbidden_substrings: list[str] = Field(default_factory=list)
    required_substrings: list[str] = Field(default_factory=list)


class VerificationResult(BaseModel):
    """Result of running the 5-stage verification ladder on one output."""

    model_config = ConfigDict(extra="forbid")

    task_id: str
    tool_name: str
    stage_reached: int = Field(ge=0, le=5)
    passed: bool
    silent_failure: bool
    failure_mode: FailureMode = FailureMode.NONE
    field_f1: float = 0.0
    details: str = ""


class ToolCardEntry(BaseModel):
    """Machine-readable empirical summary for a single extraction tool."""

    model_config = ConfigDict(extra="forbid")

    tool: str
    pass_at_1: float
    pass_at_3: float
    silent_failure_rate: float
    p95_latency_ms: float
    avg_tokens: int
    strong_categories: list[str] = Field(default_factory=list)
    avoid_when: list[str] = Field(default_factory=list)
    notes: str = ""


class BenchmarkCard(BaseModel):
    """Grounded machine-readable benchmark card consumed by agents via FastMCP."""

    model_config = ConfigDict(extra="forbid")

    corpus: str
    generated_at_utc: str
    recommended_default: str
    tools: list[ToolCardEntry] = Field(default_factory=list)
