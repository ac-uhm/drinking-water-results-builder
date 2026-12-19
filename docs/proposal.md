# Red Hill Drinking Water Results Builder Project Proposal

Alemarie Ceria <br>
Final Project Proposal <br>
ICS 603 <br>

**Project goal:** A results builder that turns Zone I1 flushing reports from the emergency response phase, flushing stages 2 and 4, into a reviewed dataset for Red Hill Registry researchers. Researchers explore every batch and search the reports' text, a domain reviewer checks what the app reads against each source page, and the approved results can be exported for analysis with every value linked to its source page.

**Intended user and problem:** The Registry team needs to know what was measured, detected and quantified during flushing, and what was above the screening level in force at the time. Today a researcher does this by hand: finds the results pages in each lab report, copies values and limits, and reads the validation and review reports to see whether they change how a result should be read.

Three things make this hard to do from any single document:

- **Summaries drop details.** A summary table can leave out a qualifier the lab printed, which changes how the value should be read. For example, the Navy results table prints a lead result as `0.270` where the lab report prints `0.27 J`; the missing `J` marks the value as estimated.
- **Screening levels changed over time.** The level a result is judged against depends on the date, and different documents print different levels. For example, naphthalene was 12 µg/L (ISP) in the sampling plan addendum of 2022-01-04 (DOC-0134 p. 26) and 17 µg/L (EAL) in DOH's guidance of 2022-02-12 (DOC-0146 p. 5).
- **Sources disagree.** Two documents can describe the same result differently, and neither can be picked without checking. For example, for DOH sample 011822-48-04 the DOH validated table prints validator `U` on C8–C44 = 38 (DOC-0126 p. 2), while the validation checklist says no results were qualified (DOC-0128 p. 1).

The app has three numbered steps, Explore, Review and Dataset, and four kinds of users:

- **Researchers** use Explore and Dataset without signing in:
  - **Explore**, the landing page, is for understanding where the results came from. It lists every Zone I1 batch, Navy and DOH, grouped by agency, with each batch's lab, documents and review status, and filters by status, agency and lab; it opens filtered to Approved batches, and **All** shows every batch. A batch's page shows its samples and homes, the samples that aren't homes (such as trip blanks), the documents read for it and the other copies on file, and leads an approved batch to its rows in the Dataset. Any document opens at a page, with the rows read from that page.
  - **Report Search**, reached from Explore, searches the report prose by matching words and by similar meaning (for example, what the validators said about holding times), filtered by document type, stage, agency and batch. Each passage links to its page.
  - **Dataset** is for getting the results. Researchers search analytes or samples by name or reviewed alias, filter by category, location and batch, choose columns, open any value's source page with the value boxed, and export every reviewed row for analysis.
- **Reviewers** sign in to use **Review**: they answer each item the app raises about a batch, beside its source page, and approve the batch.
- **Practice reviewers** try Review with one click and no password, on their own practice copy of a batch's review items. Their answers are saved, and they can preview the Dataset with them, but a practice copy is never approved, never reaches the Dataset or the export, and never calls the model.
- **The maintainer** prepares batches, keeps the rulebook, and adds context to items a reviewer marks "Can't tell".

**Example input:** Batch **C22A016**, a Stage 4 Navy batch analysed by EPA's PHILIS mobile lab on samples collected January 13, 2022. Its three public reports are the [lab report](https://jbphh-safewaters.org/public/library/StreamResource.axd?DSN=PUB&Mode=FileImage_Inline&ID=2956) (DOC-0041), the [validation report](https://jbphh-safewaters.org/public/library/StreamResource.axd?DSN=PUB&Mode=FileImage_Inline&ID=2992) (DOC-0077) and the [data review report](https://jbphh-safewaters.org/public/library/StreamResource.axd?DSN=PUB&Mode=FileImage_Inline&ID=3026) (DOC-0111). The maintainer prepared it once, so Review replays the recorded run: which pages the agent read and what it found, with no new model call. In the demo a reviewer answers the batch's items beside their pages, and a researcher then opens total organic carbon in sample 220113-I1-IT02 on Dataset: 2.28 mg/L with the validator's `J`, above the 2,000 ppb (µg/L) screening level printed in the Navy results table (DOC-0005 p. 1). The domain reviewer approved C22A016 in the live app on December 14, 2026, so its 332 rows are in the Dataset and the export.

**Sample input set:** Eleven inputs, each with its expected result and the check that holds the app to it. Three of them belong to work left for later and are marked so. The 18 agent evaluation cases (from validation reports, review reports and DOH checklists) are kept with the evaluation set.
| # | Input | Expected result | Checked by |
| --- | --- | --- | --- |
| 1 | PHILIS VOC results, DOC-0041, pp. 4–18 and 35 | 330 VOC rows with qualifier `U`; reported limits kept; each row linked to its page | pytest (reader) |
| 2 | C22A016 validation report, DOC-0077, p. 3 | HT01, IT05 and JT02 labelled trip blanks; never counted as homes (R4) | eval E01; acceptance 1 |
| 3 | C22A016 TOC: DOC-0041 p. 2; DOC-0077 pp. 1–2 | Printed method `415.3` kept; method used HACH 10267, from the package's own statement (R14); final qualifier `J`, reason `L`, on IT01 (1.88 mg/L) and IT02 (2.28 mg/L) | eval E01, E02; acceptance 1 |
| 4 | Batch 810-12264-1, DOC-0032, pp. 7–13, compared with DOC-0005 | The six `J` flags that the Navy results table omits are kept | Later: needs a reader for the Eurofins layout |
| 5 | Mixed-zone Stage 2 lab bundle, DOC-0003 | Zone I1 taken from sample IDs (R1); A1 and D1 samples left out; QC rows such as matrix spikes skipped (R3) | Later: no Stage 2 batch is prepared |
| 6 | DOH validated TPH table, DOC-0126, p. 1 | TPH-g of 83 for 011522-16-01: lab flags `B,J` kept in the lab column; validator `U` is the final qualifier (R6) | Later: needs a reader for the DOH table |
| 7 | 810-12264-1 review report, DOC-0101, p. 2 | Hexachlorobenzene MDLs (0.0096–0.0099 µg/L) above the 0.0003 µg/L screening level, stated as a limit note; nothing added that the page doesn't say | eval E09 |
| 8 | DA40915 validation report, DOC-0081, pp. 1–2 | Copper above the printed Incident Specific Screening Criteria (2.9 µg/L) in all eight samples; no unsupported qualifier | eval E06 |
| 9 | Naphthalene levels, DOC-0005 pp. 1–2 (and later DOC-0134 p. 26 and DOC-0146 p. 5) | The level printed beside each analyte in the Navy results table is read with its page (naphthalene 17 µg/L EAL); each result is compared with it, and `exceeds_any_level` is set when the result is above it (R11). The dated table with both levels is later work | pytest (reader, rules) |
| 10 | 011822-48-04 C8–C44: DOC-0126 p. 2 vs DOC-0128 pp. 1 and 5 | Neither source's qualifier is picked silently; the result needs a review item showing both pages (R16) | pytest (rules) |
| 11 | A simulated model timeout while C22A016 is prepared | Timeout shown; draft rows and links kept; draft rows left out of the export | acceptance 3 |

Inputs 1–10 come from public documents. Input 11 is synthetic: a test model that waits longer than the app's time limit.

**Expected result and value:** The main output is one long CSV, `results.csv`, with one row per sample × analyte × method, one value per column and no combined cells such as "0.50 J". It comes with `level_comparisons.csv` (below), `data_dictionary.csv` and `manifest.csv` (which batches the export covers, who approved them and when, how many answers, the rulebook version, the model and its estimated cost), in one ZIP. Each row holds:

- sample and batch IDs, `sample_type` (normal, field duplicate, trip blank) and `sampling_condition` (24-hour post-flush or 72-hour stagnation);
- location ID, `location_status`, latitude and longitude where available;
- collection date, `flushing_stage`, `validation_stage` and `lab_package_level` (three different meanings of "stage", R12), and the agency (Navy or DOH);
- the lab, the analyte as printed, the standard name, category and CAS number, the printed method and the method used;
- value, unit, detection and reporting limits, lab qualifier, validator qualifier, final qualifier and `bias` for J+ or J−;
- `exceeds_any_level`: yes when the result is above any screening level it is compared with (R11), and `limit_above_any_level`: yes when its MDL, or a non-detect's reported limit, is above any of them (R15);
- its review status, and a link to the public PDF page the value came from.

`level_comparisons.csv` has one row per result × screening level compared: the level's value, unit, basis and source page, whether the result is above it, and whether the limit is above it. In version one the levels are the ones the Navy results table (DOC-0005) prints beside each analyte; the dated screening-level table that adds every other level in force (R11) is later work, so R11 stays provisional. Researchers pick the level their question needs; the simple flags on the result row err on the cautious side.

Researchers export every reviewed row from all approved batches; the Dataset's filters narrow what they see, not the download. Rows waiting for review are never exported. A hand extraction of one batch, compared with the app's approved rows for missing rows, wrong flags, wrong page links and time taken, is planned as the next check of the app's value.

**Big-picture sketch:** Four screens, in the order a researcher meets them. Numbered areas are the main blocks; dashed boxes are later work.

![Explore: the Zone I1 batch catalog with review status, agency and lab filters; C22A016's page with its samples, homes, the samples that aren't homes, its documents and the link to its Dataset rows; a document opened at a page with the rows read from it.](diagrams/pngs/big-picture-explore.png)

*Explore, the landing page. Every batch, where it came from, and the pages its rows were read from.*

![Report Search: a search for "holding time", how each passage matched (matching words or similar meaning), filters for document type, stage, agency and batch, and passages linked to their pages.](diagrams/pngs/big-picture-search.png)

*Report Search, reached from Explore. It returns report passages with their pages, never a generated answer.*

![Review for a signed-in reviewer: the batch header with its three reports and estimated AI cost, the recorded run replayed, the item list beside the source page with its boxes, the three answers, and approval.](diagrams/pngs/big-picture-review.png)

*Review. Each item sits beside its source page; approval puts the batch's rows in the Dataset and the export.*

![Dataset: analyte and sample search, filters including Batch, the reviewed table with source chips, a source opened in a pop-up with the value boxed, and the export of four CSVs.](diagrams/pngs/big-picture-dataset.png)

*Dataset. A researcher searches, filters, checks a value on its page, and exports the reviewed rows.*

**Workflow or component sketch:**

![Flowchart from preparing a batch on the command line, through the rule-based reader, the agent's reading with its timeout and evidence checks, review items, the reviewer's answers, the maintainer's context for Can't tell, and approval.](diagrams/pngs/review-flow.png)

*One batch from Prepare to reviewed rows. Each diamond is a decision; the right column holds the other branch.*

![Component diagram: users and the browser, FastAPI on Cloud Run, the maintainer's command line, Neon Postgres with pgvector, the course model gateway, Logfire, Secret Manager, the load scripts and the public PDFs, GitHub Actions and Cloud Build.](diagrams/pngs/components.png)

*Which part owns the work. Each arrow is labelled with what it carries.*

![Sequence diagram of preparing C22A016 on the command line and reviewing it in the browser, with a frame for a model timeout.](diagrams/pngs/batch-sequence.png)

*Preparing and reviewing C22A016, top to bottom. Solid arrows are requests; dashed arrows are replies. The timeout frame is the failure case.*

**Data source and access:** The class version loads the page text, word positions and page pictures of 140 public Zone I1 flushing reports, Stages 2 and 4: the Navy lab, validation and data review reports, the Navy data summaries and results table, and the DOH lab reports, validated tables and the six validation checklists behind them (DOC-0127 to DOC-0132), which are the only documents that explain the DOH validator's `J+` and `U`. The Explore catalog lists every batch. Report Search covers the prose of the reports linked to a batch (validation reports, review reports, checklists and lab narrative pages, never results tables): 2,305 passages from 505 pages of 96 documents. Version one builds reviewed rows for batch C22A016; every other batch is listed as not prepared, and adding one needs a reader for its lab's layout and a review. All are posted on the Navy's JBPHH Safe Waters library or DOH's website, and the Registry's archive catalog records each document's batch, public URL and SHA-256 fingerprint.

The deployed app doesn't download PDFs at run time. One-time load scripts store each document's page text, word positions, page pictures and passage embeddings in Neon; every value links to the public PDF at its page. Sample locations come from the street addresses in the Navy results table (DOC-0005), with the coordinates on the Safe Waters JBPHH Drinking Water Monitoring Dashboard, which marks most of them as estimated, in the export. No data in the app is private.

**Up to three core features:**

1. **Review a batch.** A rule-based reader turns the results tables into draft rows linked to their pages. The agent reads the validation report, review report and lab narrative into facts with evidence. The app applies the rules and raises review items; a reviewer answers each one beside its source page and approves the batch.
2. **Find and export reviewed results (Dataset).** Search analytes by standard name or reviewed alias, or samples by ID; filter by category, location and batch; open any value's page with the value boxed, and its screening-level comparisons; export the reviewed rows with the level comparisons, data dictionary and manifest.
3. **Explore the sources.** See every Zone I1 batch with its documents and review status; open any document at a page; search the report prose by words or by meaning.

![Feature tree of version one: Explore, Review, Dataset, keeping records and checks, each with its jobs, and later work.](diagrams/pngs/feature-tree.png)

*Version one grouped into steps and jobs. Dashed boxes are checks or later work.*

**LLM role:** A Pydantic AI agent reads report prose, using Claude Haiku 5.5 through the course model gateway. It has two tools, `list_batch_documents` and `read_page`, which return stored page text; the model never touches the database. Its output is a validated `BatchFacts` object. Each `Fact` has a kind (sample type, qualifier, method used, limit note, above screening, coverage or recommendation), the sample, analyte and method it applies to, the value and qualifier as printed, the reason, and an evidence ID such as `DOC-0077:p2`. The app checks each fact as it arrives: a fact that cites a page the agent didn't read, or whose sample, analyte, value or qualifier isn't printed on its page, is sent back to the model to fix, and is kept with a check note for the reviewer if it still fails; evidence from outside the batch's own reports is flagged. The instructions require the agent to state only what the page says: in round 1 every case the reviewer marked wrong had stated more than its page. Only three kinds of fact can change a row (a sample type, a method used and a validator's qualifier), and each becomes a review item; the rest are context for the reviewer. The model only proposes; nothing it says reaches the export until a reviewer approves the batch. Every run records its model requests, tokens and estimated cost, which Review and the manifest show.

**Data use:** The rules live in plain Python (`app/rules.py`), each with its tests, and are listed with their status and decisions in [`docs/rulebook.md`](rulebook.md), which the app's rulebook page shows. In brief:

- **Matching.** Results are matched by batch, sample, analyte and method (R5). When a batch has more than one copy, the copies are to be compared row by row, with a difference as a review item and no copy preferred silently (R2); in version one C22A016's Level 4 copy (DOC-0042) is listed as not compared yet.
- **Qualifiers.** Lab and validator qualifiers are kept side by side; `final_qualifier` is the validator's when there is one (R6). Review reports' statements stay recommendations (R7). Detected and quantified follow the printed definitions, with the page cited (R8).
- **Screening levels.** Each result is compared with every level printed for it, a non-detect is never an exceedance, and `exceeds_any_level` is set when any level is exceeded (R11, provisional until the dated screening-level table is added).
- **Counting homes.** Homes are counted by distinct location, so field duplicates, 72-hour samples and repeat visits never add a home, and trip blanks are never counted (R4). Samples without a location stay in the data and exports (R13).
- **Disagreements.** When two sources disagree about the same result, the app opens a review item showing both pages (R16).

**Saved records:** Neon Postgres keeps two groups of records. Every table has a numeric ID, and every link is a foreign key.

*Loaded once from the archive:*

- A **document** (one public report) has many **pages** (page text and word positions, with a picture of the page), and each page has many **passages** (a piece of page text with its embedding and a hash, for Report Search). Deleting a document deletes its pages and passages.
- **Batches** and **documents** are linked many-to-many through **batch documents**, which record each document's role: lab report, validation report, review report, or other copy.
- A **location** has many **samples**. A sample's location is optional, because a trip blank has none.
- An **analyte** has many **aliases**, one per printed name, each unique.
- **Qualifier definitions** hold each qualifier's printed meaning and its page (R8). **Printed levels** hold each level the Navy results table prints beside an analyte, with its basis and page (R11).

*Saved as people use the app:*

- A **user** has a name and a role: reviewer, maintainer or practice reviewer.
- A **batch** has many **runs**, one per Prepare, plus practice runs: copies of a run's review items for practice reviewers, marked as practice and never exported. Each run records its status (`draft`, `timed_out` or `approved`), who approved it and when, the model, its requests, input, output and cached tokens, its cost, and its Logfire trace ID.
- A **run** has many **results** (sample × analyte × method, each linked to its sample, analyte and source page), many **steps** (one per tool call, in order, with the page it read), many **facts** (the agent's statements, each linked to its evidence page) and many **review items**.
- Each **review item** has many **decisions**: every answer is kept (Matches the report, Fix the value or Can't tell, with a note, the user who answered, and when), and the latest counts. The maintainer's context on a Can't tell item is kept with the pages it cites. Answers lock when the batch is approved.
- Samples link to batches only through their results, because one sample can be tested in several batches.
- Deleting a run deletes its results, steps, facts, review items and decisions. A batch, sample, location, analyte, user or page can't be deleted while anything refers to it.
- Approval rewrites no stored row: the Dataset and the export work out each row when it is read, from the row as the reader read it and the latest answer to each item.

Everything is read from the database, so a batch reopens after a restart with its status, rows, sources and decisions. Preparing again always creates a new draft; the approved run stays in the export until the new one is approved.

**Searchable text:** Report passages. Each page of report prose is split into passages, embedded, and stored in pgvector. A user who searches "holding time" gets the passages that use those words and the passages closest in meaning, across validation reports and checklists, each with its document and page; reviewed analyte aliases widen the words searched. The app returns passages only, never a generated answer. Analyte search on Dataset is by names and reviewed aliases, not by meaning, so a researcher never gets a chemical that only sounds similar.

**Human review:** A reviewer answers every item before approving:

- each fact the agent proposes that can change a row (sample types, method used, validator qualifier), and any sample whose type no report states;
- each disagreement between sources;
- transcription checks: five randomly chosen rule-read values per batch, at least one from each results layout, checked against their pages (a setting until the reviewer confirms the number).

Each item opens its source page with the relevant fields boxed and numbered to match the item's fields, and the PDF opens at the cited page. **Matches the report** accepts the item, **Fix the value** records the right value with a note, and **Can't tell** records what the reviewer would need, holds approval, and asks the maintainer to add context, after which the reviewer answers again. When every item is answered and none is Can't tell, the app asks the reviewer to approve the batch. For C22A016 that is nine items: three facts to confirm, one sample whose type no report states, and five transcription checks.

**One failure case:** While C22A016 is being prepared, the model doesn't answer within the app's time limit. Prepare reports "The model timed out while reading DOC-0077.", marks the run `timed_out`, and keeps the rule-read draft rows and their page links, which can be reopened. No row from this run enters the export, an earlier approved version (if any) stays in the export, and the maintainer can prepare the batch again.

**Three acceptance criteria (include at least one failure case):**

1. Given the three public C22A016 reports, when the batch is prepared, then the draft shows source-linked results and the agent's facts, including the three trip blanks and the validator's `J` on both TOC results. *Test:* [`tests/test_acceptance.py::test_c22a016_draft_shows_trip_blanks_and_toc_j`](../tests/test_acceptance.py)
2. Given an approved C22A016 batch, when the app restarts and a user reopens and exports it, then the saved results and decisions are there and the CSV contains the approved rows with their source links. *Test:* [`tests/test_acceptance.py::test_approved_batch_survives_restart_and_exports`](../tests/test_acceptance.py)
3. **(Failure.)** Given a C22A016 draft with rule-read rows, when the model times out, then the app shows the timeout, the draft and its source links can be reopened, and its rows are left out of the export. *Test:* [`tests/test_acceptance.py::test_timeout_keeps_draft_out_of_export`](../tests/test_acceptance.py)

**Outside version one:**

- the remaining Zone I1 batches (810-12264-1 was next), the other flushing zones and the other monitoring phases;
- comparing copies of a batch (R2) and the dated screening-level table (R11);
- preparing a batch from the app rather than the command line;
- a map of sample locations, batch timelines, a Summary view, pages for each place, and milestones across batches;
- OCR of scanned reports;
- linking results to the lab's QC batches, grouping review recommendations, and checking calculated totals;
- a screen for promoting repeated corrections to rules;
- exposure calculations.

Scope, zone and phase are data, not code, so adding batches is a data change.

**Open questions:**

- *Decision to make:* How many transcription checks a batch needs, and whether they follow the step-up approach in EPA Region 1's draft validation guidance (check a sample, check more after an error, then everything). With the domain reviewer from review round 3; until then it is five, as a setting.
- *Learned later:* Which qualifier the dataset shows by default where DOH's validated table and the marked lab page disagree. Each such case is a review item meanwhile (R16); the domain reviewer was asked in round 3.

**Next investigation:** The biggest uncertainty was whether the agent reads validation prose without unsupported qualifiers or stating more than the page says; a wrong `J` or `U` changes how a result is read. The 18 evaluation cases were run three times each on Claude Haiku 5.5 and on GPT-6 Luna, recording required facts found, unsupported qualifiers, and facts that cite the wrong page. A qualifier the answer key doesn't list for a named sample is a qualifier to check: a person reads the page and marks it an unsupported qualifier (the page doesn't say it) or missing from the answer key (it does). The bar was at least 16 of 18 cases passing with no unsupported qualifiers; if unsupported qualifiers appeared, validator qualifiers would move to rules. **Outcome:** neither model gave an unsupported qualifier, so the design stays, but the 16-of-18 bar was not met (the best single repeat passed 9). Most missed facts were found but recorded in another shape, such as one fact for several samples. The next change is clearer agent instructions (one fact per sample, where each kind of fact ends, the qualifier exactly as printed), measured by running the same cases again. The cases, both models' results, the LLM judge and its check against a person are in [`docs/EVALUATIONS.md`](EVALUATIONS.md).

**What was built:** Version one is live and does what this proposal set out for one batch: C22A016 was prepared by the agent, reviewed item by item beside its pages, and approved by the domain reviewer, and its 332 rows are in the Dataset and the export with a link to every source page. All three acceptance criteria pass as tests when run locally against the project database (CI skips them, because it has no database holding the report pages), and the evaluation answered the main risk. Where the build differs from the first plan, this document now describes the app as built: Explore became the landing page, with Report Search as its own page; Review needs a sign-in, and a practice reviewer can try it in one click; Prepare runs from the command line and Review replays the recorded run; values open in a pop-up of their page rather than a page of their own; and the map, the timelines, copy comparison, the dated screening-level table and the second batch moved to later work, to finish one batch well.
