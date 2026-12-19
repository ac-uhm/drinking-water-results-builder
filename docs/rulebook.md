# Rulebook

How the app builds the results dataset from the Zone I1 lab, validation and review reports: which rows count as sample results, how qualifiers, non-detects and screening levels are recorded, and when a reviewer has to decide.

Each rule names the documents and pages behind it. `app/rules.py` implements them, and each rule has tests named after it (`test_r04_…`). The app's rulebook page reads this file.

- **Version:** v3.1, 2026-12-12 (v3 2026-12-09; v2 2026-12-08; v1 was sent for review on 2026-12-06).
- **Reviewer:** ETC. **Maintainer:** APC. 
- **Status:** `approved`; `provisional` (maintainer approved, awaiting the reviewer); `proposed` (not yet approved).
- **Decision IDs** (D-0xx) refer to the maintainer's review log.

Pages are PDF page numbers. Document IDs are from the archive catalog.

---

## R1: Zone comes from the sample ID (approved, D-001)

Zone is read from the sample ID. When a revised report states that an ID was changed, the new ID is used and the original is kept in `renamed_from`.
**Assumption:** a stated rename is a correction, not itself a typo. If a narrative disagrees with its own results pages, see R16.
Evidence: DOC-0040 p. 3; DOC-0046 p. 3. Approved by ETC (2026-12-07) and APC (2026-12-08).

## R2: Copies of a batch are compared (approved, D-057)

When a batch has more than one copy (package levels, revisions, duplicate uploads), the results pages of every copy are compared row by row on the lab sample ID. If they match, any one copy is read. If they differ, the batch gets a review item showing both pages, and it can't be approved until the reviewer picks the copy.
Evidence: DOC-0021 p. 3 and DOC-0022 p. 5 (same revision, different zones for six samples). Approved by APC (2026-12-08) and ETC (2026-12-09).

## R3: QC rows are not sample results (approved, D-003)

Method blanks, LCS/LCSD, matrix spikes and surrogates are never reported as sample results.
Evidence: DOC-0003 pp. 29–30. Approved by ETC and APC.

## R4: Sample type, sampling condition, and counting homes (approved, D-058)

`sample_type` is normal, field duplicate or trip blank. `sampling_condition` is 24-hour post-flush or 72-hour stagnation. All are kept in the data. Homes are counted by distinct location, so duplicates, 72-hour samples and repeat visits never add a home, and trip blanks are never counted. 24-hour and 72-hour results are not averaged together.
Evidence: DOC-0134 p. 8; DOC-0146 p. 2; DOC-0005 p. 1. Approved by APC (2026-12-08) and ETC (2026-12-09).

## R5: One row per sample × analyte × method (approved, D-006)

An analyte measured by two methods keeps two rows. They are never merged or averaged.

## R6: Lab and validator qualifiers side by side (approved, D-007)

Both are kept. The final qualifier is the validator's when there is one, otherwise the lab's.
**J+ and J− (approved, D-064):** kept as printed, counted as J, and set a `bias` column (high, low or none). Evidence: DOC-0093 p. 15; DOC-0130 p. 2.
**Marks on the lab page (approved, D-066):** a validator's hand-written qualifier on the lab's results page is a validator qualifier. Example: the U written beside each non-detect's MRL in DOH checklist 981053. Evidence: DOC-0127 pp. 6–8.

## R7: Review recommendations stay recommendations (approved, D-008)

They change the final qualifier only when a reviewer accepts them, with the reviewer's name and date.

## R8: Detected and quantified follow printed definitions (approved, D-010)

The lab's printed definitions; if none, the validation report's; then the guideline the validator names. The page used is cited.
**Rejected results (approved, D-065):** a result qualified R is kept with its reason but left out of detected, quantified and exceedance counts and out of the default export. Dictionary wording: "The data are unusable. The sample results are rejected due to serious deficiencies in meeting QC criteria. The analyte may or may not be present in the sample." No final R appears in the I1 reports. Evidence: DOC-0093 pp. 7, 10.

## R9: Non-detects are stored the same way (approved, D-011)

Value blank, qualifier U, the limit kept, and the printed text in its own column. When a validator raises a result to the MRL and calls it U, the value is blank, the limit is the MRL, and the lab's printed value stays in the lab columns.
Evidence: DOC-0032 p. 7; DOC-0025 p. 7; DOC-0129 p. 2.

## R10: Calculated totals are marked as calculated (approved, D-012)

Totals such as TTHM, total xylenes and total TPH are flagged as calculated and linked to their parts.
Evidence: DOC-0003 p. 71.

## R11: Exceedance is shown against every applicable screening level (provisional, D-069, D-071)

The app keeps a dated table of screening levels. Each row holds its value, unit, basis (MCL, EAL, ISP or DOH project screening level), the dates it was in force, and its document and page. Each result is compared with every level printed for it in the source documents, kept as printed with its page, and with every row of the table for that analyte, whatever its dates or basis. Each comparison is stored, with whether the result is above that level. `exceeds_any_level` is yes when the result is above any of them. A non-detect is never an exceedance; its limit is R15's concern. A printed level that matches no table row is a review item.
Evidence: DOC-0133 p. 24; DOC-0134 pp. 26, 29; DOC-0146 pp. 3–5; DOC-0147. Proposed by ETC in round 2 instead of choosing one date; adopted by APC (2026-12-09). Awaiting ETC's answer on the explanation requested and on the non-detect clause, which APC added.

## R12: "Stage" has three meanings (approved, D-015)

`flushing_stage` (2 = water mains after system flushing; 4 = homes and buildings after flushing), `validation_stage` (EPA Stage 2A or Stage 4) and `lab_package_level` (Level 2, 3 or 4) are separate columns. "Stage 2A" in DOH checklists is a validation stage.
Evidence: DOC-0002 p. 5; DOC-0004 p. 2; DOC-0128 p. 1; DOC-0066 p. 7. Approved by APC; ETC abstained.

## R13: Samples without a location stay in the data (approved, D-060)

`location_status` is one of: `located`, `approximate_intersection` (DOH; placed manually), `not_applicable_trip_blank`, `not_in_navy_results_table`, `conflicting_sources` (review item), or `other` (note required; review item). Samples without a usable point stay in the table and exports but not on the map. New reasons are added after review.
Evidence: DOC-0005 p. 3; DOC-0077 p. 3. Approved by APC (2026-12-08) and ETC (2026-12-09).

## R14: Method used comes from the package's own statement (approved, D-061)

`method_actual` differs from `method_as_printed` only when that same package's narrative, or the batch's validation report, says so. The change covers only the analyses named, cites the page, and never carries over to another package or lab. An instrument floor in that statement becomes the MRL for those analyses.
Evidence: DOC-0041 p. 2; DOC-0092 p. 1. Approved by APC (2026-12-08) and ETC (2026-12-09).

## R15: Flag a limit above the screening level (approved, D-062)

A result is flagged when its MDL, or the limit a non-detect is reported at, is above a screening level. As with R11, the flag is kept for each level compared, and `limit_above_any_level` is yes when any is set. It is a flag, not a review item. The flag's message explains that the method could not detect every sample above the level; its exact wording awaits the reviewer.
Evidence: DOC-0070 p. 1; DOC-0134 p. 29. From ETC's answer to question Q5.

## R16: Disagreements between sources are review items (approved, D-027)

When two sources disagree about the same result, the app never picks one silently. It opens a review item showing both pages.
This includes a review report naming an exception its validation report doesn't (D-067): for 810-12264-1 hexachlorobenzene, DOC-0070 pp. 1, 3 against DOC-0101 p. 2.
Evidence: DOC-0126 p. 2; DOC-0128 p. 1. From ETC's answer to question Q8; adopted by APC (2026-12-08).

---

## How answers work

- **Matches the report:** what is shown agrees with the page. A note is optional.
- **Fix the value:** something is wrong, and you give the right value. It needs the corrected value and a note.
- **Can't tell:** the page doesn't settle it, so approval waits. It needs a note saying what you would need to decide. The item takes no new answer until the maintainer adds context; then the reviewer answers again.
- **Changing an answer:** every answer is kept and the latest one counts, so you can change an answer until the batch is approved.
- **Who answers:** only a reviewer answers. The maintainer adds context to a Can't tell item but never answers.
- **Practice reviewer:** answers only on a practice copy. Nothing from it reaches the Dataset.
- **Approval:** a batch can be approved once every item is answered and no latest answer is Can't tell.
- **After approval:** answers lock.

## Open with the reviewer

- **Approvals that rest on "Correct":** ETC answered "Correct" on R2, R4, R14 and R15, on J+ and J− (R6) and on rejected results (R8). It is read as approval, as in round 1, and ETC has been asked to confirm that reading (D-056). If it changes, those rules go back to provisional. *Affects R2, R4, R6, R8, R14 and R15.*
- **R15 message wording:** two drafts sent; the reviewer picks. *Affects R15.*
- **Default where DOH's table and the marked lab page disagree:** the reviewer asked for "the most restrictive qualifier"; what that means for 011822-48-04 C8–C44 (U in DOC-0126 p. 2, 38 J on DOC-0128 p. 5) is asked. Until then each case is an R16 review item. *Affects R6 and R16.*
- **Automated review's proposed qualifier:** whether to keep it in its own column and log results where it was replaced by a milder one (R to UJ, DOC-0066 p. 7). *Affects R6.*
- **Transcription checks per batch:** a fixed number with escalation, replacing one per results page; the number is asked.

## Planned, not in the pilot

- **QC results linked to sample results** (from R3).
- **Grouping similar review recommendations** for one decision (from R7).
- **Checking calculated totals** against their parts (from R10).

## Changes

| Version | Date       | Change                                                                                                                                                                                               |
| ------- | ---------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| v1      | 2026-12-06 | R1–R13 sent to the reviewer                                                                                                                                                                         |
| v2      | 2026-12-08 | After round 1: R2, R4, R11 and R13 revised; R1 and R9 clarified; R14 and R16 added; R15 proposed                                                                                                     |
| v3      | 2026-12-09 | After round 2: R2, R4, R13, R14 and R15 approved; R6 gains J+/J− and validator marks on lab pages; R8 gains rejected results; R11 rewritten to compare every level (provisional); R16 example added |
| v3.1    | 2026-12-12 | Wording only: initials for people; the "Correct" question moved to Open with the reviewer; How answers work and which rules each open question affects added; no rule changed                        |
