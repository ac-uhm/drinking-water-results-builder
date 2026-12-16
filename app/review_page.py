"""Assembles the queue, Review and rulebook pages, and saves what a reviewer or the maintainer submits.

No FastAPI here: the routes in app/main.py pass in the connection, the signed-in user and the form, and render or
redirect with what these return. Whether an answer, a note or an approval may be saved is decided only by the rules
in app/rules.py.
"""

import re
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import date, timedelta, timezone
from functools import lru_cache
from pathlib import Path

import psycopg

from app import rulebook as rulebook_file
from app.batch_rows import READ_COPY
from app.peek import Find, peek_url
from app.review_view import (
    ANSWERS,
    CHECKED_FOR_TYPE,
    FACT_KINDS,
    GROUPS,
    NOTE_LABEL,
    ROLE_NAMES,
    RULES_APPLIED_BY_CODE,
    ItemView,
    Sources,
    build_items,
    fix_text,
    plain_flags,
    step_views,
)
from app.rulebook import Rulebook
from app.rules import (
    answer_problem,
    approval_blockers,
    context_problem,
    needs_context,
    read_as,
)
from db import queries
from db.queries import RunInfo, User

ANSWER_KEYS = {key: choice for choice, key, _, _ in ANSWERS}
HAWAII = timezone(timedelta(hours=-10), "HST")  # dates on screen are Hawaii dates; Hawaii has no daylight time
REVIEW_TABS = [("run", "How the model read this batch"), ("items", "Review items"), ("facts", "What the model found"),
               ("rows", "Rows read")]


@lru_cache(maxsize=4)
def _cached_rulebook(path: str, mtime: float) -> Rulebook:
    return rulebook_file.load(Path(path))


def current_rulebook(path: Path = rulebook_file.RULEBOOK) -> Rulebook:
    """docs/rulebook.md, read again whenever the file changes."""
    return _cached_rulebook(str(path), path.stat().st_mtime)


# ---------- The queue ----------

def batch_summary(rows: list[queries.RunRow]) -> dict[str, object]:
    samples = sorted({r.sample_code for r in rows})
    groups = ["VOC"] if any(r.analyte != "Total Organic Carbon" for r in rows) else []
    groups += ["TOC"] if any(r.analyte == "Total Organic Carbon" for r in rows) else []
    return {"samples": len(samples), "groups": groups, "rows": len(rows)}


def queue_context(conn: psycopg.Connection, user: User, tab: str, practice_run_id: int | None = None
                  ) -> dict[str, object]:
    """Show the practice queue or the signed-in reviewer's requested tab."""
    practice = user.role == "practice"
    entries = queries.practice_queue(conn, practice_run_id) if practice else queries.review_queue(conn)
    waiting = entries if practice else [e for e in entries if e.status == "draft"]
    approved = [e for e in entries if e.status == "approved"]
    current_tab = "approved" if tab == "approved" and not practice else "waiting"
    shown = approved if current_tab == "approved" else waiting
    return {
        "tab": current_tab,
        "waiting_count": len(waiting), "approved_count": len(approved),
        "entries": [{"entry": e, "summary": batch_summary(queries.run_rows(conn, e.run_id)),
                     "status": queue_status(e.status, e.items, e.answered, e.cant_tell)} for e in shown],
        "context_count": queries.waiting_for_context(conn) if user.role == "maintainer" else 0,
        "rule_count": len(current_rulebook().rules),
    }


def queue_status(status: str, items: int, answered: int, cant_tell: int) -> str:
    if status == "approved":
        return "Approved, answers locked"
    if status == "practice_ready":
        return "Ready to practice"
    if status == "practice_finished":
        return "Practice finished"
    if cant_tell:
        return f"{cant_tell} Can't tell, waiting for context" if cant_tell > 1 else "1 Can't tell, waiting for context"
    return "Ready for review" if answered == 0 else f"{answered} of {items} answered"


# ---------- One batch's Review ----------

@dataclass(frozen=True)
class Request:
    """What the reviewer asked to see: the tab, the item (from 1), the answer being given and the evidence page."""

    tab: str = ""
    item: int = 0
    answer: str = ""
    page: int = 0
    confirm: bool = False
    done: bool = False
    error: str = ""
    replay: bool = False  # the run tab plays its recorded steps one by one (the first visit, or Replay)


class PageCache:
    """The stored pages one request needs, each loaded once; `fetch` loads many in one query."""

    def __init__(self, conn: psycopg.Connection) -> None:
        self.conn = conn
        self.pages: dict[tuple[str, int], queries.StoredPage | None] = {}

    def fetch(self, wanted: list[tuple[str, int]]) -> None:
        missing = [key for key in dict.fromkeys(wanted) if key not in self.pages]
        if missing:
            found = queries.document_pages(self.conn, missing)
            self.pages.update({key: found.get(key) for key in missing})

    def __call__(self, doc: str, number: int) -> queries.StoredPage | None:
        self.fetch([(doc, number)])
        return self.pages[(doc, number)]


def _items(conn: psycopg.Connection, run: RunInfo, detailed: set[int] | None = None,
           documents: list[queries.BatchDocument] | None = None, pages: PageCache | None = None,
           ) -> tuple[list[ItemView], list[queries.RunFact], list[queries.RunRow]]:
    """The run's items. Only the item numbers in `detailed` get their pages and boxes (all of them when None); a
    number past the last item means the last item, as on the page."""
    items = queries.run_items(conn, run.run_id)
    facts = queries.run_facts(conn, run.run_id)
    rows = queries.run_rows(conn, run.run_id)
    if detailed is not None:
        detailed = {min(max(n, 1), len(items)) for n in detailed}
    documents = queries.batch_documents(conn, run.batch_code) if documents is None else documents
    roles = {d.doc_code: d.role for d in documents}
    urls = {d.doc_code: d.url for d in documents}
    checked = sorted({doc for listed in CHECKED_FOR_TYPE.values() for doc, _ in listed} - set(roles))
    if checked and any(item.kind == "unstated_value" for n, item in enumerate(items, start=1)
                       if detailed is None or n in detailed):
        urls = {**queries.document_urls(conn, checked), **urls}
    pages = PageCache(conn) if pages is None else pages

    def find_page(doc: str, phrase: str) -> int | None:
        return queries.first_page_containing(conn, doc, phrase)

    notes = queries.context_notes(conn, run.run_id) if detailed is None or detailed else {}
    src = Sources(run.batch_code, facts, rows, queries.item_result_ids(conn, run.run_id), notes, current_rulebook(),
                  roles, urls, pages, find_page, pages.fetch)
    return build_items(items, src, detailed), facts, rows


def _fact_rows(facts: list[queries.RunFact], documents: list[queries.BatchDocument],
               pages: PageCache) -> list[dict[str, object]]:
    """The Facts tab: each fact with its kind, and any check's note in plain words (R-04)."""
    roles = {d.doc_code: d.role for d in documents}
    return [{"kind": FACT_KINDS.get(f.kind, f.kind), "fact": f,
             "flag": next(iter(plain_flags([f], roles, pages)), None)} for f in facts]


def _groups(views: list[ItemView]) -> list[tuple[str, str, list[ItemView]]]:
    """The item list's groups, in order, leaving out empty ones (R-02)."""
    return [(key, title, [v for v in views if v.group == key]) for key, title in GROUPS
            if any(v.group == key for v in views)]


def _can_answer(user: User, run: RunInfo) -> bool:
    return run.status == "draft" and ((user.role == "reviewer" and run.practice_of_run_id is None)
                                      or (user.role == "practice" and run.practice_of_run_id is not None))


def peek_link(batch_code: str) -> Callable[..., str]:
    """For the template: the peek pop-up's address for a page Review cites (D-156), with what to box on it."""
    def link(doc: str, page: int, label: str, sample: str = "", analyte: str = "", terms: Iterable[str | None] = (),
             across: bool = False) -> str:
        find = Find(sample=sample, analyte=analyte, terms=tuple(t for t in terms if t), across=across)
        return peek_url(doc, page, batch_code, find, label)
    return link


def review_context(conn: psycopg.Connection, run: RunInfo, user: User, ask: Request) -> dict[str, object]:
    """One batch's Review. Only the tab on screen does its work: the items tab builds the pages of the one item
    shown, and only the run tab reads the recorded steps."""
    tab = ask.tab if ask.tab in dict(REVIEW_TABS) else "run"
    documents = queries.batch_documents(conn, run.batch_code)
    pages = PageCache(conn)
    views, facts, rows = _items(conn, run, {ask.item} if tab == "items" else set(), documents, pages)
    answered = sum(1 for v in views if v.state.latest is not None)
    practice = run.practice_of_run_id is not None
    blockers = approval_blockers(run.status, practice, [v.state for v in views])
    finished = bool(views) and answered == len(views)
    current = views[min(max(ask.item, 1), len(views)) - 1] if views else None
    on_run = tab == "run"
    steps_recorded = [(s.tool_name, s.summary, s.doc_code, s.page_number)
                      for s in queries.run_steps(conn, run.run_id)] if on_run else []
    used = sorted({v.rule_id for v in views if v.rule_id} | set(RULES_APPLIED_BY_CODE), key=lambda r: int(r[1:]))
    source = queries.run_info(conn, run.source_run_id) if on_run else None
    requests = conn.execute("SELECT requests FROM runs WHERE id = %s",
                            (run.source_run_id,)).fetchone() if on_run else None
    can_answer = _can_answer(user, run)
    answer_key = ask.answer if ask.answer in NOTE_LABEL and can_answer else ""
    return {
        "run": run, "user": user, "practice": practice, "tab": tab, "tabs": REVIEW_TABS,
        "items": views, "groups": _groups(views), "current": current, "answered": answered, "total": len(views),
        "fact_item": {fact_id: v.n for v in views for fact_id in v.fact_ids},
        "replay": ask.replay, "requests": int(requests[0]) if requests else 0,
        "progress": round(answered / len(views) * 100) if views else 0,
        "can_answer": can_answer, "answers": ANSWERS, "answer_key": answer_key, "anchor": anchor,
        "note_label": NOTE_LABEL.get(answer_key, ""), "note_labels": NOTE_LABEL,
        "can_add_context": bool(current) and user.role == "maintainer" and current is not None
        and context_problem(run.status, user.role, "x", current.state) is None,
        "can_approve": not blockers and user.role == "reviewer",
        "practice_finished": practice and finished,
        "blockers": blockers,
        "confirm": ask.confirm and ((not blockers and user.role == "reviewer") or (practice and finished)),
        "done": ask.done,
        "error": ask.error,
        "page_index": min(max(ask.page, 0), len(current.evidence) - 1) if current and current.evidence else 0,
        "facts": _fact_rows(facts, documents, pages) if tab == "facts" else facts,
        "context_facts": [f for f in facts if f.kind == "recommendation"],
        "rows": [{"row": r, "read_as": read_as(r.value_printed or "", r.unit, r.lab_qualifier or "")} for r in rows],
        "steps": step_views(rows, steps_recorded, len(facts), len(views), int(requests[0]) if requests else 0,
                            used) if on_run else [],
        "started_at": (source.started_at if source else run.started_at).astimezone(HAWAII),
        "cost": queries.run_cost_line(conn, run.run_id),
        "role_names": ROLE_NAMES, "peek": peek_link(run.batch_code),
        "doc_roles": {d.doc_code: d.role for d in documents},
        "documents": [d for d in documents
                      if d.role != "lab_report" or READ_COPY.get(run.batch_code, d.doc_code) == d.doc_code],
    }


@dataclass(frozen=True)
class Saved:
    """What saving an answer did: the problem that stopped it (or None), the item to show next, and whether every
    item now has an answer, so the approve pop-up opens."""

    problem: str | None
    next_item: int
    every_answered: bool = False


def submit_answer(conn: psycopg.Connection, run: RunInfo, user: User, n: int, key: str, note: str,
                  submitted_rows: list[str]) -> Saved:
    """Save one answer. Only the answered item is built with its pages: the others need only their state."""
    views, _, _ = _items(conn, run, {n})
    if not 1 <= n <= len(views):
        return Saved("There is no such item.", 1)
    view = views[n - 1]
    choice = ANSWER_KEYS.get(key, key)
    corrected = fix_text(view.fix_rows, submitted_rows) if choice == "correct" else None
    problem = answer_problem(run.status, run.practice_of_run_id is not None, user.role, choice, corrected,
                             note, view.state)
    if problem:
        return Saved(problem, n)
    queries.save_answer(conn, view.item_id, user.user_id, choice, corrected or None, note.strip() or None)
    later = [v.n for v in views if v.state.latest is None and v.n != n]
    return Saved(None, min([m for m in later if m > n], default=min(later, default=n)), not later)


def page_refs(typed: str) -> list[str]:
    """Pages typed as "DOC-0077 p. 3; DOC-0041 p. 2", as DOC-0077:3 and DOC-0041:2."""
    return [f"{doc}:{page}" for doc, page in re.findall(r"(DOC-\d{4})\s*p+\.?\s*(\d+)", typed)]


def submit_context(conn: psycopg.Connection, run: RunInfo, user: User, n: int, note: str, cited: list[str],
                   typed_pages: str) -> str | None:
    """Save the maintainer's context on a Can't tell item, with the pages it cites (D-055)."""
    views, _, _ = _items(conn, run, set())
    if not 1 <= n <= len(views):
        return "There is no such item."
    view = views[n - 1]
    problem = context_problem(run.status, user.role, note, view.state)
    if problem:
        return problem
    allowed = {d.doc_code for d in queries.batch_documents(conn, run.batch_code)}
    refs = [ref for ref in cited if ref] + page_refs(typed_pages)
    page_ids = []
    for ref in refs:
        doc, _, page = ref.partition(":")
        found = queries.page_id(conn, doc, int(page)) if doc in allowed and page.isdigit() else None
        if found is None:
            return f"{ref.replace(':', ' p. ')} is not a page of this batch's documents."
        page_ids.append(found)
    queries.save_context(conn, view.item_id, user.user_id, note.strip(), page_ids)
    return None


def submit_approval(conn: psycopg.Connection, run: RunInfo, user: User) -> str | None:
    views, _, _ = _items(conn, run, set())
    if user.role != "reviewer":
        return "Only a reviewer approves a batch."
    blockers = approval_blockers(run.status, run.practice_of_run_id is not None, [v.state for v in views])
    if blockers:
        return " ".join(blockers)
    queries.approve_run(conn, run.run_id, user.user_id)
    return None


def waiting_items(views: list[ItemView]) -> list[int]:
    return [v.n for v in views if needs_context(v.state)]


# ---------- The rulebook ----------

RULEBOOK_TABS = [("rules", "Rules"), ("open", "Open questions"), ("answers", "How answers work"),
                 ("changes", "Changes and plans")]
RULEBOOK_FILTERS = [("all", "All"), ("approved", "Approved"), ("provisional", "Provisional"), ("open", "Open question")]
OPEN = "Open with the reviewer"
PLANNED = "Planned, not in the pilot"
ANSWERS_SECTION = "How answers work"
# Public PDFs of documents the rulebook cites that aren't in the app's catalog: sampling plans and DOH guidance,
# not lab batches. The links are the ones the canvas frame uses.
CONTEXT_PDFS = {
    "DOC-0133": "https://www.cpf.navy.mil/Portals/52/Joint-Drinking-Water-Sampling-Plan-FINAL.pdf",
    "DOC-0134": "https://www.cpf.navy.mil/Portals/52/Downloads/JBPHH-Water-Updates/Drinking%20Water%20Sampling%20Plan%20Addendum_V6_010422_Final2.pdf",
    "DOC-0146": "https://health.hawaii.gov/about/files/2022/02/DOHGuidanceOnApproachToAmendPublicHealthAdvisory.20220212-part-1-signed.pdf",
    "DOC-0147": "https://health.hawaii.gov/about/files/2022/02/JP-5-DW-Screening-Level-Technical-Memo-02.12.22.pdf",
}


# Readable names for the documents the rulebook cites (R-06): APC decided bare DOC IDs are hard to decode.
CONTEXT_NAMES = {"DOC-0133": "Joint drinking water sampling plan", "DOC-0134": "Sampling plan addendum",
                 "DOC-0146": "DOH guidance on amending the health advisory",
                 "DOC-0147": "DOH JP-5 screening level memo"}
TYPE_NAMES = {"lab_report": "Lab report", "lab_report_bundle": "Lab reports", "data_validation_report": "Validation report",
              "data_review_report": "Data review report", "summary_report": "Data summary",
              "results_crosstab": "Navy results table", "data_table": "DOH validated table",
              "data_validation_checklist": "DOH validation checklist"}
# Column names in the rulebook's text, said in plain words; the column name follows in small grey text.
PLAIN_TERMS = {"method_actual": "method used"}


def document_name(doc: str, kind: str, title: str) -> str:
    """Such as "Validation report for SDG C22A016": the kind of document, and its batch when the title names one."""
    if doc in CONTEXT_NAMES:
        return CONTEXT_NAMES[doc]
    sdg = re.search(r"SDG (\S+?)(?:,|$)", title)
    name = TYPE_NAMES.get(kind, "Document")
    return f"{name} for SDG {sdg.group(1)}" if sdg else name


def plain_term(code: str) -> str:
    """A column name such as sample_type as "sample type"; "" for anything that isn't a column name."""
    if not re.fullmatch(r"[a-z]+(?:_[a-z]+)+", code):
        return ""
    return PLAIN_TERMS.get(code, code.replace("_", " "))


def on_date(iso: str) -> str:
    """2026-12-09 as "9 Dec 2026", as dates are written on screens."""
    day = date.fromisoformat(iso)
    return f"{day.day} {day:%b %Y}"


def anchor(heading: str) -> str:
    """An id for a heading, such as "cant-tell" for "Can't tell", so Review can link to one answer's meaning."""
    return re.sub(r"[^a-z0-9]+", "-", heading.lower().replace("'", "")).strip("-")


def _rule_filter(book: Rulebook, chosen: str) -> list[rulebook_file.Rule]:
    if chosen == "approved":
        return [r for r in book.rules if r.status == "approved"]
    if chosen == "provisional":
        return [r for r in book.rules if r.status != "approved"]
    if chosen == "open":
        return [r for r in book.rules if book.items_for(OPEN, r.rule_id)]
    return list(book.rules)


def rulebook_context(conn: psycopg.Connection, selected: str, batch_code: str, item: int, tab: str = "rules",
                     rule_filter: str = "all") -> dict[str, object]:
    """The canvas board V1Rulebook: tabs for the rules, the open questions, how answers work, and changes and plans.
    Everything on it comes from docs/rulebook.md, including which rules each open question affects."""
    book = current_rulebook()
    run = queries.review_run(conn, "C22A016")
    used: dict[str, list[tuple[int, str]]] = {rule: [] for rule in RULES_APPLIED_BY_CODE}
    if run:
        views, _, _ = _items(conn, run, set())
        for view in views:
            if view.rule_id:
                used.setdefault(view.rule_id, []).append((view.n, view.label))
    cited = sorted({e.doc_code for r in book.rules for e in r.evidence}
                   | {e.doc_code for r in book.rules for s in r.subs for e in s.evidence})
    urls = {**CONTEXT_PDFS, **queries.document_urls(conn, cited)}
    in_batch = {d.doc_code for d in queries.batch_documents(conn, "C22A016")}
    names = {doc: document_name(doc, kind, title) for doc, (kind, title) in queries.document_names(conn, cited).items()}
    names.update({doc: name for doc, name in CONTEXT_NAMES.items() if doc not in names})

    def link(doc: str, page: int | None) -> str | None:
        if doc in in_batch:
            return f"/batches/C22A016/documents/{doc}" + (f"?page={page}" if page else "")
        return f"{urls[doc]}" + (f"#page={page}" if page else "") if doc in urls else None

    chosen_filter = rule_filter if rule_filter in dict(RULEBOOK_FILTERS) else "all"
    shown = _rule_filter(book, chosen_filter)
    rule = book.rule(selected) or (shown[0] if shown else None)
    index = book.rules.index(rule) if rule else -1
    counts = {key: len(_rule_filter(book, key)) for key, _ in RULEBOOK_FILTERS}
    tab_counts = {"rules": len(book.rules), "open": len(book.sections.get(OPEN, [])), "answers": 0, "changes": 0}
    return {
        "book": book, "rule": rule, "link": link, "used": used,
        "tab": tab if tab in dict(RULEBOOK_TABS) else "rules", "tabs": RULEBOOK_TABS, "tab_counts": tab_counts,
        "filters": RULEBOOK_FILTERS, "filter": chosen_filter, "filter_counts": counts, "shown": shown,
        "open_for": lambda rule_id: book.items_for(OPEN, rule_id),
        "planned_for": lambda rule_id: book.items_for(PLANNED, rule_id),
        "last_changed": book.last_changed, "on_date": on_date, "plain_term": plain_term,
        "doc_name": lambda doc: names.get(doc, "Document"),
        "open_items": book.sections.get(OPEN, []), "planned": book.sections.get(PLANNED, []),
        "answer_items": book.sections.get(ANSWERS_SECTION, []), "anchor": anchor,
        "provisional": counts["provisional"],
        "prev": book.rules[index - 1] if index > 0 else None,
        "next": book.rules[index + 1] if 0 <= index < len(book.rules) - 1 else None,
        "back": (f"/review/{batch_code}?tab=items&item={item}", f"Back to {batch_code}, item {item}")
        if batch_code and item else ("/review", "Review"),
    }
