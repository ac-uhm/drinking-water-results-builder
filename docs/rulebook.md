# Rulebook

The rules the results builder follows when it turns Zone I1 reports into rows. Each rule names the documents and pages behind it. `app/rules.py` implements them, and each rule has tests named after it (`test_r04_…`).

- **Version:** v2, 2026-12-08 (v1 was sent for review on 2026-12-06).
- **Reviewer:** E. Clarke. **Maintainer:** A. Ceria.
- **Status:** `approved`; `provisional` (maintainer approved, awaiting the reviewer); `proposed` (not yet approved).
- **Decision IDs** (D-0xx) refer to the maintainer's review log.

Pages are PDF page numbers. Document IDs are from the archive catalog.

---

## R1: Zone comes from the sample ID (approved, D-001)
Zone is read from the sample ID. When a revised report states that an ID was changed, the new ID is used and the original is kept in `renamed_from`.
**Assumption:** a stated rename is a correction, not itself a typo. If a narrative disagrees with its own results pages, see R16.
Evidence: DOC-0040 p. 3; DOC-0046 p. 3. Approved by E. Clarke (2026-12-07) and A. Ceria (2026-12-08).

## R2: Copies of a batch are compared (provisional, D-002)
When a batch has more than one copy (package levels, revisions, duplicate uploads), the results pages of every copy are compared row by row on the lab sample ID. If they match, any one copy is read. If they differ, the batch gets a review item showing both pages, and it can't be approved until the reviewer picks the copy.
Evidence: DOC-0021 p. 3 and DOC-0022 p. 5 (same revision, different zones for six samples). Approved by A. Ceria (2026-12-08); awaiting E. Clarke.

## R3: QC rows are not sample results (approved, D-003)
Method blanks, LCS/LCSD, matrix spikes and surrogates are never reported as sample results.
Evidence: DOC-0003 pp. 29–30. Approved by E. Clarke and A. Ceria.

## R4: Sample type, sampling condition, and counting homes (provisional, D-005)
`sample_type` is normal, field duplicate or trip blank. `sampling_condition` is 24-hour post-flush or 72-hour stagnation. All are kept in the data. Homes are counted by distinct location, so duplicates, 72-hour samples and repeat visits never add a home, and trip blanks are never counted. 24-hour and 72-hour results are not averaged together.
Evidence: DOC-0134 p. 8; DOC-0146 p. 2; DOC-0005 p. 1. Approved by A. Ceria (2026-12-08); awaiting E. Clarke.

## R5: One row per sample × analyte × method (approved, D-006)
An analyte measured by two methods keeps two rows. They are never merged or averaged.

## R6: Lab and validator qualifiers side by side (approved, D-007)
Both are kept. The final qualifier is the validator's when there is one, otherwise the lab's.
*Provisional addition (D-030; approved by A. Ceria 2026-12-08, awaiting E. Clarke):* J+ and J− are kept as printed, count as J, and set a `bias` column (high or low). Evidence: DOC-0093 p. 15; DOC-0130 p. 2.

## R7: Review recommendations stay recommendations (approved, D-008)
They change the final qualifier only when a reviewer accepts them, with the reviewer's name and date.

## R8: Detected and quantified follow printed definitions (approved, D-010)
The lab's printed definitions; if none, the validation report's; then the guideline the validator names. The page used is cited.

## R9: Non-detects are stored the same way (approved, D-011)
Value blank, qualifier U, the limit kept, and the printed text in its own column. When a validator raises a result to the MRL and calls it U, the value is blank, the limit is the MRL, and the lab's printed value stays in the lab columns.
Evidence: DOC-0032 p. 7; DOC-0025 p. 7; DOC-0129 p. 2.

## R10: Calculated totals are marked as calculated (approved, D-012)
Totals such as TTHM, total xylenes and total TPH are flagged as calculated and linked to their parts.
Evidence: DOC-0003 p. 71.

## R11: Exceedance uses a dated screening-level table (provisional, D-014)
Exceedance is checked against a table of screening levels. Each row holds its value, unit, basis (MCL, EAL, ISP or DOH project screening level), the dates it was in force, and its document and page. Levels printed in reports are kept as printed and compared with the table; a mismatch is a review item.
Evidence: DOC-0133 p. 24; DOC-0134 pp. 26, 29; DOC-0146 pp. 3–5; DOC-0147. Approved by A. Ceria (2026-12-08). Awaiting E. Clarke on which date governs: collection date or the zone's decision date.

## R12: "Stage" has three meanings (approved, D-015)
`flushing_stage` (2 = water mains after system flushing; 4 = homes and buildings after flushing), `validation_stage` (EPA Stage 2A or Stage 4) and `lab_package_level` (Level 2, 3 or 4) are separate columns. "Stage 2A" in DOH checklists is a validation stage.
Evidence: DOC-0002 p. 5; DOC-0004 p. 2; DOC-0128 p. 1; DOC-0066 p. 7. Approved by A. Ceria; E. Clarke abstained.

## R13: Samples without a location stay in the data (provisional, D-016)
`location_status` is one of: `located`, `approximate_intersection` (DOH; placed by hand), `not_applicable_trip_blank`, `not_in_navy_results_table`, `conflicting_sources` (review item), or `other` (note required; review item). Samples without a usable point stay in the table and exports but not on the map. New reasons are added after review.
Evidence: DOC-0005 p. 3; DOC-0077 p. 3. Approved by A. Ceria (2026-12-08); awaiting E. Clarke.

## R14: Method used comes from the package's own statement (provisional, D-029)
`method_actual` differs from `method_as_printed` only when that same package's narrative, or the batch's validation report, says so. The change covers only the analyses named, cites the page, and never carries over to another package or lab. An instrument floor in that statement becomes the MRL for those analyses.
Evidence: DOC-0041 p. 2; DOC-0092 p. 1. Approved by A. Ceria (2026-12-08); awaiting E. Clarke.

## R15: Flag a limit above the screening level (proposed, D-021)
A result is flagged when its MDL, or the limit a non-detect is reported at, is above the level in force (R11).
Evidence: DOC-0070 p. 1; DOC-0134 p. 29.

## R16: Disagreements between sources are review items (approved, D-027)
When two sources disagree about the same result, the app never picks one silently. It opens a review item showing both pages.
Evidence: DOC-0126 p. 2; DOC-0128 p. 1. From E. Clarke's answer to question Q8; adopted by A. Ceria (2026-12-08).

---

## Planned, not in the pilot
- **QC results linked to sample results** (from R3).
- **Grouping similar review recommendations** for one decision (from R7).
- **Checking calculated totals** against their parts (from R10).

## Changes
| Version | Date | Change |
|---|---|---|
| v1 | 2026-12-06 | R1–R13 sent to the reviewer |
| v2 | 2026-12-08 | After round 1: R2, R4, R11 and R13 revised; R1 and R9 clarified; R14 and R16 added; R15 proposed |
