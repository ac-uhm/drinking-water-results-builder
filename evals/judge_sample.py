"""The sample of facts a person marks to check the judge, and the comparison once it is marked.

    uv run python -m evals.judge_sample draw evals/results/<baseline run> evals/results/<GPT-6 Luna run>
    uv run python -m evals.judge_sample compare evals/results/2026-12-16-judge-check/judge-check.xlsx

`draw` takes 20 facts at random from the first repeat of each run (a fixed seed, so the same draw can be made
again) and writes a plain workbook to mark, with no judge verdict and no model name in it, so the person marks
blind. Rows are labelled 1, 2, 3...; judge-check-key.csv says which run, case and fact each row is. `compare`
reads the marked workbook, looks up the judge's verdict on each row, and prints the agreement (evals/compare_judge.py).
"""

import argparse
import csv
import random
from pathlib import Path

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.datavalidation import DataValidation

from evals.compare_judge import Key, agreement, describe

OUT = Path(__file__).parent / "results" / "judge-check"
PER_RUN = 20
SEED = 20261214
FIRST_REPEAT = "[1/"

COLUMNS = ["Row", "Case", "Kind", "Sample", "Analyte", "Value", "Qualifier", "Cited page", "Page link", "Reason",
           "Supported", "Checked by", "Note"]
HOW_TO = [
    "Checking the judge: does each fact say what its page says?",
    ("Each row is one fact the agent returned in an eval run. The judge (an AI model) has already given its own "
    "verdict on every row; you don't see it, so your answer is independent. The rows are a random sample of 20 "
    "facts from each of the two runs, in no particular order of model."),
    "",
    "How to check a row",
    "1. Click the page link. It opens the public PDF at the page the fact cites.",
    "2. Read the page, then the fact: the Reason column, with Sample, Analyte, Value and Qualifier.",
    "3. In 'Supported' pick yes or no from the dropdown. In 'Checked by' write your initials. Add a note when you write no.",
    "",
    "What the answers mean",
    "yes: everything the fact says is on the page (leaving details out is fine, and so is rewording).",
    ("no: the fact says something the page doesn't: a wrong sample, value or qualifier, or a cause or conclusion "
    "the page doesn't state, or a definition or checklist question presented as something applied to a result."),
    "Example: Supported 'no', Checked by 'ETC', Note 'the page gives the MDL but doesn't say the validator missed it.'",
    "",
    "Leave a row blank if you can't decide; blank rows are left out of the comparison.",
]
FONT = Font(name="Arial", size=10)


def first_repeat_rows(run_dir: Path) -> list[dict[str, str]]:
    with open(run_dir / "human-check.csv", newline="", encoding="utf-8") as file:
        return [row for row in csv.DictReader(file) if FIRST_REPEAT in row["case"] or "[" not in row["case"]]


def draw(run_dirs: list[Path], per_run: int = PER_RUN, seed: int = SEED) -> list[tuple[Path, dict[str, str]]]:
    """per_run facts from each run's first repeat, then shuffled together so runs aren't in blocks."""
    rng = random.Random(seed)
    picked: list[tuple[Path, dict[str, str]]] = []
    for run_dir in run_dirs:
        rows = first_repeat_rows(run_dir)
        picked += [(run_dir, row) for row in rng.sample(rows, min(per_run, len(rows)))]
    rng.shuffle(picked)
    return picked


def plain(sheet_rows: list[list[str | int]], title: str, widths: list[int], workbook: Workbook) -> None:
    sheet = workbook.create_sheet(title)
    for values in sheet_rows:
        sheet.append(values)
    for row in sheet.iter_rows():
        for cell in row:
            cell.font = FONT
            cell.alignment = Alignment(wrap_text=True, vertical="top")
    for index, width in enumerate(widths, 1):
        sheet.column_dimensions[sheet.cell(1, index).column_letter].width = width
    sheet.freeze_panes = "A2" if len(widths) > 1 else None


def write_sample(picked: list[tuple[Path, dict[str, str]]], out: Path) -> None:
    out.mkdir(parents=True, exist_ok=True)
    workbook = Workbook()
    workbook.remove(workbook.worksheets[0])  # the empty default sheet
    plain([[line] for line in HOW_TO], "How to use", [120], workbook)
    rows: list[list[str | int]] = [list(COLUMNS)]
    for number, (_, fact) in enumerate(picked, 1):
        rows.append([number, fact["case"].split(" [")[0], fact["kind"], fact["sample_id"], fact["analyte"],
                     fact["value_printed"], fact["qualifier_printed"], fact["evidence_id"], fact["page_link"],
                     fact["reason"], "", "", ""])
    plain(rows, "Facts to check", [5, 6, 14, 16, 20, 8, 9, 13, 30, 60, 10, 10, 40], workbook)
    sheet = workbook["Facts to check"]
    for row in range(2, sheet.max_row + 1):
        link = sheet.cell(row, 9)
        if link.value:
            link.hyperlink = str(link.value)
            link.value = "Open the page"
            link.font = Font(name="Arial", size=10, underline="single")
    answers = DataValidation(type="list", formula1='"yes,no"', allow_blank=True, showErrorMessage=True,
                             errorTitle="Supported", error="Pick yes or no.")
    sheet.add_data_validation(answers)
    column = get_column_letter(COLUMNS.index("Supported") + 1)
    answers.add(f"{column}2:{column}{sheet.max_row}")
    workbook.save(out / "judge-check.xlsx")
    with open(out / "judge-check-key.csv", "w", newline="", encoding="utf-8") as file:
        writer = csv.writer(file)
        writer.writerow(["row", "run_dir", "run", "case", "fact"])
        for number, (run_dir, fact) in enumerate(picked, 1):
            writer.writerow([number, run_dir.as_posix(), fact["run"], fact["case"], fact["fact"]])


def marked_rows(workbook_path: Path) -> dict[int, bool]:
    """The person's yes/no by row number; blank or other answers are left out."""
    sheet = load_workbook(workbook_path, read_only=True)["Facts to check"]
    marks: dict[int, bool] = {}
    for values in sheet.iter_rows(min_row=2, values_only=True):
        number, answer = values[0], str(values[COLUMNS.index("Supported")] or "").strip().lower()
        if isinstance(number, int) and answer in ("yes", "no"):
            marks[number] = answer == "yes"
    return marks


def judge_rows(key_path: Path) -> tuple[dict[int, Key], dict[Key, bool]]:
    """Which run, case and fact each row is, and the judge's verdict on every fact of those runs."""
    with open(key_path, newline="", encoding="utf-8") as file:
        key = list(csv.DictReader(file))
    rows = {int(row["row"]): (row["run"], row["case"], row["fact"]) for row in key}
    verdicts: dict[Key, bool] = {}
    for run_dir in sorted({row["run_dir"] for row in key}):
        with open(Path(run_dir) / "judge-verdicts.csv", newline="", encoding="utf-8") as file:
            verdicts |= {(r["run"], r["case"], r["fact"]): r["judge_supported"] == "yes" for r in csv.DictReader(file)
                         if r["judge_supported"] in ("yes", "no")}
    return rows, verdicts


def compare(workbook_path: Path, key_path: Path) -> str:
    rows, judge = judge_rows(key_path)
    human = {rows[number]: supported for number, supported in marked_rows(workbook_path).items() if number in rows}
    return describe(agreement(human, judge))


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Draw the facts a person marks to check the judge, or compare.")
    commands = parser.add_subparsers(dest="command", required=True)
    draw_args = commands.add_parser("draw", help="Draw the sample from one or more run folders.")
    draw_args.add_argument("runs", type=Path, nargs="+")
    draw_args.add_argument("--per-run", type=int, default=PER_RUN)
    draw_args.add_argument("--seed", type=int, default=SEED)
    draw_args.add_argument("--out", type=Path, default=OUT)
    compare_args = commands.add_parser("compare", help="Compare the marked workbook with the judge.")
    compare_args.add_argument("workbook", type=Path)
    compare_args.add_argument("--key", type=Path, help="Default: judge-check-key.csv beside the workbook.")
    args = parser.parse_args(argv)
    if args.command == "draw":
        write_sample(draw(args.runs, args.per_run, args.seed), args.out)
        print(f"Wrote {args.out / 'judge-check.xlsx'} and its key.")
    else:
        print(compare(args.workbook, args.key or args.workbook.with_name("judge-check-key.csv")))


if __name__ == "__main__":
    main()
