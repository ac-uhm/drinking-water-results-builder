"""Estimate, build on a local database, or transfer the report passage index.

Use --estimate before requesting permission for embeddings. Build with --embed and --vectors PATH
on a dedicated local preview database. With separate permission, use --import-vectors on the
destination to load the same vectors by passage hash. Set DATABASE_URL in the environment.
"""

import argparse
import json
import os
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from itertools import batched
from pathlib import Path

import psycopg
import tiktoken
from psycopg.conninfo import conninfo_to_dict

from app.report_embeddings import (
    MODEL,
    USD_PER_TOKEN,
    Embeddings,
    gateway_embeddings,
    vector_text,
)
from app.report_passages import Passage, stored_passages

LOCK = 184_039_420
BATCH_SIZE = 64
Embedder = Callable[[Sequence[str]], Embeddings]


@dataclass(frozen=True)
class Existing:
    slots: dict[tuple[int, int], str]
    vectors: dict[str, str]


def existing(conn: psycopg.Connection) -> Existing:
    slots: dict[tuple[int, int], str] = {}
    vectors: dict[str, str] = {}
    for page, number, digest, vector in conn.execute(
        "SELECT page_id, passage_number, hash, embedding::text FROM passages ORDER BY id"
    ):
        slots[page, number] = digest
        vectors.setdefault(digest, vector)
    return Existing(slots, vectors)


def to_embed(passages: Sequence[Passage], vectors: dict[str, str]) -> dict[str, str]:
    return {p.digest: p.text for p in passages if p.digest not in vectors}


def plan(passages: Sequence[Passage], vectors: dict[str, str]) -> None:
    missing = to_embed(passages, vectors)
    tokenizer = tiktoken.encoding_for_model(MODEL)
    tokens = sum(len(tokenizer.encode_ordinary(text)) for text in missing.values())
    pages = len({p.page_id for p in passages})
    print(f"{len(passages):,} passages on {pages:,} pages, {len(missing):,} vectors to embed")
    print(f"Estimated input tokens: {tokens:,}; estimated cost: ${tokens * USD_PER_TOKEN:.6f}")


def write(conn: psycopg.Connection, passages: Sequence[Passage], vectors: dict[str, str]) -> None:
    args = [(p.page_id, p.number, p.text, p.digest, vectors[p.digest]) for p in passages]
    with conn.cursor() as cursor:
        cursor.executemany("""
            INSERT INTO passages (page_id, passage_number, text, hash, embedding)
            VALUES (%s, %s, %s, %s, %s::vector)
            ON CONFLICT (page_id, passage_number) DO UPDATE
                SET text = EXCLUDED.text, hash = EXCLUDED.hash, embedding = EXCLUDED.embedding
                WHERE passages.hash IS DISTINCT FROM EXCLUDED.hash
                   OR passages.embedding::text IS DISTINCT FROM EXCLUDED.embedding::text
            """, args)


def remove_stale(conn: psycopg.Connection, passages: Sequence[Passage], state: Existing) -> None:
    stale = state.slots.keys() - {p.slot for p in passages}
    with conn.cursor() as cursor:
        cursor.executemany("DELETE FROM passages WHERE page_id = %s AND passage_number = %s", sorted(stale))


def build(conn: psycopg.Connection, passages: Sequence[Passage], state: Existing, embed: Embedder) -> int:
    """Save each completed batch so reruns can resume without paying again for those hashes."""
    unchanged = [p for p in passages if p.digest in state.vectors and state.slots.get(p.slot) != p.digest]
    pending: dict[str, list[Passage]] = {}
    for passage in passages:
        if passage.digest not in state.vectors:
            pending.setdefault(passage.digest, []).append(passage)
    with conn.transaction():
        write(conn, unchanged, state.vectors)
    tokens = 0
    for group in batched(pending, BATCH_SIZE):
        result = embed([pending[digest][0].text for digest in group])
        state.vectors.update(zip(group, result.vectors, strict=True))
        tokens += result.tokens
        with conn.transaction():
            write(conn, [p for digest in group for p in pending[digest]], state.vectors)
        print(f"Embedded {len(group):,} passages, {result.tokens:,} input tokens (${result.tokens * USD_PER_TOKEN:.6f})",
              flush=True)
    with conn.transaction():
        remove_stale(conn, passages, state)
    return tokens


def export_vectors(path: Path, conn: psycopg.Connection, passages: Sequence[Passage]) -> None:
    saved = existing(conn).vectors
    records = {digest: json.loads(saved[digest]) for digest in sorted({p.digest for p in passages})}
    pending = path.with_suffix(path.suffix + ".tmp")
    with pending.open("w", encoding="utf-8") as file:
        json.dump({"model": MODEL, "vectors": records}, file, separators=(",", ":"))
    pending.replace(path)


def import_vectors(path: Path, conn: psycopg.Connection, passages: Sequence[Passage], state: Existing) -> None:
    with path.open(encoding="utf-8") as file:
        data = json.load(file)
    if data["model"] != MODEL:
        raise ValueError("The file was made with a different embedding model.")
    vectors = {digest: vector_text(values) for digest, values in data["vectors"].items()}
    expected = {p.digest for p in passages}
    if vectors.keys() != expected:
        raise ValueError(f"Source and destination differ: {len(expected - vectors.keys())} missing hashes, "
                         f"{len(vectors.keys() - expected)} extra hashes.")
    with conn.transaction():
        write(conn, passages, vectors)
        remove_stale(conn, passages, state)
    print(f"Loaded {len(passages):,} passages from {len(vectors):,} saved vectors with zero embedding requests.")


def run(args: argparse.Namespace, conn: psycopg.Connection) -> None:
    passages = list(stored_passages(conn))
    if not passages:
        raise ValueError("No report prose found. Load the archive before building the index.")
    state = existing(conn)
    if args.estimate:
        plan(passages, state.vectors)
    elif args.embed:
        tokens = build(conn, passages, state, gateway_embeddings)
        export_vectors(args.vectors, conn, passages)
        print(f"Saved {len(passages):,} passages. Input tokens: {tokens:,}; cost: ${tokens * USD_PER_TOKEN:.6f}")
    else:
        import_vectors(args.vectors, conn, passages, state)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--estimate", action="store_true")
    action.add_argument("--embed", action="store_true")
    action.add_argument("--import-vectors", action="store_true")
    parser.add_argument("--vectors", type=Path)
    args = parser.parse_args()
    if not args.estimate and args.vectors is None:
        parser.error("--vectors PATH is required")
    url = os.environ["DATABASE_URL"]
    target = conninfo_to_dict(url)
    if args.embed and (target.get("host") not in ("localhost", "127.0.0.1", "::1")
                       or target.get("dbname") in (None, "postgres")):
        parser.error("--embed requires a dedicated local database")
    with psycopg.connect(url, autocommit=True) as conn:
        if not args.estimate:
            conn.execute("SELECT pg_advisory_lock(%s)", (LOCK,))
        run(args, conn)


if __name__ == "__main__":
    main()
