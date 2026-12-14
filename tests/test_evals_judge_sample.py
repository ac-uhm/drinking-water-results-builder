"""The judge-check sample: drawn blind from each run's first repeat, then compared once marked. No model is called."""

import csv
from pathlib import Path

from openpyxl import load_workbook

from evals.judge_sample import COLUMNS, compare, draw, write_sample
from evals.report import HUMAN_COLUMNS, JUDGE_COLUMNS


def fake_run(folder: Path, run: str, facts: int) -> Path:
    """A run folder with three repeats of one case, as evals.run writes it; the judge supports odd facts."""
    folder.mkdir()
    with (open(folder / "human-check.csv", "w", newline="", encoding="utf-8") as human_file,
          open(folder / "judge-verdicts.csv", "w", newline="", encoding="utf-8") as judge_file):
        human, judge = csv.writer(human_file), csv.writer(judge_file)
        human.writerow(HUMAN_COLUMNS)
        judge.writerow(JUDGE_COLUMNS)
        for repeat in (1, 2, 3):
            case = f"E06 [{repeat}/3]"
            for n in range(1, facts + 1):
                human.writerow([run, case, n, "limit_note", "220114-I1-HT03", "Mercury", "", "", "DOC-0081:p2",
                                "https://example.org/doc#page=2", f"Mercury MDL above the criteria ({n})", "", "", ""])
                judge.writerow([run, case, n, "yes" if n % 2 else "no", "because"])
    return folder


def test_the_sample_takes_the_first_repeat_of_each_run_and_hides_the_run(tmp_path: Path) -> None:
    runs = [fake_run(tmp_path / "haiku", "2026-12-15-0900-claude-haiku-5.5", 30),
            fake_run(tmp_path / "luna", "2026-12-15-1000-gpt-6-luna", 30)]
    picked = draw(runs, per_run=20, seed=1)
    assert len(picked) == 40
    assert all("[1/3]" in fact["case"] for _, fact in picked)
    assert picked == draw(runs, per_run=20, seed=1)  # the same seed draws the same sample

    write_sample(picked, tmp_path / "check")
    sheet = load_workbook(tmp_path / "check" / "judge-check.xlsx")["Facts to check"]
    assert [cell.value for cell in sheet[1]] == COLUMNS
    text = " ".join(str(cell.value) for row in sheet.iter_rows() for cell in row)
    assert "haiku" not in text and "luna" not in text and "judge" not in text.lower()  # marked blind
    assert sheet.cell(2, 9).hyperlink is not None and sheet.cell(2, 2).value == "E06"
    [answers] = sheet.data_validations.dataValidation  # Supported is a yes/no dropdown on every row
    assert answers.formula1 == '"yes,no"' and str(answers.sqref) == "K2:K41"


def test_the_marked_sample_is_compared_with_the_judge(tmp_path: Path) -> None:
    run = fake_run(tmp_path / "run", "r", 4)
    write_sample(draw([run], per_run=4, seed=1), tmp_path / "check")
    workbook_path = tmp_path / "check" / "judge-check.xlsx"
    workbook = load_workbook(workbook_path)
    sheet = workbook["Facts to check"]
    with open(tmp_path / "check" / "judge-check-key.csv", newline="", encoding="utf-8") as file:
        facts = {int(row["row"]): int(row["fact"]) for row in csv.DictReader(file)}
    supported = COLUMNS.index("Supported") + 1
    for row in range(2, 6):
        fact = facts[row - 1]
        # The person agrees with the judge (odd facts supported) except on fact 2; fact 4 is left blank.
        sheet.cell(row, supported).value = {1: "yes", 2: "yes", 3: "Yes"}.get(fact)
    workbook.save(workbook_path)

    result = compare(workbook_path, tmp_path / "check" / "judge-check-key.csv")
    assert "Facts compared: 3" in result and "Agreement: 67%" in result
    assert "E06 [1/3] fact 2" in result
