"""Recalculate a fixed, aggregate-only result directly from two public CSVs.

This is an independent SQLite check, with no imports from the comparison tool.
The input CSVs and the optional local comparison remain outside this repository.
"""

import argparse
from collections import Counter
from datetime import date
import csv
import hashlib
import json
from pathlib import Path
import sqlite3

PINS = {
    "earlier": (
        "067a3c4832d22af35b7700c5eea60499e6df102d",
        "2026-12-23",
        69175376,
        "24701a3c4db51a9d4c60b482af56f90f5bb24da1f2b123a5f66371f8ccdf19ed",
    ),
    "later": (
        "fd02de51641b7a45082217e496bbc7122b53c9c9",
        "2026-12-24",
        69224835,
        "5c84931f842b092594bd87b3125cc96f8df8bb2be53ce82d02340b53cc62bdd5",
    ),
}


def check(value, detail):
    if not value:
        raise ValueError(detail)


def db_rows(path):
    with path.open("r", encoding="utf-8-sig", newline="") as stream:
        table = csv.reader(stream, strict=True)
        headers = next(table)
        check(len(headers) == 21 and headers[-1] == "", "Unexpected source format")
        for row in table:
            check(len(row) == 21 and not row[-1] and row[0] != "", "Unexpected source record")
            month, day, year = map(int, row[10].split()[0].split("/"))
            published = date(year, month, day).isoformat()
            doi = row[14].strip().lower()
            pmid = row[15].strip().lower()
            has_doi = doi not in ("", "unavailable")
            has_pmid = pmid not in ("", "0", "unavailable")
            # Literal CSV fields, including metadata outside the join keys.
            yield (
                row[0],
                json.dumps(row, ensure_ascii=False),
                published,
                row[16],
                int(has_doi),
                int(has_pmid),
            )


def calculate(directory, comparison=None):
    con = sqlite3.connect(":memory:")
    con.execute("pragma temp_store=memory")
    sources = {}
    for name, (commit, day, size, digest) in PINS.items():
        path = directory / (name + ".csv")
        with path.open("rb") as stream:
            check(
                path.stat().st_size == size
                and hashlib.file_digest(stream, "sha256").hexdigest() == digest,
                f"Wrong {name} source bytes",
            )
        con.execute(
            f"create table {name}(id text primary key, fields text, published text, kind text, doi int, pmid int)"
        )
        con.executemany(f"insert into {name} values(?,?,?,?,?,?)", db_rows(path))
        row_count = con.execute(f"select count(*) from {name}").fetchone()[0]
        ids = {}
        for d, p, n in con.execute(f"select doi,pmid,count(*) from {name} group by doi,pmid"):
            key = {(0, 0): "neither", (1, 0): "doi_only", (0, 1): "pmid_only", (1, 1): "both"}[
                (d, p)
            ]
            ids[key] = n
        check(row_count == sum(ids.values()), "Identifier counts did not reconcile")
        sources[name] = {
            "git_commit": commit,
            "source_date": day,
            "bytes": size,
            "sha256": digest,
            "records": row_count,
            "original_identifiers": ids,
        }
    con.execute("""create temp view delta as
        select coalesce(a.id,b.id) as rid,
               case when a.id is null then 'new'
                    when b.id is null then 'disappeared'
                    when a.fields=b.fields then 'unchanged' else 'changed' end as state,
               b.kind as kind, b.published as published,b.doi as doi,b.pmid as pmid
        from earlier a full outer join later b on a.id=b.id""")
    delta = {k: 0 for k in ("new", "changed", "unchanged", "disappeared")}
    delta.update(dict(con.execute("select state,count(*) from delta group by state")))
    check(
        sources["earlier"]["records"] + delta["new"] - delta["disappeared"]
        == sources["later"]["records"],
        "Record totals do not balance",
    )
    additions = list(con.execute("select kind,published,doi,pmid from delta where state='new'"))
    dates = [d for _, d, _, _ in additions]
    check(len(dates) == delta["new"] and bool(dates), "Expected additions in the fixed pair")
    additions_summary = {
        "types": dict(Counter(r[0] for r in additions)),
        "stated_years": dict(Counter(d[:4] for d in dates)),
        "earliest_notice_date": min(dates),
        "latest_notice_date": max(dates),
        "before_earlier_snapshot": sum(d < PINS["earlier"][1] for d in dates),
        "dated_later_snapshot": dates.count(PINS["later"][1]),
        "with_original_doi": sum(r[2] for r in additions),
        "with_original_pmid": sum(r[3] for r in additions),
    }
    if comparison:
        injected = json.loads((comparison / "summary.json").read_bytes())
        check(injected["notice_changes"] == delta, "CLI changes differ")
        check(
            injected["notice_linkage"]["missing_original_id"]
            == sources["later"]["original_identifiers"]["neither"],
            "Identifier count differs",
        )
        expected = {
            rid: (state, day)
            for rid, state, day in con.execute("select rid,state,published from delta")
        }
        with (comparison / "events.csv").open(encoding="utf-8-sig", newline="") as stream:
            for event in csv.DictReader(stream):
                key = event["record_id"]
                check(
                    key in expected
                    and expected.pop(key) == (event["change"], event["later_notice_date"]),
                    "Event identity, state or date differs",
                )
        check(not expected, "Events missing from CLI output")
    con.close()
    return {"snapshots": sources, "changes": delta, "new_records": additions_summary}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument(
        "--comparison", type=Path, help="Also check every event from a local CLI run."
    )
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    if sqlite3.sqlite_version_info < (3, 39):
        parser.exit(2, "SQLite 3.39 or later is required for FULL OUTER JOIN.\n")
    result = calculate(args.directory, args.comparison)
    encoded = json.dumps(result, indent=2, sort_keys=True) + "\n"
    if args.check:
        check(
            Path(__file__).with_name("summary.json").read_bytes() == encoded.encode(),
            "Aggregate release differs",
        )
        print("All saved aggregate results matched.")
    else:
        print(encoded, end="")


if __name__ == "__main__":
    main()
