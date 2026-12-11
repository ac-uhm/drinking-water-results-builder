"""A run's cost, worked out by hand from the published prices (app/costs.py). No model is called."""

from decimal import Decimal

from app.costs import PRICES, RequestTokens, request_cost, run_cost


def test_claude_prices_uncached_input_cache_writes_reads_and_output_separately() -> None:
    # 10,000 input tokens: 6,000 read from the cache, 3,000 written to it, 1,000 uncached; 500 output.
    tokens = RequestTokens(input=10_000, cache_read=6_000, cache_write=3_000, output=500)
    # 1,000 x 0.10 + 3,000 x 0.125 + 6,000 x 0.01 + 500 x 0.50 = 100 + 375 + 60 + 250 = 785 per million
    assert request_cost(PRICES["claude-haiku-5.5"], tokens) == Decimal("0.000785")


def test_a_claude_request_over_100000_tokens_pays_the_long_prompt_rates() -> None:
    tokens = RequestTokens(input=100_001, cache_read=0, cache_write=0, output=0)
    assert request_cost(PRICES["claude-haiku-5.5"], tokens) == Decimal(100001) * Decimal("0.50") / 1_000_000


def test_gpt_nano_has_no_cache_write_charge() -> None:
    tokens = RequestTokens(input=2_048, cache_read=1_024, cache_write=0, output=100)
    # 1,024 x 0.10 + 1,024 x 0.025 + 100 x 0.40 = 102.4 + 25.6 + 40 = 168 per million
    assert request_cost(PRICES["gpt-4.1-nano"], tokens) == Decimal("0.000168")


def test_a_run_is_the_sum_of_its_requests_and_an_unpriced_model_has_no_cost() -> None:
    requests = [RequestTokens(1_000, 0, 0, 100), RequestTokens(2_000, 1_000, 0, 100)]
    assert run_cost("gpt-4.1-nano", requests) == Decimal("0.000140") + Decimal("0.000165")
    assert run_cost("some-other-model", requests) is None
