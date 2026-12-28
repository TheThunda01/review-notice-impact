# Preparing a local comparison

Keep the originals read-only. Work in a private directory outside version control. Use UTF-8 CSV, comma separators, one header, normal CSV quoting and the exact column names below. A leading UTF-8 byte order mark is accepted. Key values are case-sensitive after outer spaces are removed. For identifiers such as `001`, import columns as text.

```text
review-input/
  earlier.csv
  later.csv
  manifest.json
  crosswalk.csv
  extractions.csv
  decisions.csv
```

## Report crosswalk

One row per report. Multiple reports can refer to a single study. The `study_id` column is optional. Supply the `doi` and `pmid` columns even if a particular value is blank. Use identifiers for the original publication. Do not put notice identifiers here.

```csv
report_id,study_id,doi,pmid
R01,S1,https://doi.org/10.99999/demo.a,101
R02,S1,10.99999/demo.b,102
```

Duplicate report IDs fail validation. Shared normalized DOIs or PMIDs across reports are counted before matching and retained for review. A report may have neither identifier. At least one report is required.

## Generic indices

For `index_format` equal to `generic`, save `extractions.csv` with one extraction ID per report and field combination.

```csv
extraction_id,report_id,field
E1,R01,Setting
E2,R01,Sample size
```

Use stable field names. Distinguish outcomes, arms or time points in the field key when necessary. Save `decisions.csv` with one row per distinct decision. A field can have several decisions. Supply a short controlled disposition, keeping any free-text justification separate.

```csv
decision_id,extraction_id,disposition
D1,E1,Retain
D2,E2,Defer
D3,E2,Check again
```

Headers alone are valid for either local index when there are no records. A report without an extraction or a field without a decision can still appear. Blank or duplicate keys, repeated report-field pairs, blank dispositions and unresolved foreign keys halt the run before the notice join. The first error gives the offending record position. Correct a working copy and validate again.

## EvidenceTrail

The [reviewer workflow](https://github.com/TheThunda01/evidencetrail/blob/main/docs/reviewer-workflow.md) compares two tables. Keep the first reviewer and the comparison session consistent. This reader was checked against the [December 2026 version](https://github.com/TheThunda01/evidencetrail/tree/2623816e73f5b21c1252ce08beab197b4a1c99b4).

1. From the first reviewer's table, keep only `record_id,report_id,field` as `extractions.csv`. Use the canonical header names if the interface mapped other names.
2. In the comparison, record a decision, then use **Download decision CSV**. Store the original privately. Save the columns `report_id,field,left_record_id,choice,status` as `decisions.csv`. Keep a separate copy of the decision JSON for the original provenance. Check that its first-input hash matches the table you used.
3. Make `crosswalk.csv` using the report IDs and original-paper identifiers from your own reference manager or study roster. Supply the two notice files. Choose `--index-format evidencetrail` when creating the manifest.
4. Validate all keys. The left record ID, report ID and field must resolve to the same extraction. Resolve unmatched or right-only decisions in a separate, documented crosswalk before using the generic format. Never invent a left record ID.

The [example](../examples/evidencetrail/) corresponds to `DEMO-01` from EvidenceTrail's omission example with a deferred decision on `Setting`. To repeat the export, load the omission example in both reviewer panels, compare, select **Defer** for Setting, enter synthetic reviewer and reason values, record and download.

The decision key is `ET-` followed by the SHA-256 digest of the compact UTF-8 JSON array `[report_id,field,left_record_id]`. Each key is unique within one export. A changed choice retains that key and changes the trace. The supported choices are `Use first reviewer`, `Use second reviewer` and `Enter a different value` with status `Decision recorded`, or `Defer` with status `Deferred`. Only the choice becomes the prior disposition. Use generic IDs for versioned histories of the same decision.

Extra named columns are permitted in local tables. Python must parse CSV quoting and record widths across the entire row. The index selects the columns above and discards the others. Free-text answers, reviewer names and explanations in other columns do not enter the comparison, hashes or outputs. Prefer metadata-only files so the process never encounters their contents. Keep answers and personal details out of the selected columns. Cells in the index are limited to 4,096 characters and cannot contain a null byte.

## Source files and dates

Save two full [Crossref Retraction Watch CSV exports](https://www.crossref.org/documentation/retrieve-metadata/retraction-watch/) as `earlier.csv` and `later.csv`. Preserve the bytes. Record the corresponding source versions, dates and independent hashes. File modification times and dates printed in notices cannot establish when the source released an export.

The reader expects these 20 distinct column names in any order. It also accepts the additional unnamed, empty final column used in the December 2026 files. Every data row must match the header width, with an empty final value if the trailer is present.

```text
Record ID,Title,Subject,Institution,Journal,Publisher,Country,Author,URLS,ArticleType,RetractionDate,RetractionDOI,RetractionPubMedID,OriginalPaperDate,OriginalPaperDOI,OriginalPaperPubMedID,RetractionNature,Reason,Paywalled,Notes
```

The reader rejects a header-only export, blank or repeated Record IDs, unsupported notice types, invalid original identifiers, null bytes and malformed notice dates. Supported types are `Retraction`, `Correction`, `Expression of concern` and `Reinstatement`. The stated notice date may be blank, `YYYY-MM-DD` or month/day/year with optional 24-hour time to the minute or second. The program retains the day without any time-zone adjustment. `OriginalPaperDate` remains source text.

## Pin and validate

With the two files saved locally, print a candidate manifest. The dates below illustrate the [public comparison](../studies/notice-dates/). Substitute the actual export dates for your pair.

```sh
python -m notice_impact manifest /path/to/review-input --earlier-date 2026-12-23 --later-date 2026-12-24 --index-format generic
```

Add `--synthetic` when using invented notice files. The command writes JSON to standard output and leaves the files untouched. Review the candidate against trusted source metadata, then save a new `manifest.json` beside the files. [Example manifest](../examples/demo/manifest.json)

- Version 1 requires `format_version`, `index_format`, `synthetic` and `snapshots`. The two entries `earlier` and `later` each require an ISO `source_date`, positive integer `rows` excluding the header and a lowercase 64-character `sha256` over all file bytes.
- Dates must be valid and strictly increasing. The program can check their syntax and order. The person preparing the manifest must confirm the dates and completeness independently. Recomputing a hash from an incorrect download would preserve the same error.
- Review row counts, missing identifiers, shared identifier counts and unlinked index counts before comparing. A truncated source with a regenerated manifest may look like many disappearances. Investigate surprising changes before taking action.

```sh
python -m notice_impact validate /path/to/review-input
python -m notice_impact compare /path/to/review-input --output /path/to/new-comparison
python -m notice_impact render /path/to/new-comparison
```

A successful command exits with 0. A validation, permission, usage or output error exits with 2. If a pinned notice file is absent, `validate` and `compare` return 3. The latter saves a register explicitly marked unavailable and no inferred changes. Rendering this report is allowed. A checksum or schema failure stops comparison. Keep old runs and use a fresh output directory.

[How to interpret a run](interpretation.md) · [Project overview](../README.md)
