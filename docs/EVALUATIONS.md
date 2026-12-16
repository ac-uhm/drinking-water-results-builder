# Evaluations

> **Draft.** The harness, the cases and the scoring are built. The runs, their results and what we learned are
> filled in after the cases are checked and the runs are approved. Sections marked *To fill in* are empty
> until then.

## What is evaluated

The agent's reading of report prose: given the pages of one public report, does it return the facts those pages
state, cite the right page, and add nothing the page doesn't say? This is the biggest uncertainty named in
[docs/proposal.md](proposal.md) ("Next investigation"): an unsupported qualifier, such as a `J` or `U` the
validator never applied, changes how a result is read. The rows of the lab's results tables are read by
rule-based readers and checked by pytest, not here.

The proposal sets the bar: **if at least 16 of the 18 cases pass and there are no unsupported qualifiers, the
design stays.** If there are, the agent proposes only sample types, methods used, coverage, limit notes
and recommendations, and validator qualifiers are read by rules from the validators' qualified-results tables.

## The cases

[`evals/datasets/zone_i1_prose_v1.yaml`](../evals/datasets/zone_i1_prose_v1.yaml) is a versioned Pydantic Evals
dataset of **18 cases with 69 required facts**. Every case is a real public document from the Zone I1 flushing
reports; none is synthetic. Each case gives the agent one document and the pages listed, and lists:

- **required facts**: each with its kind, sample, analyte, what the page says, and the pages it may cite;
- **optional facts**, which may be returned without penalty;
- **must-not facts** for that case (for example, a TOC limit said to be above the requirement when the page shows
  it below).

| Group | Cases | Required facts | Cases whose correct answer has no qualifier |
| --- | --- | --- | --- |
| A. Navy validation reports | E01–E07 | 33 | E02–E07 |
| B. Navy data review reports | E08–E12 | 27 | all five |
| C. DOH validation checklists | E13–E18 | 9 | E14 |
| **Total** | **18** | **69** | **12** |

Twelve of the 18 cases have no qualifier in the correct answer, on purpose: an unsupported qualifier is the most
harmful error.

**Who checked them.** APC drafted the cases from the PDFs' extracted text. ETC, the project's domain reviewer,
marked facts in six cases (E01, E02, E07, E09, E12, E15) in the first review round. Where he marked a draft wrong
or unsure, the fact carries a rewrite (`check: etc-rewrite`) that was compared with the page images on 2026-12-08;
APC has not yet confirmed those rewrites. His three "wrong" marks all came from drafts that said more than the
page, which is why the judge's rubric below asks exactly that question. Every fact marked `check: waiting` is
checked by ETC before the runs: all facts of the other twelve cases, and four facts inside the marked cases
(E09-5, E12-1, E12-5, E12-6). *To fill in: the result of that check and the dataset version it produced.*

**Pages.** The runner reads each page's text from the app's database (the stored text of the public PDFs) and
records a SHA-256 of every page the agent read in the run's summary, so a report shows exactly which text was
scored. All 18 documents and their case pages are in the local test database.

## How a case is scored

### The deterministic check

[`evals/scoring.py`](../evals/scoring.py), plain Python with no model. A case passes when:

1. every required fact is found: a returned fact of the same kind, for the same sample (the date prefix counts:
   220114-I1-HT03 is not 220113-I1-HT03), with an accepted spelling of the analyte, the expected qualifier and
   value where the case gives them, and the case's keywords, **citing one of the fact's accepted pages**;
2. no qualifier to check: a qualifier, in a fact that names a sample, that no expected fact gives for that sample
   and analyte. The scorer compares with the answer key, not the page, so a person checks each one: an
   **unsupported qualifier** (the page doesn't say it) counts against the model; one **missing from the answer
   key** (the page says it) doesn't, and goes into the next dataset version;
3. no fact cites a page outside the case;
4. no fact matches one of the case's must-not patterns or names a sample outside the case.

It reports each of these per case, plus the share of required facts found.

### The LLM judge

[`evals/judge.py`](../evals/judge.py) asks one question of every fact the agent returned: **does the fact's reason
say what its cited page says?** The judge sees only the fact and the text of the page it cites, never the expected
facts. A reason that adds a cause, judgment or conclusion the page doesn't state is not supported; leaving
details out is fine. A fact citing a page the run didn't read is not supported, without a model call. The judge
runs at temperature 0, and its model is the same for both runs, so the agent's model stays the one factor that
changes.

### Comparing the judge with people

Each run saves `human-check.csv` (one row per fact, with a link to its page) and `judge-verdicts.csv` (the
judge's verdict on the same rows). Three repeats of two models give several hundred facts, too many to mark by
hand, so a person marks a random sample:

```bash
uv run python -m evals.judge_sample draw evals/results/<baseline run> evals/results/<GPT-6 Luna run>
uv run python -m evals.judge_sample compare evals/results/judge-check/judge-check.xlsx
```

`draw` takes 20 facts at random from the first repeat of each run (40 in all, with a fixed seed so the draw can
be repeated) and writes a plain workbook, `judge-check.xlsx`, with one tab explaining how to mark. The workbook
shows neither the judge's verdict nor which model wrote the fact, so the person marks blind; a separate key file
says which run, case and fact each row is. ETC marks each row yes or no after reading the page. `compare` then
prints how often the person and the judge agree, the four-way table, Cohen's kappa, and the rows they disagree
on. If AKV marks the same 40 rows, the agreement between the two people is a yardstick for the judge's.

Forty rows are enough to say roughly how often the judge agrees with a person, not to say which kinds of fact it
gets wrong most often.

*To fill in: who marked which rows, and the agreement.*

## The runs

### Baseline settings

| Setting | Baseline |
| --- | --- |
| Agent | The app's agent ([`app/agent.py`](../app/agent.py)): its instructions, output model, tools, hooks and fact checks |
| Model | Claude Haiku 5.5 (`claude-haiku-5.5`) through the course gateway |
| Model settings | Prompt caching on (the app's setting for Claude models); no extended thinking |
| Request limit, time limit | 40 requests, 300 seconds per case (the app's own) |
| Input | One document per case, only the case's pages; a page outside the case is refused with a message naming the pages it may read |
| Dataset | `zone_i1_prose_v1.yaml`; its SHA-256 is saved with each run |
| Repeats | Every case runs 3 times, so the results show how much each model varies from run to run |
| Judge | Claude Haiku 5.5, temperature 0, the same for both runs |

Every run saves these settings, the commit, and the library versions in its `summary.json`.

### The factor changed

**The agent's model:** GPT-6 Luna in place of Claude Haiku 5.5, with every other setting the same, on the same
cases. The two are compared on cases passed, required facts found, qualifiers to check, the judge's share of
supported facts, and cost. The gateway calls it `gpt-6-luna`. Its published prices are the same as Claude Haiku
5.5's per million tokens ($0.10 input, $0.50 output, $0.01 cached input; [OpenAI pricing](https://developers.openai.com/api/docs/pricing),
read 2026-12-14), so a difference in cost comes from the tokens and requests each model uses.

OpenAI's GPT-6 guide says GPT-6 Luna supports function calling in Chat Completions only with reasoning effort
`none`, and the agent works through tools. A test request on 2026-12-14 confirmed it: refused with reasoning on,
a correct `read_page` call with reasoning effort `none`. GPT-6 Luna therefore runs with reasoning off, as Claude
Haiku 5.5 does in the app (no extended thinking), so neither model reasons before answering.

### Running them

```powershell
# A local database with the cases' documents; each case runs in a transaction that is rolled back.
$env:EVALS_DATABASE_URL = "postgres://postgres:<password>@localhost:55432/<database>"
uv run python -m evals.run --dry-run                 # FunctionModels only: checks the plumbing, no model call
uv run python -m evals.run --model claude-haiku-5.5  # the baseline
uv run python -m evals.run --model gpt-6-luna        # the changed factor
```

Each run writes `evals/results/<date>-<model>/`: `report.txt` (the Pydantic Evals table with reasons),
`summary.json` (settings, per-case scores, usage, cost, the Logfire trace ID, and every fact with the judge's
verdict), `human-check.csv` and `judge-verdicts.csv`. The traces are in Logfire under the service
`results-builder-evals`.

**Cost.** Estimated from the app's price table (`app/costs.py`) and the app's first full run of batch C22A016 on
Claude Haiku 5.5 (18 requests, about 474,000 input tokens, most of them cache reads: $0.0127). A case reads one
document, less than a whole batch, so 18 cases should cost less than 18 such runs, about $0.23; the judge adds
about 2 cents. One pass of the baseline is therefore expected to cost under $0.25, and its three repeats under
$0.75. GPT-6 Luna has the same published prices, so both models together should cost about $1.50 or less.

## Results

*To fill in after the runs.*

| | Baseline (Claude Haiku 5.5) | GPT-6 Luna |
| --- | --- | --- |
| Cases passed (of 18), in each of the 3 repeats | | |
| Required facts found (of 69), mean of the 3 repeats | | |
| Cases with a qualifier to check, and unsupported qualifiers after the page check | | |
| Facts kept with a check note (failed the app's own checks twice) | | |
| Facts citing a page outside the case | | |
| Facts the judge found supported | | |
| Requests | | |
| Cost (USD) | | |

Charts and screenshots of interesting cases go in `docs/images/evaluations/`.

## What we learned

*To fill in after the runs.*

## Limits of this evaluation

- The deterministic check matches facts by their fields and a few keywords, so a correct fact worded in an
  unexpected way can be missed; the judge and the human check read the wording.
- The judge is a Claude model judging a Claude model in the baseline. The human comparison is how its verdicts
  are checked.
- The app checks that a fact's sample ID, analyte, value and qualifier are printed on the page it cites, and
  sends a failing fact back to the model once. In E15 to E17 the sample ID is printed only on p. 1 and the
  qualifier only on p. 2 ("the associated sample"), so no single page carries both: the model has to drop one of
  them, which makes the fact not found, or keep both, and the fact is kept with a check note. The results report
  how many facts were kept with a note, and these cases are scored as the app behaves.
- A case gives the agent one document, while the app gives it a whole batch, so a case is easier than a batch;
  the instructions, tools and checks are the same.
- The cases are a v1 set. A changed expected fact makes a new dataset version, and every report names the version
  it was scored against.
