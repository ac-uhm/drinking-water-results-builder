"""What a run cost, from each model request's tokens and a dated table of published prices (D-078, D-091).

Ported from Assignment 2's costs.py. Prices are USD per million tokens, kept as Decimal so every cost is
exact. Pydantic AI counts cache reads and cache writes inside input_tokens, so the uncached input is what's
left after both. Each request is priced on its own because Claude's price depends on that request's size.
"""

from dataclasses import dataclass
from datetime import date
from decimal import Decimal

PRICES_AS_OF = date(2026, 12, 11)
MILLION = Decimal(1_000_000)


@dataclass(frozen=True)
class Rates:
    input: Decimal
    cache_write: Decimal
    cache_read: Decimal
    output: Decimal


@dataclass(frozen=True)
class Price:
    standard: Rates
    source: str
    name: str = ""  # how the model is written on screen
    provider: str = ""  # whose published prices these are
    long_prompt: Rates | None = None  # the rates for a request whose prompt is over long_prompt_above tokens
    long_prompt_above: int | None = None
    as_of: date = PRICES_AS_OF  # the day these prices were read from the source


PRICES = {
    # Prompts over 100,000 tokens pay higher prices; cache reads and writes count toward the prompt's length.
    "claude-haiku-5.5": Price(
        standard=Rates(Decimal("0.10"), Decimal("0.125"), Decimal("0.01"), Decimal("0.50")),
        long_prompt=Rates(Decimal("0.50"), Decimal("0.625"), Decimal("0.05"), Decimal("2.50")),
        long_prompt_above=100_000, name="Claude Haiku 5.5", provider="Anthropic",
        source="https://platform.claude.com/docs/en/about-claude/pricing"),
    # OpenAI lists no cache-write charge for this model, so a cache write costs the same as input.
    "gpt-4.1-nano": Price(
        standard=Rates(Decimal("0.10"), Decimal("0.10"), Decimal("0.025"), Decimal("0.40")),
        name="GPT-4.1 nano", provider="OpenAI", source="https://developers.openai.com/api/docs/models/gpt-4.1-nano"),
    # The eval's changed factor (docs/EVALUATIONS.md); Standard speed. Cache writes are the 30-minute rate, the
    # default for automatic caching. Long context starts above 272K input tokens, as the page says under its
    # Ultrafast table.
    "gpt-6-luna": Price(
        standard=Rates(Decimal("0.10"), Decimal("0.125"), Decimal("0.01"), Decimal("0.50")),
        long_prompt=Rates(Decimal("0.20"), Decimal("0.25"), Decimal("0.02"), Decimal("0.75")),
        long_prompt_above=272_000, name="GPT-6 Luna", provider="OpenAI",
        source="https://developers.openai.com/api/docs/pricing", as_of=date(2026, 12, 14)),
}


@dataclass(frozen=True)
class RequestTokens:
    input: int  # every input token, including cache reads and writes
    cache_read: int
    cache_write: int
    output: int


def request_cost(price: Price, tokens: RequestTokens) -> Decimal:
    rates = price.standard
    if price.long_prompt and price.long_prompt_above is not None and tokens.input > price.long_prompt_above:
        rates = price.long_prompt
    uncached = max(tokens.input - tokens.cache_read - tokens.cache_write, 0)
    total = (uncached * rates.input + tokens.cache_write * rates.cache_write
             + tokens.cache_read * rates.cache_read + tokens.output * rates.output)
    return total / MILLION


def run_cost(model: str, requests: list[RequestTokens]) -> Decimal | None:
    """The run's cost in USD, or None for a model with no price in the table (never a made-up $0)."""
    price = PRICES.get(model)
    if price is None:
        return None
    return sum((request_cost(price, tokens) for tokens in requests), Decimal(0))


@dataclass(frozen=True)
class CostLine:
    """What Review shows about a run's cost (D-113, D-117): the line, the hover label, and the page it links to."""

    text: str
    hover: str
    source_url: str
    short: str = ""  # the same amount for the page header and the run's summary, such as "Estimated AI cost $0.0053"


def dollars(cost: Decimal) -> str:
    """A cost to four decimal places, such as $0.0028; below that it says so, so a cost is never shown as $0."""
    if cost <= 0:
        return "$0"
    if cost < Decimal("0.0001"):
        return "less than $0.0001"
    return f"${cost:.4f}"


def cost_line(model: str, cost: Decimal, requests: int) -> CostLine | None:
    """The cost wording of D-117, or None for a model with no price in the table. Under one cent the plain part
    reads "less than 1 cent"; the exact amount is always shown."""
    price = PRICES.get(model)
    if price is None:
        return None
    amount = dollars(cost)
    plain = " (less than 1 cent)" if cost < Decimal("0.01") else ""
    day = price.as_of
    unit = "request" if requests == 1 else "requests"
    return CostLine(
        text=f"Estimated AI cost to read this batch's reports: {amount}{plain}",
        hover=(f"Estimated from {price.provider}'s published prices for {price.name} on {day.day} {day:%B %Y}: "
               f"{amount} for {requests} {unit}"),
        source_url=price.source,
        short=f"Estimated AI cost {amount}{plain}")
