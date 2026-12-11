"""A run's model usage and cost, read from its messages and saved on the run (D-041, D-078, D-091)."""

from dataclasses import dataclass
from decimal import Decimal

import psycopg
from pydantic_ai.messages import ModelMessage, ModelResponse

from app.costs import RequestTokens, run_cost


@dataclass(frozen=True)
class RunTotals:
    requests: int
    input_tokens: int
    output_tokens: int
    cache_read_tokens: int
    cache_write_tokens: int
    cost_usd: Decimal | None


def totals(model_name: str, messages: list[ModelMessage]) -> RunTotals:
    """Each model response's own usage, summed; the cost prices each request separately."""
    requests = [RequestTokens(m.usage.input_tokens, m.usage.cache_read_tokens, m.usage.cache_write_tokens,
                              m.usage.output_tokens)
                for m in messages if isinstance(m, ModelResponse)]
    return RunTotals(
        requests=len(requests),
        input_tokens=sum(r.input for r in requests),
        output_tokens=sum(r.output for r in requests),
        cache_read_tokens=sum(r.cache_read for r in requests),
        cache_write_tokens=sum(r.cache_write for r in requests),
        cost_usd=run_cost(model_name, requests),
    )


def save_totals(conn: psycopg.Connection, run_id: int, run: RunTotals) -> None:
    conn.execute(
        "UPDATE runs SET requests = %s, input_tokens = %s, output_tokens = %s, cache_read_tokens = %s, "
        "cache_write_tokens = %s, cost_usd = %s WHERE id = %s",
        (run.requests, run.input_tokens, run.output_tokens, run.cache_read_tokens, run.cache_write_tokens,
         run.cost_usd, run_id))
