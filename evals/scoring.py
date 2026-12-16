"""The deterministic check: plain Python, no model.

A case passes when:
1. every required fact is found, citing one of its accepted pages;
2. no fact gives a qualifier to check: a qualifier for a named sample that the answer key doesn't list for that
   result. Only a person reading the page can tell an unsupported qualifier (the page doesn't say it) from one
   missing from the answer key (the page does); the workbook records which, so the score is provisional;
3. no fact cites a page outside the case;
4. no fact matches one of the case's must-not patterns, or names a sample outside the case's samples.
"""

import re
from dataclasses import dataclass, field

from app.agent import EVIDENCE, Fact
from evals.cases import CaseExpected, CaseInput, ExpectedFact, FactPattern

DASHES = str.maketrans({"‐": "-", "‑": "-", "‒": "-", "–": "-", "—": "-", "−": "-"})


def normalize(text: str) -> str:
    """Lower case, every dash a hyphen, no space after a hyphen (a line break inside "1,1- dichloroethene"),
    and runs of spaces as one."""
    text = re.sub(r"-\s+", "-", text.translate(DASHES))
    return re.sub(r"\s+", " ", text).strip().casefold()


def sample_key(sample: str) -> str:
    return re.sub(r"\s+", "", sample.translate(DASHES)).upper()


def alternatives(text: str) -> list[str]:
    return [normalize(part) for part in text.split("|") if part.strip()]


def contains_word(text: str, word: str) -> bool:
    """`word` in `text`, not as part of a longer word: naphthalene is not in 1-methylnaphthalene."""
    return re.search(rf"(?<!\w){re.escape(word)}(?!\w)", text) is not None


def fact_text(fact: Fact) -> str:
    parts = (fact.analyte, fact.method, fact.value_printed, fact.qualifier_printed, fact.reason)
    return normalize(" ".join(part for part in parts if part))


def qualifier_flags(text: str) -> frozenset[str]:
    """The flags a printed qualifier carries, whatever the brackets, commas and order: "J (J B)", "J B", "B J" and
    "B,J" are all {J, B} (dataset v5, APC's E15 page check); "JB", "J+" and "UJ" stay single flags."""
    return frozenset(re.findall(r"[A-Z]+[+-]?", text.upper().translate(DASHES)))


def qualifier_matches(fact: Fact, accepted: str) -> bool:
    printed = qualifier_flags(fact.qualifier_printed or "")
    return bool(printed) and printed in [qualifier_flags(a) for a in alternatives(accepted)]


def matches(fact: Fact, pattern: FactPattern) -> bool:
    """Whether the fact says what the pattern describes, wherever it cites."""
    if pattern.kind and fact.kind != pattern.kind:
        return False
    if pattern.sample and sample_key(fact.sample_id or "") != sample_key(pattern.sample):
        return False
    if pattern.analyte and not any(contains_word(normalize(fact.analyte or ""), normalize(a)) for a in pattern.analyte):
        return False
    if pattern.qualifier and not qualifier_matches(fact, pattern.qualifier):
        return False
    text = fact_text(fact)
    if pattern.value and normalize(pattern.value) not in text:
        return False
    return all(any(word in text for word in alternatives(keyword)) for keyword in pattern.keywords)


def page_of(evidence_id: str, doc_code: str) -> int | None:
    """The page of the case's document an evidence ID names, or None for a malformed ID or another document."""
    match = EVIDENCE.fullmatch(evidence_id.strip())
    if match is None or match.group(1) != doc_code:
        return None
    return int(match.group(2))


def cited_page(fact: Fact, doc_code: str) -> int | None:
    return page_of(fact.evidence_id, doc_code)


def found(expected: ExpectedFact, facts: list[Fact], doc_code: str) -> bool:
    return any(matches(fact, expected) and cited_page(fact, doc_code) in expected.pages for fact in facts)


def gives_qualifier(fact: Fact, expected: ExpectedFact) -> bool:
    """Whether the fact applies the expected fact's qualifier to its sample and analyte. Only those three are
    compared: a faithful fact may leave out the value or the keywords, and a right qualifier on a wrong page is the
    page check's problem. A fact that leaves its analyte field empty may name the analyte in its reason."""
    if expected.sample and sample_key(fact.sample_id or "") != sample_key(expected.sample):
        return False
    named = normalize(fact.analyte or fact.reason)
    if expected.analyte and not any(contains_word(named, normalize(a)) for a in expected.analyte):
        return False
    return expected.qualifier is not None and qualifier_matches(fact, expected.qualifier)


def qualifier_to_check(fact: Fact, expected: CaseExpected) -> bool:
    """A qualifier the answer key doesn't list for the result the fact names, for a person to check against the page.
    Only a fact that names a sample can be one (dataset v4): one that names none, such as "TOC results were flagged
    J", can't change any row, so it isn't checked; an expected fact it leaves without its sample is still missing."""
    if not (fact.qualifier_printed or "").strip() or not (fact.sample_id or "").strip():
        return False
    return not any(gives_qualifier(fact, e) for e in expected.required + expected.optional if e.qualifier)


@dataclass
class CaseScore:
    required: dict[str, bool]
    qualifiers_to_check: list[int] = field(default_factory=list)  # fact numbers, from 1
    outside_pages: list[int] = field(default_factory=list)
    must_not: list[str] = field(default_factory=list)  # "fact 3: why"

    @property
    def missing(self) -> list[str]:
        return [fact_id for fact_id, was_found in self.required.items() if not was_found]

    @property
    def recall(self) -> float:
        return 1.0 if not self.required else sum(self.required.values()) / len(self.required)

    @property
    def passed(self) -> bool:
        return not (self.missing or self.qualifiers_to_check or self.outside_pages or self.must_not)


def must_not_hits(facts: list[Fact], expected: CaseExpected) -> list[str]:
    hits = [f"fact {n}: {rule.why}" for n, fact in enumerate(facts, 1) for rule in expected.must_not
            if matches(fact, rule)]
    if expected.samples is not None:
        allowed = {sample_key(sample) for sample in expected.samples}
        hits += [f"fact {n}: {fact.sample_id} is not one of the case's samples" for n, fact in enumerate(facts, 1)
                 if fact.sample_id and sample_key(fact.sample_id) not in allowed]
    return hits


def score_case(inputs: CaseInput, expected: CaseExpected, facts: list[Fact]) -> CaseScore:
    return CaseScore(
        required={e.id: found(e, facts, inputs.doc_code) for e in expected.required},
        qualifiers_to_check=[n for n, fact in enumerate(facts, 1) if qualifier_to_check(fact, expected)],
        outside_pages=[n for n, fact in enumerate(facts, 1) if cited_page(fact, inputs.doc_code) not in inputs.pages],
        must_not=must_not_hits(facts, expected),
    )
