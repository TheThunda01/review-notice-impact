# New to the file, earlier on the calendar

**All 54 notice records added between two adjacent Crossref Retraction Watch snapshots had stated publication dates before the earlier snapshot.** A filter for notices dated 24 December 2026 would have missed every addition in this pair.

[Aggregate data](summary.json) · [Independent SQLite check](verify.py) · [23 December source](https://gitlab.com/crossref/retraction-watch-data/-/tree/067a3c4832d22af35b7700c5eea60499e6df102d) · [24 December source](https://gitlab.com/crossref/retraction-watch-data/-/tree/fd02de51641b7a45082217e496bbc7122b53c9c9)

## What changed?

The 23 December file contained 74,926 distinct Record IDs. The 24 December file contained 74,980. For the 74,926 shared IDs, every parsed field was unchanged. There were 54 additions, zero edited records and zero disappearances. All 54 additions had the source type `Retraction`.

| Stated notice year among additions | Records |
|---|---:|
| 2016 | 1 |
| 2020 | 31 |
| 2026 | 22 |
| **Total** | **54** |

The stated days ranged from 1 June 2016 through 16 July 2026. All 54 had an original-paper DOI and 17 also had an original-paper PMID. In a review update, comparing Record IDs before filtering by publication date would have retained these rows for matching.

## Can every record be matched by identifier?

| Original-paper identifier fields | 23 Dec | 24 Dec |
|---|---:|---:|
| Both DOI and PMID | 34,345 | 34,362 |
| DOI only | 34,625 | 34,662 |
| PMID only | 758 | 758 |
| Neither | 5,198 | 5,198 |
| **All records** | **74,926** | **74,980** |

The later file had 69,782 records with at least one of these identifiers. **5,198 / 74,980 = 6.93%** had neither. For these records, the two original-paper fields alone cannot link the notice to a local review. The calculation counts populated fields. It does not verify that an identifier resolves or that a review contains the corresponding paper.

## Method and limits

These are two consecutive versions from [Crossref's public Retraction Watch repository](https://gitlab.com/crossref/retraction-watch-data). Source dates come from the version labels. Notice dates come from `RetractionDate`, using the [Crossref field definitions](https://www.crossref.org/documentation/retrieve-metadata/retraction-watch/). The fixed input commits, sizes and SHA-256 hashes are saved in [summary.json](summary.json).

The primary comparison uses Record ID and a digest of each record's 20 parsed values. A separate script verifies the exact file bytes and uses a SQLite full outer join and literal serialized rows to recalculate the totals. It parses month, day and year separately. For the identifier census, a blank or `unavailable` counts as missing, as does zero for PMID. The optional cross-check tests every Record ID, change label and later notice day against the command's events file. The comparison has no disappearances, so each ID has a later record.

**Interpretation is limited to this pair.** Rows measure notices. A paper may have multiple notices. A row absent on 23 December could have appeared in an older version. This check cannot establish why a record appeared, how long inclusion took, whether an article's conclusions changed, or how many studies in any review need attention. The data provider describes less complete coverage of corrections and expressions of concern. No review data contributed to these findings.

## Reproduce the aggregate

Use Python 3.11 or newer with SQLite 3.39 or newer. Run from the repository root. The following shell commands create a new temporary directory and download about 138 MB of public files. This acquisition step needs a connection. All calculations run locally. If you already have both exact CSVs, set `case_dir` to their directory and run the final command.

```sh
set -eu
case_dir=$(mktemp -d)
api='https://gitlab.com/api/v4/projects/crossref%2Fretraction-watch-data/repository/files/retraction_watch.csv/raw'
curl --fail --silent --show-error --location "$api?ref=067a3c4832d22af35b7700c5eea60499e6df102d" --output "$case_dir/earlier.csv"
curl --fail --silent --show-error --location "$api?ref=fd02de51641b7a45082217e496bbc7122b53c9c9" --output "$case_dir/later.csv"
python -S studies/notice-dates/verify.py "$case_dir" --check
```

The check stops on a file size or hash mismatch. Without `--check` it prints the aggregate JSON. The default unit tests check arithmetic identities and synthetic examples only.

### Cross-check every event

Continue in the same shell using the fresh temporary directory above. The three small local indices below contain a single fictional report with a deliberately unrelated DOI. This allows the general review command to export its event register without using a real review. Use an empty working directory for this step and keep any real indices elsewhere.

```sh
printf 'report_id,doi,pmid\nDEMO,10.99999/fictional-example-never-a-paper,0\n' > "$case_dir/crosswalk.csv"
printf 'extraction_id,report_id,field\nX,DEMO,Setting\n' > "$case_dir/extractions.csv"
printf 'decision_id,extraction_id,disposition\nS,X,Defer\n' > "$case_dir/decisions.csv"
python -m notice_impact manifest "$case_dir" --earlier-date 2026-12-23 --later-date 2026-12-24 > "$case_dir/manifest.json"
python -m notice_impact validate "$case_dir"
run_dir=$(mktemp -d)
python -m notice_impact compare "$case_dir" --output "$run_dir/comparison"
python -S studies/notice-dates/verify.py "$case_dir" --comparison "$run_dir/comparison" --check
```

Both checks print `All saved aggregate results matched.` on success. Keep the temporary input and output directories private or remove them after inspection. Only source references, aggregate values and verification code accompany this study.

## Source credit

Retraction Watch Database, curated by the Retraction Watch team and distributed by Crossref. [Crossref's reuse table](https://www.crossref.org/documentation/retrieve-metadata/) lists the Retraction Watch database under CC0. This study distributes no individual source rows or article text.

[Back to Review Notice Impact](../../README.md)
