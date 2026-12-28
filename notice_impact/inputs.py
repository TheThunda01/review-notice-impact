"""Strict file boundaries for two versioned sources and three local metadata indices."""

from collections import Counter
import csv
from dataclasses import dataclass
from datetime import date, datetime
from hashlib import sha256
from io import BytesIO, TextIOWrapper
import json
from pathlib import Path
import re

COLUMNS = (
    "Record ID",
    "Title",
    "Subject",
    "Institution",
    "Journal",
    "Publisher",
    "Country",
    "Author",
    "URLS",
    "ArticleType",
    "RetractionDate",
    "RetractionDOI",
    "RetractionPubMedID",
    "OriginalPaperDate",
    "OriginalPaperDOI",
    "OriginalPaperPubMedID",
    "RetractionNature",
    "Reason",
    "Paywalled",
    "Notes",
)
KINDS = ("Retraction", "Correction", "Expression of concern", "Reinstatement")
PERIODS = ("earlier", "later")
FORMATS = ("generic", "evidencetrail")
ET_CHOICES = ("Use first reviewer", "Use second reviewer", "Enter a different value", "Defer")


def fingerprint(obj):
    """Unambiguous length-independent serialization, including embedded separators."""
    return sha256(
        json.dumps(obj, ensure_ascii=False, separators=(",", ":"), sort_keys=True).encode()
    ).hexdigest()


def unique_object(items):
    result = {}
    for key, value in items:
        if key in result:
            raise ValueError("Duplicate JSON key.")
        result[key] = value
    return result


def read_json(path):
    return json.loads(path.read_bytes().decode("utf-8-sig"), object_pairs_hook=unique_object)


def doi(text):
    """Normalize only known wrappers and outer spaces. Never repair a partial DOI."""
    text = text.strip()
    if text.casefold() in {"", "unavailable"}:
        return ""
    cleaned = re.sub(r"^(?:https?://(?:dx\.)?doi\.org/|doi\s*:)\s*", "", text, flags=re.I)
    if not re.fullmatch(r"10\.[0-9]{4,9}/[^\s\x00-\x1f\x7f]+", cleaned):
        raise ValueError("Invalid DOI. Check its prefix and internal spaces.")
    return cleaned.lower()


def pmid(text):
    text = text.strip()
    if text.casefold() in {"", "unavailable"}:
        return ""
    if not re.fullmatch("[0-9]+", text):
        raise ValueError("Invalid PMID. Expected digits, zero, unavailable or blank.")
    return text.lstrip("0")


def identifiers(row, prefix, location):
    try:
        return doi(row[prefix + "DOI"]), pmid(row[prefix + "PubMedID"])
    except ValueError as exc:
        raise ValueError(f"{location}. {exc}") from exc


def iso_day(text):
    if not isinstance(text, str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", text):
        raise ValueError("Source dates must be YYYY-MM-DD.")
    return date.fromisoformat(text)


def notice_day(text):
    if not text.strip():
        return ""
    for pattern in ("%m/%d/%Y %H:%M", "%m/%d/%Y %H:%M:%S", "%m/%d/%Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(text.strip(), pattern).date().isoformat()
        except ValueError:
            pass
    raise ValueError("Unrecognized notice date.")


@dataclass(frozen=True, slots=True)
class Notice:
    record_id: str
    nature: str
    notice_date: str
    paper_date: str
    original_doi: str
    original_pmid: str
    notice_doi: str
    notice_pmid: str
    digest: str


def parse_notices(content, label):
    """Parse the complete documented export. Preserve raw files outside outputs."""
    records = {}
    with TextIOWrapper(BytesIO(content), encoding="utf-8-sig", newline="") as stream:
        reader = csv.reader(stream, strict=True)
        headers = next(reader, [])
        # The December 2026 GitLab exports end with one unnamed empty column.
        trailing = bool(headers and headers[-1] == "")
        columns = headers[:-1] if trailing else headers
        if len(columns) != len(COLUMNS) or set(columns) != set(COLUMNS):
            raise ValueError(f"{label} requires all 20 distinct Crossref columns.")
        for i, fields in enumerate(reader, 2):
            location = f"{label} record {i}"
            if (
                len(fields) != len(headers)
                or (trailing and fields[-1])
                or any("\0" in x for x in fields)
            ):
                raise ValueError(f"{location} has an invalid width, trailing value or null byte.")
            row = dict(zip(columns, fields[: len(columns)], strict=True))
            rid = row["Record ID"].strip()
            if not rid or rid in records:
                raise ValueError(f"{location} has a blank or duplicate Record ID.")
            kind = row["RetractionNature"].strip()
            if kind not in KINDS:
                raise ValueError(f"{location} has an unsupported notice type.")
            doi_key, pmid_key = identifiers(row, "OriginalPaper", location)
            try:
                published = notice_day(row["RetractionDate"])
            except ValueError as exc:
                raise ValueError(f"{location} has an invalid RetractionDate.") from exc
            records[rid] = Notice(
                rid,
                kind,
                published,
                row["OriginalPaperDate"].strip(),
                doi_key,
                pmid_key,
                row["RetractionDOI"].strip(),
                row["RetractionPubMedID"].strip(),
                fingerprint([row[h] for h in COLUMNS]),
            )
    if not records:
        raise ValueError(f"{label} has no notices. Confirm that the full snapshot was saved.")
    return records


def pin(directory, dates, index_format="generic", synthetic=False):
    """Create a candidate manifest on stdout. A human supplies the two source dates."""
    if iso_day(dates[0]) >= iso_day(dates[1]):
        raise ValueError("The earlier source date must precede the later date.")
    sources = {}
    for name, stamp in zip(PERIODS, dates, strict=True):
        content = (directory / (name + ".csv")).read_bytes()
        rows = parse_notices(content, name)
        sources[name] = {
            "source_date": stamp,
            "rows": len(rows),
            "sha256": sha256(content).hexdigest(),
        }
    return {
        "format_version": 1,
        "index_format": index_format,
        "synthetic": synthetic,
        "snapshots": sources,
    }


def configuration(directory):
    manifest = read_json(directory / "manifest.json")
    required = {"format_version", "index_format", "synthetic", "snapshots"}
    if (
        not isinstance(manifest, dict)
        or set(manifest) != required
        or type(manifest["format_version"]) is not int
        or manifest["format_version"] != 1
        or manifest["index_format"] not in FORMATS
        or type(manifest["synthetic"]) is not bool
        or not isinstance(manifest["snapshots"], dict)
        or set(manifest["snapshots"]) != set(PERIODS)
    ):
        raise ValueError(
            "Expected a v1 input manifest with two source snapshots and an index format."
        )
    days = []
    for name, item in manifest["snapshots"].items():
        if (
            not isinstance(item, dict)
            or set(item) != {"source_date", "sha256", "rows"}
            or type(item["rows"]) is not int
            or item["rows"] < 1
            or not isinstance(item["sha256"], str)
            or not re.fullmatch(r"[a-f0-9]{64}", item["sha256"])
        ):
            raise ValueError(f"Invalid {name} source specification.")
    for name in PERIODS:
        days.append(iso_day(manifest["snapshots"][name]["source_date"]))
    if not days[0] < days[1]:
        raise ValueError("The earlier source date must precede the later date.")
    return manifest


def snapshot(directory, name, spec):
    try:
        data = (directory / (name + ".csv")).read_bytes()
    except FileNotFoundError:
        return None
    if sha256(data).hexdigest() != spec["sha256"]:
        raise ValueError(f"{name} SHA-256 mismatch. Keep the pinned input unchanged.")
    records = parse_notices(data, name)
    if len(records) != spec["rows"]:
        raise ValueError(f"{name} row count does not match its manifest.")
    return records


@dataclass(frozen=True, slots=True)
class Report:
    report_id: str
    study_id: str
    doi: str
    pmid: str


@dataclass(frozen=True, slots=True)
class Extraction:
    extraction_id: str
    report_id: str
    field: str


@dataclass(frozen=True, slots=True)
class Decision:
    decision_id: str
    extraction_id: str
    disposition: str


def select_columns(path, required, optional=()):
    """Project allowlisted cells only. No full review row enters the index."""
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.reader(stream, strict=True)
        headers = next(reader, [])
        if len(set(headers)) != len(headers) or "" in headers or not set(required) <= set(headers):
            raise ValueError(f"Missing, empty or duplicated headers in {path.name}.")
        cols = [headers.index(h) if h in headers else None for h in (*required, *optional)]
        for number, row in enumerate(reader, 2):
            if len(row) != len(headers):
                raise ValueError(f"Wrong column count in {path.name} record {number}.")
            values = tuple(row[i].strip() if i is not None else "" for i in cols)
            if any("\0" in v or len(v) > 4096 for v in values):
                raise ValueError(f"Invalid index cell in {path.name} record {number}.")
            yield number, values


def local_indices(directory, index_format):
    reports, extractions, decisions = {}, {}, {}
    pairs = set()
    for number, (key, d, p, study) in select_columns(
        directory / "crosswalk.csv", ("report_id", "doi", "pmid"), ("study_id",)
    ):
        if not key or key in reports:
            raise ValueError(f"Blank or duplicate report ID at crosswalk record {number}.")
        try:
            reports[key] = Report(key, study, doi(d), pmid(p))
        except ValueError as exc:
            raise ValueError(f"Crosswalk record {number}. {exc}") from exc
    if not reports:
        raise ValueError("Add at least one report to the crosswalk.")
    et = index_format == "evidencetrail"
    columns = ("record_id" if et else "extraction_id", "report_id", "field")
    for number, (eid, report, field) in select_columns(directory / "extractions.csv", columns):
        if not eid or not field or eid in extractions or (report, field) in pairs:
            raise ValueError(
                f"Blank or duplicate extraction ID or report-field pair at record {number}."
            )
        if report not in reports:
            raise ValueError(f"Unmatched report ID at extraction record {number}.")
        extractions[eid] = Extraction(eid, report, field)
        pairs.add((report, field))
    columns = (
        ("report_id", "field", "left_record_id", "choice", "status")
        if et
        else ("decision_id", "extraction_id", "disposition")
    )
    for number, record in select_columns(directory / "decisions.csv", columns):
        if et:
            report, field, eid, choice, status = record
            if extractions.get(eid) != Extraction(eid, report, field):
                raise ValueError(
                    f"Unmatched EvidenceTrail first-reviewer key at decision record {number}."
                )
            if choice not in ET_CHOICES or status != (
                "Deferred" if choice == "Defer" else "Decision recorded"
            ):
                raise ValueError(
                    f"Inconsistent EvidenceTrail status or choice at decision record {number}."
                )
            did = "ET-" + fingerprint([report, field, eid])
            disposition = choice
        else:
            did, eid, disposition = record
        if not did or not disposition or did in decisions:
            raise ValueError(
                f"Blank or duplicate decision ID or blank disposition at record {number}."
            )
        if eid not in extractions:
            raise ValueError(f"Unmatched extraction ID at decision record {number}.")
        decisions[did] = Decision(did, eid, disposition)
    return reports, extractions, decisions


@dataclass(slots=True)
class Case:
    manifest: dict
    reports: dict
    extractions: dict
    decisions: dict
    sources: dict

    def diagnostics(self):
        from dataclasses import astuple

        papers = {e.report_id for e in self.extractions.values()}
        decided = {d.extraction_id for d in self.decisions.values()}
        indices = {}
        for name, table in (
            ("crosswalk", self.reports),
            ("extractions", self.extractions),
            ("decisions", self.decisions),
        ):
            indices[name] = {
                "rows": len(table),
                "projection_sha256": fingerprint([astuple(table[k]) for k in sorted(table)]),
            }
        duplicates = {}
        for name in ("doi", "pmid"):
            counts = Counter(getattr(r, name) for r in self.reports.values())
            duplicates[name] = sum(n > 1 for v, n in counts.items() if v)
        return {
            "source_unavailable": [k for k in PERIODS if self.sources[k] is None],
            "snapshots": self.manifest["snapshots"],
            "index_format": self.manifest["index_format"],
            "synthetic": self.manifest["synthetic"],
            "indices": indices,
            "shared_identifiers": duplicates,
            "reports_without_id": sum(not r.doi and not r.pmid for r in self.reports.values()),
            "reports_without_extractions": len(self.reports.keys() - papers),
            "extractions_without_decisions": len(self.extractions.keys() - decided),
        }


def load(directory: Path) -> Case:
    manifest = configuration(directory)
    tables = local_indices(directory, manifest["index_format"])
    snapshots = {k: snapshot(directory, k, manifest["snapshots"][k]) for k in PERIODS}
    return Case(manifest, *tables, snapshots)
