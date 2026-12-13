"""The rulebook page reads docs/rulebook.md (app/rulebook.py): rules, their evidence and decisions, and sections."""

from app.rulebook import load, parse, parse_evidence


def test_the_rulebook_file_has_sixteen_rules_with_one_provisional() -> None:
    book = load()
    assert [r.rule_id for r in book.rules] == [f"R{n}" for n in range(1, 17)]
    assert [r.rule_id for r in book.rules if r.status == "provisional"] == ["R11"]
    assert book.version.startswith("v3")
    assert "Open with the reviewer" in book.sections and book.changes


def test_a_rule_keeps_its_text_assumption_sub_rules_and_evidence() -> None:
    book = parse(
        "## R6: Lab and validator qualifiers side by side (approved, D-007)\n"
        "Both are kept.\n"
        "**Assumption:** a stated rename is a correction.\n"
        "**J+ and J− (approved†, D-064):** kept as printed. Evidence: DOC-0093 p. 15; DOC-0130 p. 2.\n"
        "Evidence: DOC-0021 p. 3 and DOC-0022 p. 5 (same revision). Approved by APC and ETC.\n")
    rule = book.rules[0]
    assert (rule.rule_id, rule.status, rule.decisions, rule.paragraphs) == ("R6", "approved", ("D-007",), ["Both are kept."])
    assert rule.assumption == "A stated rename is a correction."
    assert [(s.title, s.status, [e.doc_code for e in s.evidence]) for s in rule.subs] == [
        ("J+ and J−", "approved", ["DOC-0093", "DOC-0130"])]
    assert [(e.doc_code, e.pages, e.note) for e in rule.evidence] == [
        ("DOC-0021", "p. 3", ""), ("DOC-0022", "p. 5", "same revision")]
    assert rule.decided == "Approved by APC and ETC."


def test_evidence_for_a_whole_document_has_no_page() -> None:
    evidence, decided = parse_evidence("DOC-0134 pp. 26, 29; DOC-0147. Proposed by ETC.")
    assert [(e.doc_code, e.pages, e.first_page) for e in evidence] == [("DOC-0134", "pp. 26, 29", 26), ("DOC-0147", "", None)]
    assert decided == "Proposed by ETC."


def test_sections_keep_their_bullets_and_sentences() -> None:
    book = parse("## Open with the reviewer\n- **R15 message wording:** two drafts sent.\n"
                 "## Planned, not in the pilot\n- **QC results linked to sample results** (from R3).\n")
    assert book.sections["Open with the reviewer"] == [("R15 message wording", "Two drafts sent.")]
    assert book.sections["Planned, not in the pilot"] == [("QC results linked to sample results (from R3)", "")]
