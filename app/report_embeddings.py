"""Embeddings from the course gateway, shared by the passage loader and report search."""

import json
import os
from collections.abc import Sequence
from dataclasses import dataclass
from functools import lru_cache
from math import isfinite

from openai import OpenAI

MODEL = "text-embedding-3-small"
DIMENSIONS = 1536
USD_PER_TOKEN = 0.02 / 1_000_000


@dataclass(frozen=True)
class Embeddings:
    vectors: list[str]  # pgvector's text representation, always bound as a parameter
    tokens: int


def vector_text(values: Sequence[float]) -> str:
    if len(values) != DIMENSIONS or not all(isfinite(n) for n in values) or not any(values):
        raise ValueError("The embedding is invalid.")
    return json.dumps(list(values), separators=(",", ":"))


def gateway_embeddings(texts: Sequence[str]) -> Embeddings:
    with OpenAI(api_key=os.environ["LLM_API_KEY"], base_url=os.environ["LLM_BASE_URL"], timeout=20.0) as client:
        response = client.embeddings.create(model=MODEL, input=list(texts), encoding_format="float")
    ordered = sorted(response.data, key=lambda row: row.index)
    if [row.index for row in ordered] != list(range(len(texts))):
        raise ValueError("The gateway returned an incomplete set of embeddings.")
    return Embeddings([vector_text(row.embedding) for row in ordered], response.usage.prompt_tokens)


@lru_cache(maxsize=128)
def query_vector(text: str) -> str:
    """Filters and Show more can reuse the same query vector."""
    return gateway_embeddings([text]).vectors[0]
