from __future__ import annotations

from podsave.models import ExtractionUsage
from podsave.utils import cost as cost_utils


def test_zero_duration_is_zero_cost() -> None:
    est = cost_utils.estimate(0)
    assert est.stt.usd == 0
    assert est.extraction.input_tokens == 0
    assert est.extraction.usd == 0.0025


def test_one_hour_matches_expected_rate() -> None:
    est = cost_utils.estimate(3600)
    assert est.stt.duration_sec == 3600
    assert est.stt.usd == 0.21
    assert est.extraction.input_tokens == 12_000


def test_nondefault_model_has_its_own_preview_rate() -> None:
    est = cost_utils.estimate(3 * 3600, "gpt-5.4")
    assert est.stt.usd == 0.63
    assert est.extraction.input_tokens == 36_000
    assert est.extraction.usd == 0.0975


def test_large_gpt_5_4_prompts_use_published_long_context_rates() -> None:
    usage = ExtractionUsage(model="gpt-5.4-2026-03-05", input_tokens=280_000, output_tokens=1000)
    assert cost_utils.extraction_cost("gpt-5.4", usage).usd == 1.4225


def test_format_duration_under_hour() -> None:
    assert cost_utils.format_duration(0) == "0m 00s"
    assert cost_utils.format_duration(65) == "1m 05s"
    assert cost_utils.format_duration(2712) == "45m 12s"


def test_format_duration_over_hour() -> None:
    assert cost_utils.format_duration(3600) == "1h 00m 00s"
    assert cost_utils.format_duration(7980) == "2h 13m 00s"


def test_default_model_has_a_published_rate() -> None:
    est = cost_utils.estimate(3600)
    assert est.extraction.model == "gpt-6.1-terra"
    assert est.extraction.usd == 0.0175


def test_large_terra_prompts_use_published_long_context_rates() -> None:
    usage = ExtractionUsage(model="gpt-6.1-terra", input_tokens=280_000, output_tokens=1000)
    assert cost_utils.extraction_cost("gpt-6.1-terra", usage).usd == 0.7075


def test_subscription_extraction_costs_nothing_and_keeps_its_usage() -> None:
    usage = ExtractionUsage(model="unlisted-model", input_tokens=900, output_tokens=80)
    cost = cost_utils.subscription_cost("unlisted-model", usage)
    assert (cost.status, cost.usd) == ("subscription", 0.0)
    assert (cost.model, cost.input_tokens, cost.output_tokens) == ("unlisted-model", 900, 80)
    assert cost.rates_usd == {}
