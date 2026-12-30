"""Duration- and usage-based estimates using published provider list rates."""

from __future__ import annotations

from datetime import date

from podsave.models import CostEstimate, ExtractionUsage, StageCost
from podsave.storage.config import DEFAULT_EXTRACTION_MODEL

ASSEMBLYAI_MODEL = "universal-3-pro"
ASSEMBLYAI_PER_HOUR_USD = 0.21
_ASSEMBLYAI_RATE_SOURCE = "https://www.assemblyai.com/blog/introducing-universal-3-pro"
_OPENAI_RATE_AS_OF = date(2026, 12, 30)
_LONG_CONTEXT_FAMILIES = {"gpt-5.4", "gpt-6.1-terra"}
_OPENAI_RATES = {
    # WHY: a new transcript is written to OpenAI's prompt cache by default, which is billed at $1.25
    # instead of the $1.00 base input rate.
    "gpt-6.1-terra": ("gpt-6.1-terra", 1.25, 5.00),
    "gpt-5.4-mini": ("gpt-5.4-mini", 0.75, 4.50),
    "gpt-5.4-mini-2026-03-17": ("gpt-5.4-mini", 0.75, 4.50),
    "gpt-5.4": ("gpt-5.4", 2.50, 15.00),
    "gpt-5.4-2026-03-05": ("gpt-5.4", 2.50, 15.00),
}

TOKENS_PER_MINUTE_AUDIO = 200  # WHY: ~150 spoken words/min x ~1.3 tokens/word
OUTPUT_TOKENS_PER_RUN = 500  # WHY: 10 insights x ~50 tokens each, padded


def stt_cost(duration_sec: int | None = None, *, model: str | None = None) -> StageCost:
    cost = StageCost(
        status="unknown_usage",
        requested_model=ASSEMBLYAI_MODEL,
        model=model,
        duration_sec=duration_sec,
    )
    if model is not None and model != ASSEMBLYAI_MODEL:
        cost.status = "unknown_pricing"
        return cost
    cost.rates_usd = {"per_hour": ASSEMBLYAI_PER_HOUR_USD}
    cost.rate_source = _ASSEMBLYAI_RATE_SOURCE
    cost.rate_as_of = date(2026, 2, 3)
    if duration_sec is not None:
        cost.status = "estimated"
        cost.usd = round(duration_sec / 3600 * ASSEMBLYAI_PER_HOUR_USD, 4)
    return cost


def extraction_cost(requested_model: str, usage: ExtractionUsage | None = None) -> StageCost:
    cost = StageCost(status="unknown_usage", requested_model=requested_model)
    if usage is not None:
        cost.model = usage.model
        cost.input_tokens = usage.input_tokens
        cost.output_tokens = usage.output_tokens

    rate = _OPENAI_RATES.get(cost.model or requested_model)
    if rate is None:
        cost.status = "unknown_pricing"
        return cost

    family, input_rate, output_rate = rate
    if family in _LONG_CONTEXT_FAMILIES and (cost.input_tokens or 0) > 272_000:
        input_rate *= 2
        output_rate *= 1.5
    cost.rates_usd = {"input_per_million": input_rate, "output_per_million": output_rate}
    cost.rate_source = f"https://developers.openai.com/api/docs/models/{family}"
    cost.rate_as_of = _OPENAI_RATE_AS_OF
    if cost.input_tokens is not None and cost.output_tokens is not None:
        cost.status = "estimated"
        cost.usd = round(
            (cost.input_tokens * input_rate + cost.output_tokens * output_rate) / 1e6, 4
        )
    return cost


def subscription_cost(requested_model: str, usage: ExtractionUsage | None = None) -> StageCost:
    """Extraction on a ChatGPT plan: it uses plan limits and adds no per-token charge."""
    cost = StageCost(status="subscription", usd=0.0, requested_model=requested_model)
    if usage is not None:
        cost.model = usage.model
        cost.input_tokens = usage.input_tokens
        cost.output_tokens = usage.output_tokens
    return cost


def estimate(
    duration_sec: int, model: str = DEFAULT_EXTRACTION_MODEL, *, subscription: bool = False
) -> CostEstimate:
    usage = ExtractionUsage(
        model=model,
        input_tokens=int(duration_sec / 60 * TOKENS_PER_MINUTE_AUDIO),
        output_tokens=OUTPUT_TOKENS_PER_RUN,
    )
    price = subscription_cost if subscription else extraction_cost
    return CostEstimate(stt=stt_cost(duration_sec), extraction=price(model, usage))


def format_duration(seconds: int) -> str:
    """Human-readable duration: `45m 12s` or `2h 13m 04s`."""
    hours, remainder = divmod(seconds, 3600)
    minutes, secs = divmod(remainder, 60)
    if hours:
        return f"{hours}h {minutes:02d}m {secs:02d}s"
    return f"{minutes}m {secs:02d}s"
