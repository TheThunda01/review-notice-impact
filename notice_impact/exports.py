"""Create a new local report, with source and output checksums, without overwriting files."""

from collections import Counter
from contextlib import ExitStack
import csv
from hashlib import file_digest
import json
from pathlib import Path

from . import __version__
from .compare import REPORT_STATES, run
from .inputs import iso_day, load, read_json

ENDPOINT = (
    "type",
    "notice_date",
    "original_date",
    "original_doi",
    "original_pmid",
    "notice_doi",
    "notice_pmid",
    "record_sha256",
)
TRACE = (
    "trace_id",
    "action",
    "linkage",
    "basis",
    "change",
    "record_id",
    "earlier_type",
    "later_type",
    "notice_date",
    "first_observed",
    "notice_doi",
    "notice_pmid",
    "report_id",
    "study_id",
    "level",
    "extraction_id",
    "field",
    "decision_id",
    "prior_disposition",
)
HEADERS = {
    "events": (
        "record_id",
        "change",
        "first_observed",
        "linkage",
        "basis",
        "candidates",
        *(prefix + "_" + col for prefix in ("earlier", "later") for col in ENDPOINT),
    ),
    "reports": (
        "report_id",
        "study_id",
        "identifiers",
        "status",
        "matched",
        "conflict",
        "ambiguous",
        "new",
        "changed",
        "unchanged",
        "disappeared",
    ),
    "traces": TRACE,
    "worklist": TRACE,
    "responses": ("trace_id", "source_url", "reviewer", "date", "disposition", "reason"),
}


def safe(cell):
    """Make formula-like text literal for spreadsheet readers."""
    text = str(cell)
    stripped = text.lstrip()
    while stripped.startswith("\ufeff"):
        stripped = stripped[1:].lstrip()
    if stripped.startswith(("=", "+", "-", "@")) or text.startswith(("'", "\r", "\n", "\t")):
        return "'" + text
    return text


def checksum(path):
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def dump(obj):
    return json.dumps(obj, ensure_ascii=False, allow_nan=False, sort_keys=True, indent=2) + "\n"


def compare(directory: Path, destination: Path):
    directory = directory.resolve()
    destination = destination.resolve()
    if destination == directory or directory in destination.parents:
        raise ValueError("Choose a new output directory outside the input directory.")
    case = load(directory)
    destination.mkdir(mode=0o700, parents=True, exist_ok=False)
    written = []
    counts = Counter()
    try:
        with ExitStack() as stack:
            writers = {}
            for name, head in HEADERS.items():
                path = destination / (name + ".csv")
                stream = stack.enter_context(path.open("x", encoding="utf-8-sig", newline=""))
                written.append(path)
                writers[name] = csv.writer(stream, quoting=csv.QUOTE_ALL, lineterminator="\n")
                writers[name].writerow(head)

            def write(name, cells):
                if len(cells) != len(HEADERS[name]):
                    raise ValueError("Incorrect output width.")
                writers[name].writerow([safe(cell) for cell in cells])
                counts[name] += 1

            summary = run(case, write)
            if counts["responses"] != counts["worklist"] or counts["reports"] != len(case.reports):
                raise ValueError("Worklist or report count mismatch.")
            if summary["review"] is not None:
                if (
                    summary["review"]["tasks"] != counts["worklist"]
                    or sum(summary["trace_actions"].values()) != counts["traces"]
                    or sum(summary["notice_changes"].values()) != counts["events"]
                ):
                    raise ValueError("Summary does not match the exported records.")

        def save(name, obj):
            path = destination / name
            with path.open("x", encoding="utf-8", newline="") as stream:
                written.append(path)
                stream.write(dump(obj))

        save("summary.json", summary)
        manifest = {
            "format_version": 1,
            "tool_version": __version__,
            "inputs": case.diagnostics(),
            "outputs": {
                p.name: {
                    "sha256": checksum(p),
                    "rows": counts[p.stem] if p.suffix == ".csv" else None,
                }
                for p in written
            },
        }
        save("provenance.json", manifest)
        return summary
    except BaseException:
        for path in reversed(written):
            path.unlink(missing_ok=True)
        destination.rmdir()
        raise


def verified(directory):
    """Require a consistent, unchanged comparison before rendering the offline view."""
    info = read_json(directory / "provenance.json")
    expected = {"summary.json", *(k + ".csv" for k in HEADERS)}
    if (
        not isinstance(info, dict)
        or type(info.get("format_version")) is not int
        or info.get("format_version") != 1
        or not isinstance(info.get("outputs"), dict)
        or set(info["outputs"]) != expected
    ):
        raise ValueError("Incorrect comparison output manifest.")
    for filename in sorted(expected):
        path = directory / filename
        if path.is_symlink() or info["outputs"][filename]["sha256"] != checksum(path):
            raise ValueError(f"Output verification failed for {filename}.")
        if path.suffix == ".csv":
            with path.open(encoding="utf-8-sig", newline="") as stream:
                reader = csv.reader(stream, strict=True)
                if tuple(next(reader, [])) != HEADERS[path.stem]:
                    raise ValueError(f"Output header mismatch in {filename}.")
                count = 0
                for row in reader:
                    if len(row) != len(HEADERS[path.stem]):
                        raise ValueError("Malformed output row.")
                    count += 1
                if count != info["outputs"][filename]["rows"]:
                    raise ValueError(f"Output row count mismatch in {filename}.")
    summary = read_json(directory / "summary.json")
    if (
        not isinstance(summary, dict)
        or summary.get("status") not in ("compared", "source_unavailable")
        or type(summary.get("synthetic")) is not bool
        or set(summary["report_status"]) != set(REPORT_STATES)
        or any(type(v) is not int or v < 0 for v in summary["report_status"].values())
        or sum(summary["report_status"].values()) != info["outputs"]["reports.csv"]["rows"]
        or iso_day(summary["source_dates"]["earlier"]) >= iso_day(summary["source_dates"]["later"])
    ):
        raise ValueError("Invalid comparison summary.")
    if summary["status"] == "compared":
        if (
            not isinstance(summary["review"], dict)
            or set(summary["review"])
            != {
                "tasks",
                "notice_records",
                "reports_including_candidates",
                "extractions",
                "decisions",
            }
            or any(type(v) is not int or v < 0 for v in summary["review"].values())
        ):
            raise ValueError("Invalid review counts.")
    elif summary["review"] is not None:
        raise ValueError("Cannot assign tasks for unavailable sources.")
    with (directory / "worklist.csv").open(encoding="utf-8-sig", newline="") as stream:
        tasks = list(csv.DictReader(stream))
    with (directory / "responses.csv").open(encoding="utf-8-sig", newline="") as stream:
        ids = [r["trace_id"] for r in csv.DictReader(stream)]
    if (
        ids != [r["trace_id"] for r in tasks]
        or len(ids) != len(set(ids))
        or len(ids) != (summary["review"] or {}).get("tasks", 0)
    ):
        raise ValueError("Response IDs or review totals do not reconcile.")
    return summary, tasks
