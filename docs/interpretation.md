# Reading a comparison

## Start with the source and the register

Check `summary.json` for `status` and the two source dates. If a source is unavailable, restore both pinned files and rerun in a fresh directory. Notice, linkage, task and review totals are null in this state. An empty worklist alone cannot establish that no notices changed.

Open `reports.csv` to see every report, including reports without tasks. Each row contains the report and optional study ID, identifier availability, a single display status, counts for each link type and counts by change. When multiple link types apply, a conflict takes precedence over ambiguity, which takes precedence over a confirmed match. The individual counts remain available.

| Status | How to interpret it |
|---|---|
| `source_unavailable` | At least one snapshot is missing. Notice counts are blank. |
| `missing_id` | Neither usable original-paper identifier is available locally. |
| `no_matching_notice` | A local identifier is present. Neither snapshot yielded a candidate. Coverage and linkage can be incomplete. |
| `conflict` | Supplied identifiers disagree or the candidate reports changed between versions. Confirm the publication manually. |
| `ambiguous` | An identifier links to several possible reports. Resolve them before assigning fields. |
| `matched` | At least one notice matched and no candidate conflict or ambiguity took precedence. Check the trace details. |

## Follow a notice

`events.csv` contains one row per distinct Retraction Watch Record ID across the two snapshots. The change label, first observed date, linkage status, basis of the match and number of candidate reports come first after the ID. The earlier and later groups each contain notice type, notice day, original publication date text, normalized original DOI and PMID, notice DOI and PMID as supplied after trimming, and the record digest. A missing side remains blank.

- `new` appears only in the later file. `disappeared` appears only in the earlier file. A disappearance could reflect a metadata change. It remains unresolved.
- `changed` shares the same Record ID but at least one of the 20 source values differs. `unchanged` shares the same ID and all 20 parsed values. A change in notes alone qualifies. Reordered records or columns, quoting and outer line endings alone do not. Whitespace inside a cell can matter.
- The row digest covers the compact UTF-8 JSON array of all parsed values in the [documented order](inputs.md#source-files-and-dates), excluding the optional empty terminal column. The source hashes still distinguish different file bytes. Compare the original rows to inspect edits outside the fields displayed in the event history.
- `first_observed` is the earlier source date if a row was already present, otherwise the later date. It makes no claim about the first time the database recorded the notice. The stated notice day comes from `RetractionDate`. Each notice keeps its own identity, including a later reinstatement.

## How identifiers are compared

1. Use `OriginalPaperDOI` and `OriginalPaperPubMedID`. Preserve the notice's own identifiers for lookup only. Study ID, author and title never supply a match.
2. Trim outer spaces. For DOIs, remove a leading `doi:` or an HTTP(S) resolver prefix at `doi.org` or `dx.doi.org` and lowercase the value. Require `10.`, four to nine ASCII digits, a slash and a nonempty suffix with no internal whitespace or control characters. Keep suffix punctuation, percent escapes and trailing periods. An invalid DOI requires review of the input. Never guess its intended spelling.
3. Blank or `unavailable` means missing for both identifiers. A PMID consists of ASCII digits. Remove leading zeros and treat all zeros as missing. No remote resolution occurs.
4. Take the union of reports found by each available original identifier. No source IDs gives `missing_original_id`. Source IDs with no candidate give `no_local_match`. A contradiction with a candidate's other nonblank identifier gives a conflict, even for a single candidate.
5. Compare candidates across editions. If either edition maps to a local report, a change in the set of candidates or a disagreement between nonblank original identifiers requires review. A shared ID with no contradiction can still be ambiguous. One consistent report is a match. The `basis` column describes the identifier hits in either edition. Hits on both keys may point to different reports.

## Trace counts and human actions

`traces.csv` holds all matched or candidate links. Each unique report match produces a row per prior decision, one row for each field without a decision, or one report row if there are no extractions. An unresolved link produces a single identifier row per candidate. No field or decision is inferred for candidates. The worklist and register can count the same notice against several reports.

Each trace carries the response key, action, linkage, basis, change, Record ID, both notice types, notice date, first observed date, notice identifiers, report and study IDs, trace level, extraction ID, field, decision ID and prior disposition. The notice date and notice identifiers come from the later edition where available and otherwise from the earlier one.

| Action | What to do |
|---|---|
| `resolve_identifiers` | Confirm the report against the primary publication and correct a copy of the crosswalk if warranted. This action takes priority even for unchanged or disappeared candidates. |
| `resolve_disappearance` | Check the source and publisher record. An absent notice cannot establish a reversal. |
| `check_notice` | Read the notice, the affected source and any later updates. Determine which estimates or judgments, if any, require reconsideration under the review protocol. |
| `reference_only` | An unchanged, uniquely matched notice remains in the trace file. Check these rows when establishing a baseline for a new review. |

`worklist.csv` excludes only `reference_only` rows. `worklist.html` groups the same tasks by action and offers seven local downloads. Use the keyboard to follow section links and expand the full response key. Input text is escaped and no notice URL is opened automatically.

`responses.csv` has one row per task, prefilled only with `trace_id`. Make a working copy. Enter `source_url`, `reviewer`, `date`, `disposition` and `reason` in the copy. Use ISO dates, use an approved reviewer identifier and document how the decision follows the protocol. Any change to the review belongs in its own versioned decision history. The tool never writes a response back to the source.

`summary.json` reports notice counts by change and linkage, report counts by display status and trace counts by action. Its review totals count active rows, distinct notice IDs, distinct reports including candidates, distinct assigned extraction IDs and distinct assigned decision IDs. Multiple tasks can touch one decision. Candidate-only rows contribute no assigned fields or decisions. Notice counts, article counts and study counts measure different things.

## Verify a handoff

`provenance.json` records the program version, pin specifications, synthetic flag, index format, missing sources, diagnostics, normalized metadata hashes and the SHA-256 hashes of the five CSVs and summary JSON. CSV row counts exclude headers. Each local hash covers only selected, normalized metadata ordered by stable ID. It cannot attest to ignored columns in the original review.

The full trace key is a SHA-256 digest over a version tag, earlier and later record digests, link properties and candidate set, local report metadata, extraction and decision IDs, trace level, disposition and field. Reordering inputs preserves keys. A changed disposition or publication identity can change the key. Use the complete key with its run provenance. A short prefix is for display only.

Rendering verifies the six comparison files, their CSV headers and row counts, response alignment and task totals before creating a new HTML file. The HTML is a derived view and is outside that manifest. Checksums can reveal accidental changes. They cannot establish who created a bundle if its manifest was replaced.

CSV output is UTF-8 with a byte order mark and quoted fields. Text beginning with a spreadsheet formula indicator (`=`, `+`, `-` or `@`, including after spaces or a byte order mark), a leading tab or line break, or an apostrophe receives one extra initial apostrophe. HTML displays the underlying text. Import identifiers as text, avoid enabling spreadsheet content and retain the source files for exact values.

[Input guide](inputs.md) · [Synthetic register](../examples/expected-demo/reports.csv) · [Project overview](../README.md)
