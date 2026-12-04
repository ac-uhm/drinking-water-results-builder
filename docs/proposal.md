# Red Hill Drinking Water Results Builder

Alemarie Ceria <br>
Final Project Proposal <br>
ICS 603 <br>

## Project goal

A results builder that helps Red Hill Water Registry research assistants turn Zone I1 flushing reports into a reviewed dataset that researchers can check against the original reports and export for analysis.

## Intended users and problem

The Registry team needs to know what was measured, detected, quantified, and above a screening level during flushing. A research assistant currently finds the results pages, copies values and limits, and checks whether a validation report changed how a result should be interpreted. The Navy summaries are useful for comparison, but they can omit details. For example, the Navy results table shows a lead result of `0.270` where the lab report records `0.27 J`. The missing `J` matters because it marks the result as estimated.

The research assistant reviews flagged items and approves batches. Researchers search and export the approved results and can open the page behind a value.

## Example input

The demo starts with **C22A016**, a Stage 4 Navy batch that is already in the queue. Its sources are the [PHILIS lab report](https://jbphh-safewaters.org/public/library/StreamResource.axd?DSN=PUB&Mode=FileImage_Inline&ID=2956) (DOC-0041), the [validation report](https://jbphh-safewaters.org/public/library/StreamResource.axd?DSN=PUB&Mode=FileImage_Inline&ID=2992) (DOC-0077), and the [data review report](https://jbphh-safewaters.org/public/library/StreamResource.axd?DSN=PUB&Mode=FileImage_Inline&ID=3026) (DOC-0111). I’ll choose **Re-run** to show the agent reading report prose live.

## Sample input set

| Input | Expected result |
| --- | --- |
| PHILIS VOC results, DOC-0041, pp. 4–18 and 35 | Read 330 VOC rows with qualifier `U`. Keep the reported limits and link each row to its results page. |
| C22A016 validation report, DOC-0077, p. 3 | Label HT01, IT05, and JT02 as trip blanks and exclude them from counts of sampled homes. |
| C22A016 TOC results, DOC-0041, pp. 2 and 38–39, and DOC-0077, p. 2 | Keep the printed method `415.3`, record HACH 10267 as the actual method, and record final qualifier `J` with reason `L` for both TOC results. |
| Eurofins South Bend batch 810-12264-1, DOC-0032, pp. 7–13, compared with DOC-0005 | Preserve the six `J` flags from the lab report that the Navy results table omitted. |
| Mixed-zone Stage 2 lab bundle, DOC-0003 | Identify Zone I1 from sample IDs. Leave out A1 and D1 samples and skip quality-control rows such as matrix spikes. |
| DOH validated TPH table, DOC-0126 | For the TPH-g result reported as `83`, keep the lab flags and record the validator’s `U` as the final qualifier. |
| Simulated model timeout during C22A016 preparation | Show the timeout, retain the parsed draft for review, and keep the draft out of the approved export. |

The report examples come from public documents. The timeout is a synthetic test using the same batch.

## Expected result and value

The main output is **one long CSV with one row per sample × analyte × method, one value per column, and no combined cells**. Researchers can export the filtered rows or all approved rows from the 25-document scope across Stages 2 and 4. The app shows which batches the export covers. The remaining Zone I1 reports are outside the class release.

The table includes sample and batch IDs, sample type, location ID where available, collection and analysis dates, stage, Navy or DOH source, lab, analyte name as printed, standard name, CAS number where applicable, method, value, unit, detection and reporting limits, and qualifiers. A corrected method has its own column. Each result links to the public PDF page where it was reported.

The export supports the team’s comparisons across labs, dates, and methods. A wide table, analyte lists by stage and source, and the flushing columns of the phase matrix can all be derived from the CSV later. To check whether the app helps, I’ll have a research assistant compare one prepared batch with a manual extraction and count missing rows, incorrect flags, and source links that need correction.

## Big-picture sketches

![Batch review screen with an automatically prepared queue, optional Re-run, flagged items, and source pages.](diagrams/pngs/big-picture-review.png)

*The reviewer opens a prepared batch and checks the items the app flagged.*

![Researcher results screen with analyte search, filters, source links, and filtered or full approved CSV export.](diagrams/pngs/big-picture-dataset.png)

*Researchers can export the filtered view or all approved rows in the class scope.*

## Workflow sketch

![Review flow from automatic batch preparation through source checks, a model failure branch, and approval.](diagrams/pngs/review-flow.png)

[Optional C22A016 re-run sequence](diagrams/embeds/batch-sequence.embed.html) · [Application components](diagrams/pngs/components.png)

## Data source and access

The class version uses 25 public reports and tables. The archive catalog identifies the public Stage 2 Navy lab bundle, the selected Stage 4 Navy lab, validation, and review reports, and the DOH validated tables and supporting lab reports. The public Navy summaries and results table support cross-checks. Each source reference includes the public PDF URL and page number.

## Three core features

1. **Prepare a batch.** The app prepares every batch in scope automatically and shows its status in the queue. The catalog supplies the reports for each batch. A reviewer can choose **Prepare** or **Re-run** on demand for any scoped batch.
2. **Review, approve, and reopen.** The reviewer checks flagged items beside the supporting source, confirms or corrects them, and approves the batch. The app saves the results and decisions for later access.
3. **Find and export approved results.** Researchers search by analyte meaning, filter by stage, source, location, or date, check source pages, and download the approved rows as CSV.

## LLM role

Rule-based readers extract values and limits from the lab and DOH tables. The Pydantic AI agent reads selected pages of lab narratives, validation reports, and review reports. Its structured output identifies the affected sample, the analyte or method where applicable, the proposed sample type or qualifier, the reason, any method correction, and an evidence ID. The app resolves that ID to the document and page and flags a reference that cannot be matched to the batch.

## Data use and rules

The app matches lab and validation records by batch, sample, analyte, and method as applicable. It uses the lab’s printed definitions for detected and quantified. If the lab gives no definitions, it uses the validation report’s definitions, then the guideline the validator names. The app cites the page used. It keeps the lab and validation qualifiers separately. `final_qualifier` is the validator’s qualifier when present and the lab’s otherwise. Review recommendations remain labeled as recommendations.

The app standardizes analytes using its own reviewed, source-backed mappings. It uses checked CAS numbers where applicable and internal identifiers for group parameters. It records whether a result was measured, detected, quantified, or exceeded the applicable screening level. An answer is unknown when it depends on a missing limit, threshold, or coverage record.

## Saved records and searchable text

Neon Postgres stores batches, linked result rows, source references, and review decisions. A reviewer can reopen a batch after a restart with its status, results, sources, and saved decisions. Researchers use pgvector to search the stored standard analyte names and aliases by meaning.

## Human review

The reviewer confirms or corrects flagged items such as a trip blank label, a proposed term mapping, or a method correction. For the C22A016 TOC example, the source panel shows the lab value, the method correction, and the validator’s qualifier with separate page references. Reviewers can open the original public PDF at each cited page.

## Failure case

If the model times out while reading the report prose, the app shows the error and keeps the parsed numbers and their source links available in the draft. The batch awaits review before its draft rows can enter the approved export.

## Three acceptance criteria

1. Given the three public C22A016 reports, when the batch is prepared, then the draft shows source-linked results and validation flags, including the three trip blanks and the validator’s `J` on both TOC results.
2. Given an approved C22A016 batch, when the app restarts and the user reopens and exports it, then the saved results and review decisions are available and the CSV contains the approved rows with their source links.
3. Given a C22A016 draft with parsed numbers, when the validation model times out, then the app shows the timeout, the draft and source links can be reopened, and its draft rows are excluded from the approved export.

## Outside version one

The remaining Zone I1 reports, other zones, other monitoring phases, separate export formats, maps, and exposure calculations are later work.

## Open questions

- Who may approve a batch?
- Which screening-level source governs each exceedance?
- Who signs off on new term mappings?
- How does the deployed app get the PDF text? I propose a one-time load of page text into Neon, with public PDF links for viewing.

## Next investigation

I’ll run the agent on the C22A016 lab narrative and validation pages and compare the extracted trip blanks, TOC qualifiers, and method correction with a manual reading. I’ll record missed facts, incorrect facts, and incorrect page links. Any field the agent handles unreliably will need explicit review before it can be used in an approved batch.
