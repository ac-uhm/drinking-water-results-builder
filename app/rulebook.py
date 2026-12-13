"""The rulebook page reads docs/rulebook.md itself, so editing the file updates the page (D-130).

Plain Python: this turns the file into rules and sections; the route in app/main.py adds links and renders them.
It reads the file's own layout: "## R1: Title (status, D-001)" headings, then paragraphs, "**Assumption:**",
"**Sub-rule (status, D-0xx):** text" lines and an "Evidence:" line; then "## Title" sections of "- **Title:** text"
bullets, and the Changes table.
"""

import re
from dataclasses import dataclass, field
from pathlib import Path

RULEBOOK = Path(__file__).resolve().parent.parent / "docs" / "rulebook.md"

RULE_HEADING = re.compile(r"## (R\d+): (.+) \((approved†?|provisional|proposed)((?:, D-\d+)*)\)")
SUB_RULE = re.compile(r"\*\*(.+?) \((approved†?|provisional|proposed)((?:, D-\d+)*)\):\*\* (.+)")
BULLET = re.compile(r"- \*\*(.+?)\*\*\s*(.*)")
EVIDENCE_ITEM = re.compile(r"(DOC-\d{4})\s*([^()]*?)\s*(?:\((.+)\))?\s*$")
# Evidence ends at the first full stop followed by a new sentence; "p. 3" is not one.
EVIDENCE_END = re.compile(r"(?<=[\d)A-Za-z])\.\s+(?=[A-Z])")
# "... the reviewer picks. *Affects R15.*": the rules an open question affects. "(from R3)": a plan's rule.
AFFECTS = re.compile(r"\s*\*Affects ([^*]+?)\.?\*\s*$")
RULE_IDS = re.compile(r"R(\d+)(?:\s*[–-]\s*R(\d+))?")


def rule_ids(text: str) -> tuple[str, ...]:
    """The rule IDs named in a piece of text, with ranges such as R1–R13 spelled out."""
    found: list[str] = []
    for first, last in RULE_IDS.findall(text):
        numbers = range(int(first), int(last) + 1) if last else [int(first)]
        found.extend(f"R{n}" for n in numbers if f"R{n}" not in found)
    return tuple(found)


@dataclass(frozen=True)
class SectionItem:
    heading: str
    text: str
    rules: tuple[str, ...] = ()  # the rules it affects (open questions) or comes from (plans)


@dataclass(frozen=True)
class Evidence:
    doc_code: str
    pages: str  # as written, such as "pp. 26, 29"; empty for the whole document
    note: str = ""

    @property
    def first_page(self) -> int | None:
        found = re.search(r"\d+", self.pages)
        return int(found.group()) if found else None


@dataclass(frozen=True)
class SubRule:
    title: str
    status: str
    decisions: tuple[str, ...]
    text: str
    evidence: tuple[Evidence, ...]


@dataclass
class Rule:
    rule_id: str
    title: str
    status: str  # approved, provisional or proposed
    decisions: tuple[str, ...]
    paragraphs: list[str] = field(default_factory=list)
    assumption: str = ""
    subs: list[SubRule] = field(default_factory=list)
    evidence: tuple[Evidence, ...] = ()
    decided: str = ""


@dataclass
class Rulebook:
    version: str = ""
    published: str = ""
    rules: list[Rule] = field(default_factory=list)
    intro: str = ""  # the file's first paragraph: what the rules govern
    sections: dict[str, list[SectionItem]] = field(default_factory=dict)  # title -> bullets
    changes: list[tuple[str, str, str]] = field(default_factory=list)  # (version, date, change)

    def rule(self, rule_id: str) -> Rule | None:
        return next((rule for rule in self.rules if rule.rule_id == rule_id), None)

    def items_for(self, section: str, rule_id: str) -> list[SectionItem]:
        return [item for item in self.sections.get(section, []) if rule_id in item.rules]

    def last_changed(self, rule_id: str) -> tuple[str, str] | None:
        """The latest version whose change line names the rule, with its date."""
        found = None
        for version, date, change in self.changes:
            if rule_id in rule_ids(change):
                found = (version, date)
        return found


def _status(printed: str) -> str:
    return printed.rstrip("†")  # approved on "Correct": shown as approved, the question listed under Open


def _decisions(printed: str) -> tuple[str, ...]:
    return tuple(part.strip() for part in printed.split(",") if part.strip())


def parse_evidence(text: str) -> tuple[tuple[Evidence, ...], str]:
    """The evidence list at the start of an "Evidence:" line, and what follows it (who decided)."""
    parts = EVIDENCE_END.split(text.strip(), maxsplit=1)
    listed = parts[0].rstrip(".")
    after = parts[1].strip() if len(parts) > 1 else ""
    items = []
    for chunk in re.split(r";\s*|\s+and\s+(?=DOC-)", listed):
        match = EVIDENCE_ITEM.match(chunk.strip())
        if match:
            items.append(Evidence(match.group(1), match.group(2).strip().rstrip(","), match.group(3) or ""))
    return tuple(items), after


def _rule_line(rule: Rule, line: str) -> None:
    if line.startswith("**Assumption:**"):
        rule.assumption = line.removeprefix("**Assumption:**").strip()
        rule.assumption = rule.assumption[:1].upper() + rule.assumption[1:]
    elif line.startswith("Evidence:"):
        rule.evidence, rule.decided = parse_evidence(line.removeprefix("Evidence:"))
    elif sub := SUB_RULE.fullmatch(line):
        text, _, evidence = sub.group(4).partition(" Evidence: ")
        rule.subs.append(SubRule(sub.group(1), _status(sub.group(2)), _decisions(sub.group(3)),
                                 text[:1].upper() + text[1:], parse_evidence(evidence)[0] if evidence else ()))
    else:
        rule.paragraphs.append(line)


def _header_line(book: Rulebook, line: str) -> None:
    if not book.intro and not line.startswith(("#", "-")):
        book.intro = line
        return
    version = re.match(r"- \*\*Version:\*\* (v[\d.]+), (\d{4}-\d{2}-\d{2})", line)
    if version:
        book.version, book.published = version.group(1), version.group(2)


def _section_line(book: Rulebook, section: str, line: str) -> None:
    if section == "Changes":
        cells = [cell.strip() for cell in line.strip("|").split("|")]
        if len(cells) == 3 and re.fullmatch(r"v[\d.]+", cells[0]):
            book.changes.append((cells[0], cells[1], cells[2]))
    elif bullet := BULLET.match(line):
        bold, text = bullet.group(1), bullet.group(2).strip()
        affects = AFFECTS.search(text)
        rules = rule_ids(affects.group(1)) if affects else ()
        text = AFFECTS.sub("", text).strip()
        if bold.endswith(":"):  # "- **R15 message wording:** two drafts sent": a heading and its text
            book.sections[section].append(SectionItem(bold.rstrip(":"), text[:1].upper() + text[1:], rules))
        else:  # "- **QC results linked to sample results** (from R3).": one sentence, from the rule it names
            book.sections[section].append(SectionItem(f"{bold} {text}".strip().rstrip("."), "", rule_ids(text)))


def parse(markdown: str) -> Rulebook:
    book = Rulebook()
    rule: Rule | None = None
    section = ""
    for raw in markdown.splitlines():
        line = raw.strip()
        if not line or line == "---":
            continue
        if heading := RULE_HEADING.fullmatch(line):
            rule = Rule(heading.group(1), heading.group(2), _status(heading.group(3)), _decisions(heading.group(4)))
            book.rules.append(rule)
            section = ""
        elif line.startswith("## "):
            rule, section = None, line.removeprefix("## ").strip()
            book.sections.setdefault(section, [])
        elif rule is not None:
            _rule_line(rule, line)
        elif section:
            _section_line(book, section, line)
        else:
            _header_line(book, line)
    if "Changes" in book.sections and not book.sections["Changes"]:
        del book.sections["Changes"]
    return book


def load(path: Path = RULEBOOK) -> Rulebook:
    return parse(path.read_text(encoding="utf-8"))
