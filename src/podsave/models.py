from __future__ import annotations

from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field

RunStatus = Literal["complete", "transcript_only", "failed"]
InsightKind = Literal["insight", "quote", "spicy_take"]
ExtractionAuth = Literal["auto", "api_key", "subscription"]


class VideoMeta(BaseModel):
    """Metadata about a YouTube video, populated from yt-dlp before download."""

    video_id: str
    url: str
    title: str
    channel: str
    published: date | None = None
    duration_sec: int


class StageCost(BaseModel):
    """Estimate and provenance for one paid stage."""

    status: Literal["estimated", "cached", "subscription", "unknown_pricing", "unknown_usage"]
    usd: float | None = None
    model: str | None = None
    requested_model: str | None = None
    duration_sec: int | None = None
    input_tokens: int | None = None
    output_tokens: int | None = None
    rates_usd: dict[str, float] = Field(default_factory=dict)
    rate_source: str | None = None
    rate_as_of: date | None = None


class CostEstimate(BaseModel):
    """Predicted cost for running a video through the full pipeline."""

    stt: StageCost
    extraction: StageCost


class Insight(BaseModel):
    """One item in the top-10 extraction. Quotes require speaker + start_ms."""

    kind: InsightKind
    text: str
    speaker: str | None = None
    start_ms: int | None = None
    context: str | None = None
    rank: int = Field(ge=1, le=10)


class ExtractionSettings(BaseModel):
    """How extraction is configured to reach OpenAI."""

    openai_api_key: str | None
    extraction_auth: ExtractionAuth
    extraction_model: str


class ExtractionUsage(BaseModel):
    model: str
    input_tokens: int | None = None
    output_tokens: int | None = None


class ExtractionResult(ExtractionUsage):
    """Output of the extraction step: up to 10 ranked insights plus bookkeeping."""

    items: list[Insight]
    prompt_version: str
    speakers: dict[str, str] = Field(default_factory=dict)
    """Letter (A/B/C…) → display name. Low-confidence names already include a `(?)` suffix.

    Empty when the model couldn't identify any speakers; render falls back to "Speaker A".
    """
    focus: str | None = None
    """Free-form focus string the user supplied via `--focus`, or None for broad extraction."""


class RunRecord(BaseModel):
    """One line in ~/.podsave/processed.jsonl. Append-only history of every run."""

    url: str
    video_id: str
    processed_at: datetime
    version: int = Field(ge=1)
    note_path: str | None = None
    transcript_path: str | None = None
    cost_usd: dict[str, float] = Field(default_factory=dict)
    cost_details: dict[str, StageCost] = Field(default_factory=dict)
    duration_sec: int | None = None
    status: RunStatus
    error: str | None = None
    channel: str | None = None
    focus: str | None = None

    def record_cost(self, stage: str, cost: StageCost) -> None:
        self.cost_details[stage] = cost
        if cost.usd is not None:
            self.cost_usd[stage] = cost.usd
        else:
            self.cost_usd.pop(stage, None)
