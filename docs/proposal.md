# Red Hill Drinking Water Results Builder Project Proposal

Alemarie Ceria <br>
Final Project Proposal <br>
ICS 603 <br>

**Project goal:** A results builder that helps Red Hill Water Registry researchers turn scoped Zone I1 flushing reports into a reviewed dataset that they can check against the original reports and export for analysis.

**Intended user and problem:** The Registry team needs to know what was measured, detected and quantified during flushing, and what was above the screening level in force at the time. Today a researcher does this by hand: finds the results pages in each lab report, copies values and limits, and reads the validation and review reports to see whether they change how a result should be read.

Three things make this hard to do from any single document:

- **Summaries drop details.** A summary table can leave out a qualifier the lab printed, which changes how the value should be read. For example, the Navy results table prints a lead result as `0.270` where the lab report prints `0.27 J`; the missing `J` marks the value as estimated.
- **Screening levels changed over time.** The level a result is judged against depends on the date, and different documents print different levels. For example, naphthalene was 12 µg/L (ISP) in the sampling plan addendum of 2022-01-04 (DOC-0134 p. 26) and 17 µg/L (EAL) in DOH's guidance of 2022-02-12 (DOC-0146 p. 5).
- **Sources disagree.** Two documents can describe the same result differently, and neither can be picked without checking. For example, for DOH sample 011822-48-04 the DOH validated table prints validator `U` on C8–C44 = 38 (DOC-0126 p. 2), while the validation checklist says no results were qualified (DOC-0128 p. 1).

The application has four kinds of users:

- **Researchers** use two pages:
  - **Explore**, the landing page, is for understanding where the results came from. It opens on an overview of every Zone I1 batch, with its dates, documents, review status and sample locations on a map. Researchers search the report text by meaning (for example, what the validators said about holding times), and see each batch's documents, timeline, other copies and sample locations.
  - **Dataset** is for getting the results. Researchers search analytes by name or printed alias, filter by stage, agency, location and date, open any value with its source page and every screening level it is compared with, and export the approved rows for analysis.

  Every user can open Explore and Dataset, and export, without signing in.
- **Reviewers** use **Review**: they decide each item the app raises about a batch, beside its source page, and approve the batch. Everyone else can read Review but not decide.
- **Practice reviewers** try Review on a practice copy of a batch's review items. Their answers are saved, but a practice copy never reaches the Dataset or the export, and it never calls the model.
- **The maintainer** prepares batches, keeps the rulebook, and resolves items a reviewer marks "can't tell".

**Example input:** Batch **C22A016**, a Stage 4 Navy batch analysed by EPA's PHILIS mobile lab on samples collected January 13, 2022. Its three public reports are the [lab report](https://jbphh-safewaters.org/public/library/StreamResource.axd?DSN=PUB&Mode=FileImage_Inline&ID=2956) (DOC-0041), the [validation report](https://jbphh-safewaters.org/public/library/StreamResource.axd?DSN=PUB&Mode=FileImage_Inline&ID=2992) (DOC-0077) and the [data review report](https://jbphh-safewaters.org/public/library/StreamResource.axd?DSN=PUB&Mode=FileImage_Inline&ID=3026) (DOC-0111). In the demo the maintainer chooses **Re-run** so the agent reads the report prose live, Review shows the reviewer's decisions and approval, and a researcher then opens total organic carbon in sample 220113-I1-IT02 on Dataset: 2.28 mg/L with the validator's `J`, above the 2,000 µg/L screening level printed in the Navy results table (DOC-0005 p. 1). If a second batch (810-12264-1) is ready, the demo also shows a naphthalene result compared with its two dated screening levels.

**Sample input set:** Eleven inputs, each with its expected result and the check that holds the app to it. The 18 agent evaluation cases (from validation reports, review reports and DOH checklists) are kept with the evaluation set.
| # | Input | Expected result | Checked by |
| --- | --- | --- | --- |
| 1 | PHILIS VOC results, DOC-0041, pp. 4–18 and 35 | 330 VOC rows with qualifier `U`; reported limits kept; each row linked to its page | pytest (reader) |
| 2 | C22A016 validation report, DOC-0077, p. 3 | HT01, IT05 and JT02 labelled trip blanks; never counted as homes (R4) | eval E01; acceptance 1 |
| 3 | C22A016 TOC: DOC-0041 p. 2; DOC-0077 pp. 1–2 | Printed method `415.3` kept; method used HACH 10267, from the package's own statement (R14); final qualifier `J`, reason `L`, on IT01 (1.88 mg/L) and IT02 (2.28 mg/L) | eval E01, E02; acceptance 1 |
| 4 | Batch 810-12264-1, DOC-0032, pp. 7–13, compared with DOC-0005 | The six `J` flags that the Navy results table omits are kept | pytest (reader) |
| 5 | Mixed-zone Stage 2 lab bundle, DOC-0003 | Zone I1 taken from sample IDs (R1); A1 and D1 samples left out; QC rows such as matrix spikes skipped (R3) | pytest (rules) |
| 6 | DOH validated TPH table, DOC-0126, p. 1 | TPH-g of 83 for 011522-16-01: lab flags `B,J` kept in the lab column; validator `U` is the final qualifier (R6) | pytest (reader) |
| 7 | 810-12264-1 review report, DOC-0101, p. 2 | Hexachlorobenzene MDLs (0.0096–0.0099 µg/L) above the 0.0003 µg/L screening level, stated as a limit note; nothing added that the page doesn't say | eval E09 |
| 8 | DA40915 validation report, DOC-0081, pp. 1–2 | Copper above the printed Incident Specific Screening Criteria (2.9 µg/L) in all eight samples; no unsupported qualifier | eval E06 |
| 9 | Naphthalene levels, DOC-0134 p. 26 and DOC-0146 p. 5 | Two dated rows in the screening-level table (12 µg/L ISP; 17 µg/L EAL); each result compared with both, and `exceeds_any_level` set above 12 µg/L (R11) | pytest (rules) |
| 10 | 011822-48-04 C8–C44: DOC-0126 p. 2 vs DOC-0128 pp. 1 and 5 | A review item showing both pages; neither source is picked silently (R16) | pytest (rules) |
| 11 | A simulated model timeout while C22A016 is prepared | Timeout shown; draft rows and links kept; draft rows left out of the export | acceptance 3 |

Inputs 1–10 come from public documents. Input 11 is synthetic: a test model that waits longer than the app's time limit.

**Expected result and value:** The main output is one long CSV, `results.csv`, with one row per sample × analyte × method, one value per column and no combined cells such as "0.50 J". It comes with `level_comparisons.csv` (below), `data_dictionary.csv` and `manifest.csv` (which batches the export covers, who approved them, and the rulebook version). Each row holds:

- sample and batch IDs, `sample_type` (normal, field duplicate, trip blank) and `sampling_condition` (24-hour post-flush or 72-hour stagnation);
- location ID, `location_status`, latitude and longitude where available;
- collection and analysis dates, `flushing_stage`, `validation_stage` and `lab_package_level` (three different meanings of "stage", R12), and the agency (Navy or DOH);
- the lab, the analyte as printed, the standard name and CAS number, the printed method and the method used;
- value, unit, detection and reporting limits, lab qualifier, validator qualifier, final qualifier and `bias` for J+ or J−;
- `exceeds_any_level`: yes when the result is above any screening level it is compared with (R11), and `limit_above_any_level`: yes when its MDL, or a non-detect's reported limit, is above any of them (R15);
- a link to the public PDF page the value came from.

`level_comparisons.csv` has one row per result × screening level: every level printed for the result in the source documents and every row of the dated screening-level table for its analyte. Each row holds the level's value, unit, basis, effective dates and source page, whether the result is above it, and whether the limit is above it. Researchers pick the level their question needs; the simple flags on the result row err on the cautious side.

Researchers can export the rows they have filtered or every approved row. Draft rows are never exported. To check that the app helps, a researcher will extract one batch by hand and compare it with the app's approved rows, counting missing rows, wrong flags, links to the wrong page, and the time each approach takes.

**Big-picture sketch:** Three pages. Numbered areas become the main blocks; dashed boxes mark an open question.

![Dataset page: analyte search, filters and export, the approved results table with source chips, and one value opened as a full page with its sources.](diagrams/pngs/big-picture-dataset.png)

*Dataset, the landing page. A researcher searches, filters, opens a value with its sources, and exports approved rows.*

![Review page for reviewers: batch header with its three reports, how the agent read the batch, review items with Confirm, Correct or Can't tell, and approval.](diagrams/pngs/big-picture-review.png)

*Review. Each item sits beside its source page; approval moves the batch's rows into the export.*

![Explore page: report passage search by meaning, batch timelines with their documents and copies, and a small map of the batch's sample locations.](diagrams/pngs/big-picture-explore.png)

*Explore. Passage search returns report passages with their pages, never a generated answer.*

**Workflow or component sketch:**

![Flowchart from a batch in scope through rule-based reading, copy comparison, the agent's reading, timeout and evidence checks, rules, the reviewer's decisions and approval.](diagrams/pngs/review-flow.png)

*One batch from the catalog to approved rows. Each diamond is a decision; the right column holds the other branch.*

![Component diagram: users and the browser, FastAPI on Cloud Run, Neon Postgres with pgvector, the model gateway, Logfire, Secret Manager, the one-time load script and GitHub Actions.](diagrams/pngs/components.png)

*Which part owns the work. Each arrow is labelled with what it carries.*

![Sequence diagram of a re-run of C22A016, with a frame for the normal path and a frame for a model timeout.](diagrams/pngs/batch-sequence.png)

*One re-run of C22A016, top to bottom. Solid arrows are requests; dashed arrows are replies. The lower frame is the failure case.*

**Data source and access:** The class version loads the page text of every public Zone I1 flushing report, Stages 2 and 4: the Navy lab, validation and data review reports, the Navy data summaries and results table, and the DOH lab reports, validated tables and the six validation checklists behind them (DOC-0127 to DOC-0132), which are the only documents that explain the DOH validator's `J+` and `U`. Report search and the Explore overview cover all of them. Version one builds reviewed rows for batch C22A016, and for 810-12264-1 if time allows; every other batch is listed as not prepared, and adding one needs a reader for its lab's layout and a review. All are posted on the Navy's JBPHH Safe Waters library or DOH's website, and the Registry's archive catalog records each document's batch, public URL and SHA-256 fingerprint.

The deployed app doesn't download PDFs at run time. A one-time script loads each document's page text, word positions and passage embeddings into Neon; every value links to the public PDF at its page. Sample locations come from the Navy results table (DOC-0005) and the coordinates on the Safe Waters JBPHH Drinking Water Monitoring Dashboard, which marks most of them as estimated. DOH gives a street and cross street only, so its three intersections are placed by hand and marked approximate. The app shows the street addresses printed in the Navy's public results table; no data in the app is private.

**Up to three core features:**

1. **Review a batch.** Rule-based readers turn results tables into draft rows linked to their pages. The agent reads validation reports, review reports and lab narratives into facts with evidence. The app compares copies of a batch, applies the rules, and raises review items; a reviewer decides each one beside its source page and approves the batch.
2. **Find and export approved results (Dataset).** Search analytes by standard name or reviewed alias; filter by stage, agency, location and date; open any value as a full page with its sources and its screening-level comparisons; export approved rows with the data dictionary and manifest.
3. **Explore the sources.** Search the report text by meaning; see each batch's documents, timeline and copies; see where the batch sampled on a map.

![Feature tree of version one: Dataset, Review, Explore, keeping records and checks, each with its jobs, and later work.](diagrams/pngs/feature-tree.png)

*Version one grouped into pages and jobs. Dashed boxes are checks or later work.*

**LLM role:** A Pydantic AI agent reads report prose. It has two tools, `list_batch_documents` and `read_page`, which return stored page text; the model never touches the database. Its output is a validated `BatchFacts` object. Each `Fact` has a kind (sample type, qualifier, method used, limit note, above screening, coverage or recommendation), the sample, analyte and method it applies to, the value and qualifier as printed, the reason, and an evidence ID such as `DOC-0077:p2`. The app resolves each evidence ID to a document and page and flags any that point outside the batch. The instructions require the agent to state only what the page says: in round 1 every case the reviewer marked wrong had stated more than its page. The model only proposes; nothing it says reaches the export until a reviewer approves the batch.

**Data use:** The rules live in plain Python (`app/rules.py`), each with its tests, and are listed with their status and decisions in [`docs/rulebook.md`](rulebook.md). In brief:

- **Matching.** Lab and validation records are matched by batch, sample, analyte and method. When a batch has more than one copy, the copies are compared row by row; a difference is a review item, and no copy is preferred silently (R2).
- **Qualifiers.** Lab and validator qualifiers are kept side by side; `final_qualifier` is the validator's when there is one (R6). Review reports' statements stay recommendations (R7). Detected and quantified follow the printed definitions, with the page cited (R8).
- **Screening levels.** Each result is compared with every level printed for it and every row of a dated screening-level table with cited sources; `exceeds_any_level` is set when any is exceeded, a non-detect is never an exceedance, and a printed level that matches no table row is a review item (R11, provisional).
- **Counting homes.** Homes are counted by distinct location, so field duplicates, 72-hour samples and repeat visits never add a home (R4). Samples without a location stay in the data and exports, off the map (R13).
- **Disagreements.** When two sources disagree about the same result, the app opens a review item showing both pages (R16).

**Saved records:** Neon Postgres keeps two groups of records. Every table has a numeric ID, and every link is a foreign key.

*Loaded once from the archive:*

- A **document** (one public report) has many **pages** (page text), and each page has many **passages** (a piece of page text with its embedding and a hash, for passage search). Deleting a document deletes its pages and passages.
- **Batches** and **documents** are linked many-to-many through **batch documents**, which record each document's role: lab report, validation report, review report, or other copy.
- A **location** has many **samples**. A sample's location is optional, because a trip blank has none.
- An **analyte** has many **aliases**, one per printed name, each unique.
- **Qualifier definitions** hold each qualifier's printed meaning and its page (R8). **Screening levels** hold each analyte's dated levels, with basis and source page (R11).

*Saved as people use the app:*

- A **user** has a name and a role: reviewer, maintainer or practice reviewer.
- A **batch** has many **runs**, one per Prepare or Re-run, plus practice runs: copies of a run's review items for practice reviewers, marked as practice and never exported. Each run records its status (`draft`, `timed_out` or `approved`), who approved it and when, the model, its requests, input, output and cached tokens, its cost, and its Logfire trace ID.
- A **run** has many **results** (sample × analyte × method, each linked to its sample, analyte and source page), many **steps** (one per tool call, in order, with the page it read), many **facts** (the agent's statements, each linked to its evidence page) and many **review items**.
- Each **review item** has many **decisions**: every answer is kept (confirm, correct or can't tell, with a note, the user who decided, and when), and the latest counts. Answers lock when the batch is approved.
- Samples link to batches only through their results, because one sample can be tested in several batches.
- Deleting a run deletes its results, steps, facts, review items and decisions. A batch, sample, location, analyte, user or page can't be deleted while anything refers to it.
- Word positions are loaded with each page's text, for the evidence boxes and search highlights. QC linking and rule proposals come later, each as its own migration.

Everything is read from the database, so a batch reopens after a restart with its status, rows, sources and decisions. Re-run always creates a new draft; the approved run stays in the export until the new one is approved.

**Searchable text:** Report passages. Each page of text is split into passages, embedded, and stored in pgvector. A user who searches "holding time" gets the passages that discuss holding times across validation reports and checklists, closest first, each with its document and page. The app returns passages only, never a generated answer. Analyte search on Dataset is by names and reviewed aliases, not by meaning, so a researcher never gets a chemical that only sounds similar.

**Human review:** A reviewer decides every item before approving:

- each fact the agent proposes;
- each disagreement between sources, including copies that differ;
- transcription checks: five randomly chosen rule-read values per batch, at least one from each results layout, checked against their pages (a setting until the reviewer confirms the number).

Each item opens its source page with the relevant fields boxed in colour, and the PDF opens at the cited page. **Confirm** accepts the item, **Correct** records the right value with a note, and **Can't tell** sends the item to the maintainer. When every item is decided, the app asks the reviewer to approve the batch. Repeated corrections become rule proposals for the next review round.

**One failure case:** While C22A016 is being prepared, the model doesn't answer within the app's time limit. The app shows "The model timed out while reading DOC-0077", marks the run `timed_out`, and keeps the rule-read draft rows and their page links, which can be reopened. No row from this run enters the export, an earlier approved version (if any) stays in the export, and the maintainer can choose Re-run.

**Three acceptance criteria (include at least one failure case):**

1. Given the three public C22A016 reports, when the batch is prepared, then the draft shows source-linked results and the agent's facts, including the three trip blanks and the validator's `J` on both TOC results. *Test:* [`tests/test_acceptance.py::test_c22a016_draft_shows_trip_blanks_and_toc_j`](../tests/test_acceptance.py)
2. Given an approved C22A016 batch, when the app restarts and a user reopens and exports it, then the saved results and decisions are there and the CSV contains the approved rows with their source links. *Test:* [`tests/test_acceptance.py::test_approved_batch_survives_restart_and_exports`](../tests/test_acceptance.py)
3. **(Failure.)** Given a C22A016 draft with rule-read rows, when the model times out, then the app shows the timeout, the draft and its source links can be reopened, and its rows are left out of the export. *Test:* [`tests/test_acceptance.py::test_timeout_keeps_draft_out_of_export`](../tests/test_acceptance.py)

**Outside version one:**

- the remaining Zone I1 reports, the other flushing zones and the other monitoring phases;
- a Summary view, pages for each place, and milestones across batches;
- OCR of scanned reports;
- linking results to the lab's QC batches, grouping review recommendations, and checking calculated totals;
- a screen for promoting repeated corrections to rules;
- exposure calculations.

Scope, zone and phase are data, not code, so adding batches is a data change.

**Open questions:**

- *Decision to make:* How many transcription checks a batch needs, and whether they follow the step-up approach in EPA Region 1's draft validation guidance (check a sample, check more after an error, then everything). With the reviewer in review round 3; until then it is five, as a setting.
- *Learned later:* Which qualifier the dataset shows by default where DOH's validated table and the marked lab page disagree. Each such case is a review item meanwhile (R16); the reviewer answers in round 3.

**Next investigation:** The biggest uncertainty is whether the agent reads validation prose without unsupported qualifiers or stating more than the page says; a wrong `J` or `U` changes how a result is read. I'll run the 18 evaluation cases on the chosen model and record required facts found, unsupported qualifiers, and facts that cite the wrong page. A qualifier the answer key doesn't list for a named sample is a qualifier to check: a person reads the page and marks it an unsupported qualifier (the page doesn't say it) or missing from the answer key (it does). If at least 16 of 18 cases pass and there are no unsupported qualifiers, the design stays. If there are, the agent will propose only sample types, methods used, coverage and limit notes, and recommendations, and validator qualifiers will be read by rules from the validators' qualified-results tables, which exist for most batches.
