# Review Notice Impact

**Which decisions should a team revisit when a publication notice changes?** This offline Python tool compares two saved Crossref Retraction Watch files and traces each relevant notice to a local report, extracted field and prior decision. A reviewer decides what the notice means. The original decisions stay intact.

[Run the demo](#try-it-offline) · [Prepare your files](docs/inputs.md) · [Read the worklist](docs/interpretation.md) · [Reproduce the public study](studies/notice-dates/)

## Why use two snapshots?

Between the [23 and 24 December 2026 snapshots](studies/notice-dates/), **54 records appeared, and all 54 carried notice dates earlier than 23 December**. The oldest was dated June 2016. Filtering only for a publication date of 24 December would have missed all 54 additions. This describes one pair of database exports. It cannot measure the rate of retractions or how long any notice took to enter the database.

## Try it offline

Use Python 3.11 or newer from the repository root. The three commands use only the standard library. Choose an unused output directory on each run.

```sh
python -m notice_impact validate examples/demo
python -m notice_impact compare examples/demo --output local-runs/demo
python -m notice_impact render local-runs/demo
```

Open `local-runs/demo/worklist.html` in a browser. No server, registration, API key or network connection is needed. The [synthetic files](examples/demo/) include a changed correction, an unresolved disappearance and a reinstatement.

| What to check | Expected result |
|---|---|
| Notice records across both files | 14 distinct records. 9 new, 1 changed, 3 unchanged, 1 disappeared |
| All traces | 18, including 3 unchanged matches kept for reference |
| Review tasks | 15. Resolve 5 identifier questions, investigate 1 disappearance and check 9 notice traces |
| Distinct local items on the worklist | 9 reports including candidates, 5 extractions, 5 prior decisions |

For example, notice `100` has a metadata change. Report `R01` has two fields and three saved decisions. The worklist contains one row for each of those three decisions. Report `R02` belongs to the same study but receives no task from that notice. For `107` the DOI and PMID point to different reports. The two candidates appear without any assigned fields or decisions.

### From an EvidenceTrail decision

```sh
python -m notice_impact validate examples/evidencetrail
python -m notice_impact compare examples/evidencetrail --output local-runs/evidencetrail
python -m notice_impact render local-runs/evidencetrail
```

One fictional correction yields two tasks. The first preserves the prior decision to defer the **Setting** field. The **Year** field has no prior decision. The [input guide](docs/inputs.md#evidencetrail) shows how to use the first reviewer's index and the decision export without carrying answers, reviewer identities or rationale into the worklist.

![Synthetic worklist showing two tasks for one report. The first card links correction 502 to the Setting field, extraction A1 and the prior choice Defer.](docs/worklist.png)

## How a notice becomes a task

```mermaid
flowchart TD
  A["Two saved notice files and a dated manifest"] --> B["Validate bytes, rows, schema and dates"]
  B --> C["Compare each notice by Record ID"]
  D["Report identifiers, extraction index and decision index"] --> E["Check local keys and keep only metadata"]
  C --> F["Match original-paper DOI and PMID"]
  E --> F
  F --> G["Unresolved identifiers → candidates only"]
  F --> H["Unique match → report, field and decision traces"]
  F --> I["No match or missing ID → retain status"]
  G --> J["Local register, worklist and blank response form"]
  H --> J
  I --> J
  J --> K["Reviewer reads the source and records a separate response"]
```

The program validates both sources and the three local indices before linking them. It uses original-paper identifiers, never title similarity or a notice's own DOI. Conflicts stop at the candidate reports. Unchanged confirmed matches stay in the audit trail. A missing source suspends the comparison. [Details and output definitions](docs/interpretation.md)

## Where this fits

In a [2025 study](https://pubmed.ncbi.nlm.nih.gov/40163084/), retraction followed review publication in 37 of the 50 systematic reviews analyzed. Those reviews had been selected because they included retracted work. This fraction cannot estimate prevalence across all reviews.

[Zotero](https://www.zotero.org/blog/retracted-item-notifications/) flags retracted library items. [Retraction Radar](https://github.com/HelenoPaiva/Retraction-Radar/blob/main/README.md) checks cited references. [Cochrane](https://www.cochrane.org/about-us/news/cochrane-strengthens-systems-manage-retracted-publications-its-published-reviews) links retracted publications to reviews and guides an editorial assessment. [EvidenceTrail](https://github.com/TheThunda01/evidencetrail) records extraction comparisons and decisions. This tool connects a change between saved notice files to the exact rows a team already maintains.

**Maintenance decision.** Keep a small standalone command while the generic CSV and EvidenceTrail examples remain independently usable. Both routes have frozen outputs and share the same comparison code. A team can run the generic route without EvidenceTrail. Future changes to an export format can be isolated to the corresponding reader. Reconsider a separate project if only one route remains in use.

## Check the results

```sh
python -S -m unittest discover -s tests -v
```

Tests compare all eight files for each example byte for byte with [generic](examples/expected-demo/) and [EvidenceTrail](examples/expected-evidencetrail/) reference outputs. The command tests reject attempted Python socket, HTTP and process operations. The [public study](studies/notice-dates/) has a separate SQLite check that requires the two original CSVs. The test suite checks its aggregate arithmetic without downloading those files.

## Limits and privacy

- [Crossref](https://www.crossref.org/documentation/retrieve-metadata/retraction-watch/) describes less complete coverage of corrections and expressions of concern. A missing match leaves uncertainty. A changed note can prompt a check even when no result changed.
- One notice can generate several tasks. A correction may affect only a single estimate. A reinstatement is a separate event. No study is automatically excluded, cleared or declared invalid.
- Store real inputs and outputs outside the checkout in restricted local storage. The worklist, response keys and hashes may reveal sensitive relationships. Use fictional records for support requests. [Handling guidance](SECURITY.md)
