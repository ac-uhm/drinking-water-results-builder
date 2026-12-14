"""Compare the judge's verdicts with a person's on the same facts (D-160).

    uv run python -m evals.compare_judge evals/results/<run>/human-check.csv evals/results/<run>/judge-verdicts.csv

A person fills in human-check.csv: `supported` is yes or no after reading the fact's page (page_link), and
`checked_by` their initials. Rows left blank are skipped. The result is how often the two agree, the four-way
table, Cohen's kappa (agreement beyond what chance would give), and the facts they disagree on.
"""

import argparse
import csv
from dataclasses import dataclass
from pathlib import Path

Key = tuple[str, str, str]  # run, case, fact


def read_verdicts(path: Path, column: str) -> dict[Key, bool]:
    """yes/no verdicts by fact; any other value (a blank row) is left out."""
    with open(path, newline="", encoding="utf-8") as file:
        rows = list(csv.DictReader(file))
    return {(row["run"], row["case"], row["fact"]): row[column].strip().lower() == "yes" for row in rows
            if row[column].strip().lower() in ("yes", "no")}


@dataclass(frozen=True)
class Agreement:
    both_yes: int
    both_no: int
    judge_only: int  # the judge said supported, the person didn't
    human_only: int
    disagreements: list[Key]

    @property
    def total(self) -> int:
        return self.both_yes + self.both_no + self.judge_only + self.human_only

    @property
    def observed(self) -> float:
        return (self.both_yes + self.both_no) / self.total if self.total else 0.0

    @property
    def kappa(self) -> float | None:
        """Cohen's kappa; None when chance agreement is total (both always gave the same single answer)."""
        if not self.total:
            return None
        judge_yes = (self.both_yes + self.judge_only) / self.total
        human_yes = (self.both_yes + self.human_only) / self.total
        expected = judge_yes * human_yes + (1 - judge_yes) * (1 - human_yes)
        return None if expected == 1 else (self.observed - expected) / (1 - expected)


def agreement(human: dict[Key, bool], judge: dict[Key, bool]) -> Agreement:
    keys = sorted(human.keys() & judge.keys())
    pairs = [(judge[key], human[key]) for key in keys]
    return Agreement(
        both_yes=sum(j and h for j, h in pairs), both_no=sum(not j and not h for j, h in pairs),
        judge_only=sum(j and not h for j, h in pairs), human_only=sum(h and not j for j, h in pairs),
        disagreements=[key for key in keys if judge[key] != human[key]])


def describe(result: Agreement) -> str:
    kappa = "n/a" if result.kappa is None else f"{result.kappa:.2f}"
    lines = [
        f"Facts compared: {result.total}",
        f"Agreement: {result.observed:.0%}  Cohen's kappa: {kappa}",
        "",
        "| | Person: supported | Person: not supported |",
        "| --- | --- | --- |",
        f"| Judge: supported | {result.both_yes} | {result.judge_only} |",
        f"| Judge: not supported | {result.human_only} | {result.both_no} |",
    ]
    if result.disagreements:
        lines += ["", "Disagreements: " + ", ".join(f"{case} fact {fact}" for _, case, fact in result.disagreements)]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Compare the judge's verdicts with a person's.")
    parser.add_argument("human", type=Path, help="human-check.csv, filled in")
    parser.add_argument("judge", type=Path, help="judge-verdicts.csv from the same run")
    args = parser.parse_args(argv)
    print(describe(agreement(read_verdicts(args.human, "supported"), read_verdicts(args.judge, "judge_supported"))))


if __name__ == "__main__":
    main()
