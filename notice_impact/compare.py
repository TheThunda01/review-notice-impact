"""Classify notice editions and walk only explicit local relationships."""

from collections import Counter, defaultdict
from dataclasses import dataclass
from .inputs import Case, Notice, fingerprint

CHANGES = ("new", "changed", "unchanged", "disappeared")
LINKS = ("matched", "conflict", "ambiguous", "no_local_match", "missing_original_id")
ACTIONS = ("check_notice", "resolve_identifiers", "resolve_disappearance", "reference_only")
REPORT_STATES = (
    "matched",
    "conflict",
    "ambiguous",
    "no_matching_notice",
    "missing_id",
    "source_unavailable",
)


@dataclass(frozen=True, slots=True)
class Link:
    status: str
    reports: tuple[str, ...]
    basis: str


def indexes(reports):
    by_doi, by_pmid = defaultdict(set), defaultdict(set)
    for key, r in reports.items():
        if r.doi:
            by_doi[r.doi].add(key)
        if r.pmid:
            by_pmid[r.pmid].add(key)
    return by_doi, by_pmid


def match(notice: Notice, tables, reports):
    """Never consult the notice's own DOI/PMID, title, author or study ID."""
    d, p = notice.original_doi, notice.original_pmid
    if not (d or p):
        return Link("missing_original_id", (), "")
    ds = tables[0].get(d, set())
    ps = tables[1].get(p, set())
    candidates = tuple(sorted(ds | ps))
    if not candidates:
        return Link("no_local_match", (), "")
    basis = "doi+pmid" if ds and ps else "doi" if ds else "pmid"
    # Even a unique hit is unsafe if a second supplied identifier contradicts it.
    for key in candidates:
        r = reports[key]
        if (r.doi and d and r.doi != d) or (r.pmid and p and r.pmid != p):
            return Link("conflict", candidates, basis)
    return Link("matched" if len(candidates) == 1 else "ambiguous", candidates, basis)


def reconcile(previous, current, tables, reports):
    links = [match(n, tables, reports) for n in (previous, current) if n is not None]
    if len(links) == 1:
        return links[0]
    a, b = links
    candidates = tuple(sorted(set(a.reports) | set(b.reports)))
    if not candidates:
        return b
    # A changed, nonempty secondary identifier can contradict the previous
    # snapshot even when the local crosswalk only contains the primary one.
    if any(
        x and y and x != y
        for x, y in (
            (previous.original_doi, current.original_doi),
            (previous.original_pmid, current.original_pmid),
        )
    ):
        return Link("conflict", candidates, f"{a.basis or 'none'} to {b.basis or 'none'}")
    if a == b:
        return b
    basis = f"{a.basis or 'none'} to {b.basis or 'none'}"
    # An edited original identifier must not silently move work between reports.
    if a.reports != b.reports or "conflict" in (a.status, b.status):
        return Link("conflict", candidates, basis)
    if "ambiguous" in (a.status, b.status):
        return Link("ambiguous", candidates, basis)
    return Link("matched", candidates, basis)


def changes(case: Case):
    before, after = case.sources["earlier"], case.sources["later"]
    if before is None or after is None:
        return
    lookup = indexes(case.reports)
    for rid in sorted(before.keys() | after.keys()):
        old, new = before.get(rid), after.get(rid)
        if old is None:
            state = "new"
        elif new is None:
            state = "disappeared"
        elif old.digest == new.digest:
            state = "unchanged"
        else:
            state = "changed"
        first = case.manifest["snapshots"]["earlier" if old else "later"]["source_date"]
        link = reconcile(old, new, lookup, case.reports)
        yield state, first, link, old, new


def endpoint(n):
    if n is None:
        return ("",) * 8
    return (
        n.nature,
        n.notice_date,
        n.paper_date,
        n.original_doi,
        n.original_pmid,
        n.notice_doi,
        n.notice_pmid,
        n.digest,
    )


def action_for(link, state):
    if link.status in {"ambiguous", "conflict"}:
        return "resolve_identifiers"
    if state == "disappeared":
        return "resolve_disappearance"
    if state == "unchanged":
        return "reference_only"
    return "check_notice"


def lineage(report_id, link, extractions, decisions):
    """Yield one leaf per decision, undecided field or report with no field.

    Never imply which field is affected while a report identity is unresolved.
    """
    if link.status != "matched":
        yield "identifier", "", "", "", ""
    elif not extractions.get(report_id):
        yield "report", "", "", "", ""
    else:
        for e in extractions[report_id]:
            if not decisions.get(e.extraction_id):
                yield "extraction", e.extraction_id, e.field, "", ""
            else:
                for d in decisions[e.extraction_id]:
                    yield "decision", e.extraction_id, e.field, d.decision_id, d.disposition


def run(case, write):
    """Stream large public notice tables to disk. Keep only counters and local indices."""
    diagnostics = case.diagnostics()
    extractions, decisions = defaultdict(list), defaultdict(list)
    for e in sorted(case.extractions.values(), key=lambda x: x.extraction_id):
        extractions[e.report_id].append(e)
    for d in sorted(case.decisions.values(), key=lambda x: x.decision_id):
        decisions[d.extraction_id].append(d)
    links = Counter(dict.fromkeys(LINKS, 0))
    states = Counter(dict.fromkeys(CHANGES, 0))
    actions = Counter(dict.fromkeys(ACTIONS, 0))
    coverage = Counter(dict.fromkeys(REPORT_STATES, 0))
    by_report = defaultdict(Counter)
    active_reports, active_decisions, active_records, active_fields = set(), set(), set(), set()
    trace_ids = set()
    for state, first, link, old, new in changes(case):
        n = new or old
        states[state] += 1
        links[link.status] += 1
        write(
            "events",
            (
                n.record_id,
                state,
                first,
                link.status,
                link.basis,
                len(link.reports),
                *endpoint(old),
                *endpoint(new),
            ),
        )
        action = action_for(link, state)
        for report_id in link.reports:
            r = case.reports[report_id]
            by_report[report_id][link.status] += 1
            by_report[report_id][state] += 1
            for level, eid, field, did, prior in lineage(report_id, link, extractions, decisions):
                trace_id = fingerprint(
                    [
                        "v1",
                        old.digest if old else "",
                        new.digest if new else "",
                        link.status,
                        link.basis,
                        link.reports,
                        report_id,
                        r.study_id,
                        r.doi,
                        r.pmid,
                        eid,
                        did,
                        level,
                        prior,
                        field,
                    ]
                )
                if trace_id in trace_ids:
                    raise ValueError("Duplicate evidence trace.")
                trace_ids.add(trace_id)
                trace = (
                    trace_id,
                    action,
                    link.status,
                    link.basis,
                    state,
                    n.record_id,
                    old.nature if old else "",
                    new.nature if new else "",
                    n.notice_date,
                    first,
                    n.notice_doi,
                    n.notice_pmid,
                    r.report_id,
                    r.study_id,
                    level,
                    eid,
                    field,
                    did,
                    prior,
                )
                actions[action] += 1
                write("traces", trace)
                if action != "reference_only":
                    active_records.add(n.record_id)
                    active_reports.add(report_id)
                    if eid:
                        active_fields.add(eid)
                    if did:
                        active_decisions.add(did)
                    write("worklist", trace)
                    write("responses", (trace_id, "", "", "", "", ""))

    missing = diagnostics["source_unavailable"]
    for key, r in sorted(case.reports.items()):
        c = by_report[key]
        has_id = bool(r.doi or r.pmid)
        if missing:
            status = "source_unavailable"
        elif not has_id:
            status = "missing_id"
        else:
            status = next(
                (s for s in ("conflict", "ambiguous", "matched") if c[s]), "no_matching_notice"
            )
        coverage[status] += 1
        counts = tuple(
            "" if missing else c[k] for k in ("matched", "conflict", "ambiguous", *CHANGES)
        )
        write(
            "reports", (key, r.study_id, "available" if has_id else "missing_id", status, *counts)
        )
    if sum(coverage.values()) != len(case.reports) or sum(states.values()) != sum(links.values()):
        raise ValueError("Report or notice reconciliation failure.")
    return {
        "format_version": 1,
        "status": "source_unavailable" if missing else "compared",
        "synthetic": case.manifest["synthetic"],
        "source_dates": {k: s["source_date"] for k, s in case.manifest["snapshots"].items()},
        "unavailable": missing,
        "report_status": dict(coverage),
        "notice_changes": None if missing else dict(states),
        "notice_linkage": None if missing else dict(links),
        "trace_actions": None if missing else dict(actions),
        "review": None
        if missing
        else {
            "tasks": sum(actions.values()) - actions["reference_only"],
            "notice_records": len(active_records),
            "reports_including_candidates": len(active_reports),
            "extractions": len(active_fields),
            "decisions": len(active_decisions),
        },
    }
