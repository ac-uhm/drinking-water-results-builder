"""Explore searches the indexed report passages and links each hit to its source page."""

import re
from collections.abc import Callable, Iterator
from dataclasses import dataclass, replace
from datetime import datetime
from urllib.parse import urlencode

import logfire
import psycopg
from openai import OpenAIError
from psycopg.rows import class_row

from app.aliases import aliases_in_query, expand_query, phrase_pattern
from app.peek import Find, peek_url
from app.report_embeddings import query_vector
from app.report_passages import REPORT_TYPES
from app.report_tables import CHECKLIST, QUALIFIER, SAMPLE, checklist_cells

PAGE_SIZE = 10
EXAMPLES = ("holding times", "method blank", "sample preservation")
WORD = re.compile(r"[^\W_]+(?:[-.,][^\W_]+)*")
STOP = frozenset({"a", "an", "and", "are", "as", "at", "be", "by", "did", "do", "for", "from", "how",
                  "in", "is", "it", "of", "on", "or", "that", "the", "to", "was", "were", "when", "with"})
FILTERS = {"doc_type": "Document type", "stage": "Stage", "agency": "Agency", "batch": "Batch"}
METHODS = {"all": "All", "words": "Matching words", "meaning": "Similar meaning"}


@dataclass(frozen=True)
class Scope:
    doc_type: tuple[str, ...] = ()
    stage: tuple[str, ...] = ()
    agency: tuple[str, ...] = ()
    batch: tuple[str, ...] = ()

    def values(self, key: str) -> tuple[str, ...]:
        return getattr(self, key)


@dataclass(frozen=True)
class Search:
    query: str
    scope: Scope
    limit: int
    match: str = "all"

    def href(self) -> str:
        pairs = [(key, value) for key in FILTERS for value in self.scope.values(key)]
        pairs += [("q", self.query)] if self.query else []
        pairs += [("match", self.match)] if self.match != "all" else []
        pairs += [("limit", str(self.limit))] if self.limit > PAGE_SIZE else []
        query = urlencode(pairs)
        return f"/search?{query}" if query else "/search"


def ask_from(q: str, limit: int, match: str, getlist: Callable[[str], list[str]]) -> Search:
    scope = Scope(**{key: tuple(sorted({value.strip()[:80] for value in getlist(key) if value.strip()}))
                     for key in FILTERS})
    return Search(q.strip()[:300].strip(), scope, max(PAGE_SIZE, min(5000, limit)),
                  match if match in METHODS else "all")


@dataclass(frozen=True)
class Match:
    text: str
    doc_code: str
    title: str
    url: str
    batch: str
    role: str
    page_number: int
    passage_number: int
    has_thumbnail: bool
    has_page_image: bool
    first_page: str = ""
    listed: str = ""

    @property
    def doc_href(self) -> str:
        return f"/batches/{self.batch}/documents/{self.doc_code}"

    @property
    def cover_peek(self) -> str:
        return peek_url(self.doc_code, 1, self.batch, Find(), self.title)

    @property
    def href(self) -> str:
        if not self.has_page_image:
            return f"{self.url}#page={self.page_number}"
        return f"{self.doc_href}?page={self.page_number}"

    @property
    def peek(self) -> str:
        return peek_url(self.doc_code, self.page_number, self.batch, Find(passage=self.passage_number), self.title)

    @property
    def thumbnail(self) -> str:
        return f"/documents/{self.doc_code}/pages/{self.page_number if self.has_thumbnail else 1}/thumbnail.jpg"


@dataclass(frozen=True)
class Excerpt:
    hit: Match
    parts: list[tuple[str, bool]]
    matching_words: bool
    report_type: str
    headers: tuple[str, ...] = ()
    cells: tuple[list[tuple[str, bool]], ...] = ()


def _variation(phrase: str) -> str:
    last = phrase.split()[-1]
    if len(last) < 4 or not last.isalpha() or last.isupper() or last.lower().endswith(("ss", "us", "is")):
        return phrase_pattern(phrase)
    stem = phrase[:-1] if last.lower().endswith("s") else phrase
    return phrase_pattern(stem, "s?")


@dataclass(frozen=True)
class SearchWords:
    mark: re.Pattern[str] | None
    alias: re.Pattern[str] | None
    required: tuple[re.Pattern[str], ...]

    def matches(self, text: str) -> bool:
        return bool((self.alias and self.alias.search(text)) or
                    (self.required and all(pattern.search(text) for pattern in self.required)))


def _term_regex(query: str, aliases: tuple[str, ...]) -> SearchWords:
    words = {word for word in WORD.findall(query) if word.casefold() not in STOP}
    phrases = {*aliases, *words}
    if words and " " in query:
        phrases.add(query)
    patterns = [_variation(phrase) for phrase in sorted(phrases, key=lambda term: (-len(term), term.casefold()))]
    mark = re.compile("|".join(patterns), re.IGNORECASE) if patterns else None
    alias = re.compile("|".join(phrase_pattern(name) for name in aliases), re.IGNORECASE) if aliases else None
    return SearchWords(mark, alias, tuple(re.compile(_variation(word), re.IGNORECASE) for word in words))


def _pieces(text: str, pattern: re.Pattern[str] | None) -> Iterator[tuple[str, bool]]:
    """The passage in ordinary text chunks, leaving escaping to Jinja."""
    if pattern is None:
        yield text, False
        return
    at = 0
    for match in pattern.finditer(text):
        yield text[at:match.start()], False
        yield match[0], True
        at = match.end()
    yield text[at:], False


def excerpt(hit: Match, words: SearchWords) -> Excerpt:
    text = re.sub(r"(?<=-)[ \t]*\n[ \t]*(?=\w)", "", hit.text).replace("\uf0b7", "•")
    readable = "\n\n".join(" ".join(block.split()) for block in re.split(r"\n\s*\n", text) if block.strip())
    matching = words.matches(readable)
    pattern = words.mark if matching else None
    parts = list(_pieces(readable, pattern))
    headers, fields = _columns(hit.text)
    return Excerpt(hit, parts, matching, REPORT_TYPES[hit.role], headers,
                   tuple(list(_pieces(value, pattern)) for value in fields))


def _columns(text: str) -> tuple[tuple[str, ...], list[str]]:
    cells = text.split("\t")
    if checklist_cells(text):
        return CHECKLIST, cells
    if len(cells) == 3:
        return ("Review_Questions", "Yes/No/NA", "Comment"), cells
    if len(cells) == 2:
        if QUALIFIER.fullmatch(cells[0]):
            return ("Data qualifier", "Definition"), cells
        if all(SAMPLE.fullmatch(cell) for cell in cells):
            return ("Incorrect Sample ID", "Correct Sample ID"), cells
        return ("Question", "Response"), cells
    return (), []


def _choices(conn: psycopg.Connection) -> dict[str, list[str]]:
    rows = conn.execute("""
        SELECT DISTINCT bd.role, b.flushing_stage::text, b.agency, b.batch_code
        FROM batch_documents bd JOIN batches b ON b.id = bd.batch_id
        WHERE bd.role = ANY(%s) AND EXISTS (
            SELECT FROM pages p JOIN passages s ON s.page_id = p.id WHERE p.document_id = bd.document_id
        )
        """, (list(REPORT_TYPES),)).fetchall()
    return {key: sorted({row[i] for row in rows}) for i, key in enumerate(FILTERS)}


def _nearest(conn: psycopg.Connection, search: Search, vector: str) -> list[Match]:
    filters = [list(search.scope.values(key)) for key in FILTERS]
    return conn.cursor(row_factory=class_row(Match)).execute("""
        SELECT s.text, d.doc_code, d.title, d.url, ref.batch, ref.role, p.page_number,
               s.passage_number, EXISTS (
                   SELECT FROM page_images i WHERE i.page_id = p.id AND i.kind = 'thumbnail'
               ) AS has_thumbnail, EXISTS (
                   SELECT FROM page_images i WHERE i.page_id = p.id AND i.kind = 'page'
               ) AS has_page_image, coalesce(left(cover.text, 2200), '') AS first_page,
               coalesce(d.date_as_listed, '') AS listed
        FROM passages s
        JOIN pages p ON p.id = s.page_id
        JOIN documents d ON d.id = p.document_id
        LEFT JOIN pages cover ON cover.document_id = d.id AND cover.page_number = 1
        JOIN LATERAL (
            SELECT b.batch_code AS batch, bd.role
            FROM batch_documents bd JOIN batches b ON b.id = bd.batch_id
            WHERE bd.document_id = d.id AND bd.role = ANY(%s)
              AND (cardinality(%s::text[]) = 0 OR bd.role = ANY(%s))
              AND (cardinality(%s::text[]) = 0 OR b.flushing_stage::text = ANY(%s))
              AND (cardinality(%s::text[]) = 0 OR b.agency = ANY(%s))
              AND (cardinality(%s::text[]) = 0 OR b.batch_code = ANY(%s))
            ORDER BY b.batch_code, bd.role LIMIT 1
        ) ref ON true
        WHERE d.duplicate_of IS NULL
        ORDER BY s.embedding <=> %s::vector, d.doc_code, p.page_number, s.passage_number
        """, (list(REPORT_TYPES), *(values for group in filters for values in (group, group)), vector)).fetchall()


def _cover_details(hit: Match) -> tuple[str, str, bool]:
    """Use cover-page organizations and explicitly printed dates where the layout names them."""
    text = hit.first_page[:2200]
    organizations = (
        (r"(?im)^AECOM\s*$", "AECOM"), (r"Weston Solutions, Inc\.", "Weston Solutions"),
        (r"Identification System \(PHILIS", "EPA PHILIS"), (r"www\.eds-pa\.com", "EDS"),
        (r"Eurofins Eaton Analytical, LLC Project Manager", "Eurofins Eaton Analytical"),
    )
    author = next((name for pattern, name in organizations if re.search(pattern, text)), "")
    printed = re.search(r"(?im)(?:^Date[ \t]*:?\s*|\bdated\s+)([A-Z][a-z]+ \d{1,2}, \d{4}|\d{2}-\d{2}-\d{4})", text)
    if printed:
        raw = printed[1]
        try:
            date = datetime.strptime(raw, "%B %d, %Y" if raw[0].isalpha() else "%m-%d-%Y").date()
        except ValueError:
            pass
        else:
            return author, f"{date.day} {date:%b %Y}", True
    return author, hit.listed, False


def _groups(results: list[Excerpt]) -> list[dict[str, object]]:
    groups: dict[str, list[Excerpt]] = {}
    for result in results:
        groups.setdefault(result.hit.doc_code, []).append(result)
    return [{"hit": items[0].hit, "type": items[0].report_type, "passages": items,
             "details": _cover_details(items[0].hit)} for items in groups.values()]


def _menus(search: Search, choices: dict[str, list[str]]) -> list[dict[str, object]]:
    labels = {**REPORT_TYPES, "2": "Stage 2", "4": "Stage 4"}
    return [{"key": key, "label": label, "options": [(value, labels.get(value, value), value in search.scope.values(key))
                                                    for value in sorted(set(choices[key]) | set(search.scope.values(key)))],
             "clear": replace(search, scope=replace(search.scope, **{key: ()}), limit=PAGE_SIZE).href()}
            for key, label in FILTERS.items()]


def page_context(conn: psycopg.Connection, search: Search,
                 embed: Callable[[str], str] | None = None) -> dict[str, object]:
    choices = _choices(conn)
    hits: list[Match] = []
    results: list[Excerpt] = []
    shown: list[Excerpt] = []
    aliases = expand_query(search.query)
    pattern = _term_regex(search.query, aliases_in_query(search.query))
    unavailable = False
    if search.query:
        with logfire.span("Report passage search", query_length=len(search.query)) as span:
            if choices["batch"] and all(not selected or set(selected).intersection(choices[key])
                                        for key in FILTERS if (selected := search.scope.values(key))):
                expanded = " ".join((search.query, *aliases))
                try:
                    vector = (embed or query_vector)(expanded)
                except (KeyError, OpenAIError, ValueError):
                    unavailable = True
                else:
                    hits = _nearest(conn, search, vector)
            results = [excerpt(hit, pattern) for hit in hits]
            shown = results if search.match == "all" else [
                result for result in results if result.matching_words == (search.match == "words")]
            span.set_attribute("result_count", min(len(shown), search.limit))
    words = sum(result.matching_words for result in results)
    counts = {"all": len(results), "words": words, "meaning": len(results) - words}
    groups = _groups(shown[:search.limit])
    return {
        "step": "explore", "search": search, "menus": _menus(search, choices), "groups": groups,
        "modes": [(key, label, counts[key], replace(search, match=key, limit=PAGE_SIZE).href())
                  for key, label in METHODS.items()],
        "result_count": min(len(shown), search.limit), "document_count": len(groups),
        "scope_count": len({hit.doc_code for hit in hits}),
        "examples": [(q, replace(search, query=q, limit=PAGE_SIZE).href()) for q in EXAMPLES],
        "next": replace(search, limit=search.limit + PAGE_SIZE).href() if len(shown) > search.limit else "",
        "clear_query": replace(search, query="", match="all", limit=PAGE_SIZE).href(),
        "clear": Search(search.query, Scope(), PAGE_SIZE).href(),
        "unavailable": unavailable, "indexed": bool(choices["batch"]),
    }
