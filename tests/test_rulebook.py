"""The rulebook page reads docs/rulebook.md (app/rulebook.py): rules, their evidence and decisions, and sections."""

from app.rulebook import SectionItem, load, parse, parse_evidence, rule_ids


def test_the_rulebook_file_has_sixteen_rules_with_one_provisional() -> None:
    book = load()
    assert [r.rule_id for r in book.rules] == [f"R{n}" for n in range(1, 17)]
    assert [r.rule_id for r in book.rules if r.status == "provisional"] == ["R11"]
    assert book.version.startswith("v3")
    assert book.intro.startswith("How the app builds the results dataset")
    assert "Open with the reviewer" in book.sections and "How answers work" in book.sections and book.changes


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


def test_sections_keep_their_bullets_and_the_rules_each_one_affects() -> None:
    book = parse("## Open with the reviewer\n- **R15 message wording:** two drafts sent. *Affects R15.*\n"
                 "- **Default where sources disagree:** asked. *Affects R6 and R16.*\n"
                 "- **Transcription checks per batch:** the number is asked.\n"
                 "## Planned, not in the pilot\n- **QC results linked to sample results** (from R3).\n")
    assert book.sections["Open with the reviewer"] == [
        SectionItem("R15 message wording", "Two drafts sent.", ("R15",)),
        SectionItem("Default where sources disagree", "Asked.", ("R6", "R16")),
        SectionItem("Transcription checks per batch", "The number is asked.", ())]
    assert book.sections["Planned, not in the pilot"] == [
        SectionItem("QC results linked to sample results (from R3)", "", ("R3",))]
    assert [i.heading for i in book.items_for("Open with the reviewer", "R6")] == ["Default where sources disagree"]


def test_a_rule_was_last_changed_in_the_latest_version_that_names_it() -> None:
    assert rule_ids("R1–R13 sent; R14 and R16 added") == tuple(f"R{n}" for n in range(1, 15)) + ("R16",)
    book = load()
    assert book.last_changed("R2") == ("v3", "2026-12-09")
    assert book.last_changed("R3") == ("v1", "2026-12-06")  # v3.1 names no rule: wording only
