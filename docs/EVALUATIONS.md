# Evaluations

Two models were compared on reading the prose of real Zone I1 reports: Claude Haiku 5.5 (the baseline) and GPT-6
Luna. 18 versioned cases, three repeats each. A deterministic check scored every case, an LLM judge checked every
fact against its page, and a person checked the judge on a blind sample. Results are for dataset v6.

![Cases passed, of 54, for both models at three stages of the evaluation, against the proposal's bar of 48](presentation/img/evaluations/eval-comparison.png)

*Cases passed, of 54 (18 cases × 3 repeats). The first runs were partly failed by the test harness; from v3 on the
model answers are the same and only the scoring was corrected.*

## What is evaluated

The agent's reading of report prose: given the pages of one public report, does it return the facts those pages
state, cite the right page, and add nothing the page doesn't say? This is the biggest uncertainty named in
[docs/proposal.md](proposal.md) ("Next investigation"): an unsupported qualifier, such as a `J` or `U` the
validator never applied, changes how a result is read. The rows of the lab's results tables are read by
rule-based readers and checked by pytest, not here.

The proposal sets the bar: **if at least 16 of the 18 cases pass and there are no unsupported qualifiers, the
design stays.** If there are unsupported qualifiers, the agent proposes only sample types, methods used, coverage,
limit notes and recommendations, and validator qualifiers are read by rules from the validators' qualified-results
tables.

Only three kinds of fact change a Dataset row: a sample type, a method used, and a validator's qualifier. Each
becomes a review item that a reviewer decides beside its page before approval. The other kinds (limit notes,
coverage, recommendations, results above a screening level) are context shown to the reviewer.

## The cases

[`evals/datasets/zone_i1_prose_v6.yaml`](../evals/datasets/zone_i1_prose_v6.yaml) is a versioned Pydantic Evals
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
harmful error. 12 of the 69 required facts are of the three kinds that change rows.

**Who checked them.** I drafted the cases from the public reports. ETC, the project's domain reviewer, marked
the facts of six cases (E01, E02, E07, E09, E12, E15) in the first review round (Dec 7). I checked the remaining
52 required facts and the 11 rewrites of ETC's round 1 marks against the page images (Dec 15), and later the
model claims the scorer flagged (Dec 16). Every fact records who checked it (`check:` in the dataset).

**Pages.** The runner reads each page's text from the app's database (the stored text of the public PDFs) and
records a SHA-256 of every page the agent read, so a report shows exactly which text was scored.

### How the dataset changed

A change to the expected facts or to how they are scored makes a new version, and every saved report names the
version it was scored against. Versions 4 to 6 changed only the scoring, so the v3 runs were scored again with
`python -m evals.rescore`, without calling a model.

| Version | What changed | Why | PR |
| --- | --- | --- | --- |
| v1 | 18 cases drafted; six marked by ETC | | #30 |
| v2 | My review of the remaining facts and rewrites; frozen for the paid runs | Every required fact checked by a person | #37 |
| v3 | A page outside the case is answered, not refused as a retry; a qualifier the case expects with no sample named isn't counted against the model; settings the API ignores are recorded | The first runs' traces showed the harness, not the model, stopped 18 of Claude Haiku 5.5's 54 case runs early (16 at the retry limit, 2 at the request limit) | #42 |
| v4 | "Invented qualifier" renamed "qualifier to check"; only claims that name a sample are checked | The scorer compares with the answer key, never the page, so it can't know a qualifier was invented; a claim with no sample can't change a row | #43 |
| v5 | E15 accepts "TPH as Gas" and "TPH gas"; qualifiers match by their flags ("J (J B)" = "J B"); E15's spellings quoted; unknown answer-key keys rejected | My page check found both flagged claims correct; an unquoted comma had silently dropped two accepted spellings since v2 | #44 |
| v6 | E15-1 may cite p. 5; a plain `J` for E15-o1 accepted, with a note that it is incomplete | My page check of DOC-0129 p. 5 | #45 |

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

### The LLM judge

[`evals/judge.py`](../evals/judge.py) asks one question of every fact the agent returned: **does the fact's reason
say what its cited page says?** The judge sees only the fact and the text of the page it cites, never the expected
facts. A reason that adds a cause, judgment or conclusion the page doesn't state is not supported; leaving
details out is fine. The judge's model, Claude Haiku 5.5, is the same for both runs, so the agent's model stays the
one factor that changes. It was asked for temperature 0, but the API version the gateway uses ignores temperature,
so the judge ran at its default; every saved report records this (`ignored_by_api`).

### Checking the judge against a person

A person marked a blind sample of the facts, with neither the model nor the judge's verdict shown:

```bash
uv run python -m evals.judge_sample draw <baseline run> <GPT-6 Luna run>
uv run python -m evals.judge_sample compare <marked workbook>
```

`draw` took 20 facts at random from the first repeat of each run (fixed seed 20261214). The random draw missed E08
and E11, so one more fact from each run was added for each, and all 18 cases appear: **44 facts**. I marked each
"supported" yes or no after reading its page, by the judge's own rule. The sample, the key, my marked copy and
both comparisons are in `evals/results/2026-12-16-judge-check/`.

## The runs

### Baseline settings

| Setting | Baseline |
| --- | --- |
| Agent | The app's agent ([`app/agent.py`](../app/agent.py)): its instructions (SHA-256 `f44b9b4c…`), output model, tools, hooks and fact checks |
| Model | Claude Haiku 5.5 (`claude-haiku-5.5`) through the course gateway |
| Model settings | Prompt caching on (the app's setting for Claude models); no extended thinking |
| Tools | `list_batch_documents`, `read_page` |
| Request limit, time limit | 40 requests, 300 seconds per case (the app's own) |
| Input | One document per case, only the case's pages; asking for another page gets a reply naming the pages it may read |
| Repeats | Every case runs 3 times, to show how much each model varies |
| Judge | Claude Haiku 5.5; temperature 0 requested, ignored by the API |
| Versions | Pydantic AI 2.78.0, Pydantic Evals 2.78.0, commit `cf2bcba` |

### The factor changed

**The agent's model:** GPT-6 Luna (`gpt-6-luna`) in place of Claude Haiku 5.5, with every other setting the same,
on the same cases and pages. Its published prices are the same as Claude Haiku 5.5's per million tokens ($0.10
input, $0.50 output, $0.01 cached input; [OpenAI pricing](https://developers.openai.com/api/docs/pricing), read
2026-12-14), so a cost difference comes from the tokens and requests each model uses. GPT-6 Luna supports function
calling in Chat Completions only with reasoning effort `none`, so it runs with reasoning off, as Claude Haiku 5.5
runs without extended thinking: neither model reasons before answering.

### Running them

```powershell
# A local database with the cases' documents; each case runs in a transaction that is rolled back.
$env:EVALS_DATABASE_URL = "postgres://postgres:<password>@localhost:55432/<database>"
uv run python -m evals.run --dry-run                 # FunctionModels only: checks the plumbing, no model call
uv run python -m evals.run --model claude-haiku-5.5  # the baseline
uv run python -m evals.run --model gpt-6-luna        # the changed factor
uv run python -m evals.rescore evals/results/<run>   # score a saved run again under the current version
```

Each run writes `evals/results/<date>-<model>/`: `report.txt`, `summary.json` (settings, per-case scores, usage,
cost, the Logfire trace ID, and every fact with the judge's verdict), `human-check.csv` and `judge-verdicts.csv`.
Both experiments are in Logfire, environment `evals`, as "evaluate claude-haiku-5.5 on zone-i1-prose-v3" and
"evaluate gpt-6-luna on zone-i1-prose-v3".

## Results

Runs `2026-12-16-0543-claude-haiku-5.5` and `2026-12-16-0602-gpt-6-luna` (dataset v3), scored under v6
(`*-rescored-v6`).

| | Claude Haiku 5.5 (baseline) | GPT-6 Luna |
| --- | --- | --- |
| Cases passed, of 18, in each repeat | 8, 8, 6 | 9, 7, 9 |
| Cases passed, of 54 | **22** | **25** |
| Required facts found, of 69, in each repeat | 30, 39, 29 | 45, 45, 46 |
| Required facts found, of 207 | **98** (47%) | **136** (66%) |
| Row-changing facts found, of 36 (12 facts × 3) | 24 | 25 |
| Qualifiers to check | 0 | 0 |
| **Unsupported qualifiers** (after my page check) | **0** | **0** |
| Must-not facts | 0 | 0 |
| Facts citing a page outside the case | 0 | 0 |
| Facts returned | 489 | 582 |
| Facts the judge found supported | 431 (88%) | 516 (89%) |
| Facts kept with a check note (failed the app's own checks twice) | 26 | 13 |
| Runs that stopped | 1 (a timeout) | 0 |
| Model requests | 518 | 318 |
| Agent cost | $0.150 | $0.063 |

**Against the proposal's bar:** no unsupported qualifiers, for either model. The other half, 16 of 18 cases
passing, isn't met: the best single repeat passed 9.

**Between the models:** GPT-6 Luna found more required facts in every repeat (45–46 of 69, against 29–39), varied
less from repeat to repeat, used 39% fewer requests and cost less than half as much. The judge found the same
share of each model's facts supported (88–89%). On the 12 facts that change rows the two are close (24 and 25 of
36). For C22A016, the batch in the app, Claude Haiku 5.5 found every row-changing fact (its trip blanks, TOC J and
method used) in all three repeats; GPT-6 Luna missed the method used once.

### Why required facts were missed

Each missed fact was compared with the facts the model did return, to find what kept it from matching:

| Cause | Claude Haiku 5.5 | GPT-6 Luna | Example |
| --- | --- | --- | --- |
| The sample left out, or one fact for several samples | 44 | 20 | E03: "nondetect results for mercury in samples HT02, …" as one fact, where the case expects one per sample |
| A different kind of fact | 30 | 35 | E06: a mercury non-detect whose limit is above the screening level, recorded as "above screening" instead of a limit note (10 facts, both models, every repeat) |
| The analyte named differently | 21 | 4 | Names the case doesn't list |
| Wording or value differs | 1 | 5 | |
| Qualifier differs | 0 | 1 | |
| **Not reported at all** | **8** | **6** | E09: the lab not certified for 1-methylnaphthalene |
| Run stopped | 5 | 0 | One timeout |
| **Total missed, of 207** | **109** | **71** | |

About nine in ten missed facts were found but recorded in another shape. Some of these are real problems with
practical effect: a fact without its sample can't be attached to a row, and "above screening" for a non-detect is
wrong. Others are the scorer being strict. True omissions are rare.

### Checking the judge

**Blind (the official result).** I marked all 44 sampled facts supported. The judge agreed on 41 (93%) and found
3 not supported.

| | Me: supported | Me: not supported |
| --- | --- | --- |
| Judge: supported | 41 | 0 |
| Judge: not supported | 3 | 0 |

Cohen's kappa is 0.00 here, not because we disagree but because I marked no fact unsupported: kappa needs
both to say "no" at least sometimes, so it can't measure agreement on this sample.

**My second look at the three disagreements**, after seeing the judge's reasons, recorded separately so the
blind result stands:

| Fact | The claim | The judge | My second look |
| --- | --- | --- | --- |
| E09 (DOC-0101 p. 1), Claude Haiku 5.5 | "The lab applied no unusual qualifiers; the review did not identify any." | Not supported: the second clause goes beyond the checklist's "No" | **Changed to not supported.** The judge caught an added conclusion the blind pass missed |
| E07 (DOC-0093 p. 13), Claude Haiku 5.5 | "Pesticide validation: no sample was submitted as an MS/MSD in this SDG." | Not supported: the page never says "pesticide" | **Still supported.** The method tested identifies the analyte class; the judge sees only the one page, so it can't make that link |
| E08 (DOC-0111 p. 2), GPT-6 Luna | "The review report says MRLs … were ≤0.5 µg/L, except …" | Not supported: objected to "the review report" and the framing, while agreeing the content matches | **Still supported.** The document is a data validation review report; the judge was wrong |

With the second look: agreement 95%, kappa 0.48 (moderate). In this sample the judge was never more lenient than
the person: every disagreement was the judge being stricter, once rightly.

**My notes on facts I marked supported** show what a yes/no can't: a correct claim missing context that
matters (E07: no field duplicates on p. 20, but p. 21 says duplicates were identified after validation), facts
filed under the wrong kind (E03, E16), and a claim with a detail missing and an extra phrase (E18).

## What I learned

1. **Read the traces before trusting the score.** The first Claude Haiku 5.5 run passed 14 of 54. The Logfire
   traces showed 18 of its runs stopped early because of the harness: it refused a page outside the case as a retry,
   and the tool allows one retry, so a second request ended the run (16 runs; 2 more ran out of requests), a limit
   the app doesn't have. After the fix, 1 of 54 stopped (a timeout), and Haiku passed 21 with the same agent.
2. **Name a check for what it can know.** The scorer called a qualifier "invented" when the answer key didn't list
   it, so a true claim, "TOC results were flagged J", read as an invention. It is now a "qualifier to check", and a
   person decides from the page. Both flagged claims turned out to be correct: the answer key was incomplete.
3. **An answer key has bugs too.** An unquoted comma in the YAML silently dropped two accepted spellings from v2 to
   v4. The answer-key models now reject unknown keys, so that can't happen silently again.
4. **Most misses are shape, not omission.** The models usually found the fact and recorded it without its sample or
   under another kind. That points to the next change: instructions that ask for one fact per sample, say where
   each kind of fact ends, and ask for the qualifier exactly as printed (in 2 of 6 runs the lab's "J (J B)" became
   `J`), measured by rerunning this evaluation.
5. **The judge is useful and stricter than a person.** It caught one added conclusion the blind human pass missed,
   and its wrong calls were all too strict, which is the safer direction for a check on unsupported claims.
6. **The proposal's main risk didn't appear.** Neither model gave an unsupported qualifier. Every fact that changes
   a row still goes to a reviewer beside its page, and for C22A016 those facts were found.

## Limits of this evaluation

- The judge sample had no fact a person marked unsupported, so it shows the judge isn't more lenient than a
  person, not how well it catches a false fact.
- The judge's temperature was ignored by the API, so its verdicts can vary between runs; each report records this.
- The judge is a Claude model judging a Claude model in the baseline, and it sees only the cited page. The human
  comparison is how its verdicts are checked.
- The deterministic check matches facts by their fields and a few keywords, so a correct fact worded or labeled in
  an unexpected way can be missed; the miss breakdown above separates these from true omissions.
- A case gives the agent one document, while the app gives it a whole batch; the instructions, tools and checks are
  the same.
- In E15 to E17 the sample ID is printed only on p. 1 and the qualifier only on p. 2 ("the associated sample"), so
  no single page carries both; the app's check then sends the fact back or keeps it with a note.
- Each report records the dataset file's SHA-256 as checked out, and Windows line endings change it: the v2 dry run
  recorded `6648fc41…` and the v2 paid runs `ccc0a9d7…` for the same file. Compare a run with the file at its commit,
  not by hash alone.
- The reported cost is the agent's; the judge's calls aren't costed in the reports. All paid runs together (v2 and
  v3, both models) cost $0.40 for the agent.
