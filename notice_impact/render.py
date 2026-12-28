"""Printable, keyboard-accessible worklist with no scripts, remote assets or active input URLs."""

from html import escape
from .exports import verified

STYLE = """
:root{--ink:#122f39;--muted:#405961;--line:#cedfdf;--green:#066452;--page:#f3f6f4}
*{box-sizing:border-box}
body{margin:0;background:var(--page);color:var(--ink);font:1rem/1.5 system-ui,sans-serif}
main,footer{max-width:72rem;margin:auto;padding:1.4rem clamp(1rem,4vw,3rem)}
header{background:#10333c;color:#fff}
header>div{max-width:72rem;margin:auto;padding:2rem clamp(1rem,4vw,3rem)}
h1,h2,h3,p{margin:0 0 .6rem}
h1{font-size:clamp(1.9rem,4vw,3rem);line-height:1.15;letter-spacing:-.035em}
h2{margin-top:1.75rem;line-height:1.22}
h3{font-size:1.1rem}
p{max-width:76ch}
a{color:#005c55;text-underline-offset:3px;font-weight:600}
a:focus-visible,summary:focus-visible,section:focus{outline:3px solid #cc6200;outline-offset:4px}
nav{display:flex;flex-wrap:wrap;gap:.45rem 1.25rem}
.kicker{font-weight:700;color:#9fdfcd;text-transform:uppercase;letter-spacing:.09em;font-size:.78rem}
time{white-space:nowrap}
.cards{display:grid;grid-template-columns:repeat(4,1fr);gap:.65rem;margin:1.3rem 0 .75rem}
.cards div{background:white;border:1px solid var(--line);border-radius:.6rem;padding:.8rem 1rem}
.cards b{display:block;font-size:1.8rem;line-height:1.2;font-variant-numeric:tabular-nums}
.label{color:var(--muted);font-size:.9rem}
.warning{padding:.9rem 1rem;background:#fff4dd;border-left:4px solid #95550b;color:#5f390e;margin:1rem 0}
article{background:#fff;border:1px solid var(--line);border-left:4px solid var(--green);border-radius:.45rem;padding:1rem 1.3rem;margin:1rem 0;overflow-wrap:anywhere;break-inside:avoid}
article.resolve_identifiers{border-left-color:#935111}
article.resolve_disappearance{border-left-color:#765099}
.tag{background:#e5f4ef;color:#075b50;font-size:.81rem;font-weight:650;display:inline-block;padding:.18rem .5rem;border-radius:.4rem;margin:.15rem .25rem .35rem 0}
dl{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:.75rem;border-top:1px solid var(--line);padding-top:.75rem}
dt{font-size:.82rem;color:var(--muted)}
dd{font-weight:550;margin:0}
summary{cursor:pointer;font-size:.88rem;color:var(--green);font-weight:600}
code{font-size:.82rem;overflow-wrap:anywhere}
footer{border-top:1px solid var(--line)}
@media(max-width:700px){.cards,dl{grid-template-columns:repeat(2,minmax(0,1fr))}.cards div,article{padding:.8rem}.cards b{font-size:1.4rem}}
@media(max-width:400px){dl{grid-template-columns:1fr}}
@media print{body{background:white;font-size:10pt}header{background:white;color:black}.kicker{color:black}nav{display:none}details>*{display:block!important}h2,h3{break-after:avoid}}
"""
GROUPS = (
    (
        "resolve_identifiers",
        "Resolve identifiers",
        "Confirm the original paper first. The reports below are candidates. No extraction or decision was assigned.",
    ),
    (
        "resolve_disappearance",
        "Investigate a disappearance",
        "Look up the original notice and verify its status. Its absence in the later file is unresolved.",
    ),
    (
        "check_notice",
        "Check the notice",
        "Read the notice and source. A correction may affect a single result. Consider later notices separately.",
    ),
)


def task_card(row):
    def val(k):
        # Remove the single CSV transport guard before rendering plain text.
        return escape(row[k].removeprefix("'") or "—")

    prior = row["earlier_type"]
    later = row["later_type"]
    types = escape(prior + " → " + later if prior and later and prior != later else prior or later)
    title = val("report_id")
    if row["field"]:
        title += " · " + val("field")
    fields = [
        ("Record ID", "record_id"),
        ("Notice date", "notice_date"),
        ("First seen in this pair", "first_observed"),
        ("Study ID", "study_id"),
        ("Identifiers used", "basis"),
        ("Trace level", "level"),
    ]
    if row["level"] != "identifier":
        fields.extend(
            [
                ("Extraction ID", "extraction_id"),
                ("Decision ID", "decision_id"),
                ("Prior disposition", "prior_disposition"),
            ]
        )
    body = "".join(f"<div><dt>{label}</dt><dd>{val(key)}</dd></div>" for label, key in fields)
    ident = val("trace_id")
    return f"""<article class="{val("action")}" id="task-{ident}">
<span class="tag">{types}</span> <span class="tag">{val("change")}</span>
<span class="tag">{val("linkage")}</span><h3>{title}</h3><dl>{body}</dl>
<p class="label">Notice DOI {val("notice_doi")} · Notice PMID {val("notice_pmid")}</p>
<details><summary>Response key · {ident[:12]}</summary><code>{ident}</code></details>
</article>"""


def html(summary, tasks):
    simulated = summary["synthetic"]
    source = summary["source_dates"]
    mode = "Synthetic exercise" if simulated else "Local review"
    cards = ""
    sections = []
    warning = ""
    if summary["status"] == "source_unavailable":
        headline = "Comparison unavailable"
        warning = '<p class="warning">A snapshot is missing. No new or disappeared notices can be inferred. Restore both pinned files and rerun.</p>'
    else:
        counts = summary["review"]
        n = counts["tasks"]
        headline = f"{n:,} review task" + ("" if n == 1 else "s")
        counts_for_cards = [
            ("Reports and candidates", counts["reports_including_candidates"]),
            ("Notice records in scope", counts["notice_records"]),
            ("Extraction records", counts["extractions"]),
            ("Prior decisions", counts["decisions"]),
        ]
        cards = (
            '<div class="cards">'
            + "".join(
                f'<div><b>{v:,}</b><span class="label">{k}</span></div>'
                for k, v in counts_for_cards
            )
            + "</div>"
        )
        if not n:
            warning = '<p class="warning">No tasks were generated. Missing identifiers and incomplete source coverage can hide relevant notices. Check the report register.</p>'
        for action, title, description in GROUPS:
            selected = [row for row in tasks if row["action"] == action]
            if selected:
                sections.append(
                    (action, title, len(selected), description, "".join(map(task_card, selected)))
                )
    nav = "".join(f'<a href="#{a}">{title} ({count})</a>' for a, title, count, _, _ in sections)
    body = "".join(
        f'<section id="{a}" tabindex="-1"><h2>{title} · {count}</h2><p>{desc}</p>{text}</section>'
        for a, title, count, desc, text in sections
    )
    register = summary["report_status"]
    names = {
        "ambiguous": "ambiguous",
        "conflict": "with conflicts",
        "matched": "matched",
        "missing_id": "without an ID",
        "no_matching_notice": "without a matching notice",
        "source_unavailable": "without source coverage",
    }
    flags = " · ".join(f"{v:,} {names[k]}" for k, v in register.items() if v)
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<title>Review Notice Impact · {mode}</title><style>{STYLE}</style></head>
<body><header><div><p class="kicker">Review Notice Impact · {mode}</p>
<h1>{headline}</h1><p>Snapshots from <time>{escape(source["earlier"])}</time> and <time>{escape(source["later"])}</time></p>
</div></header><main>
<p>Review the evidence before changing any decision. A notice alone cannot determine which findings are affected. Each card represents a task, so several cards may refer to the same notice.</p>
{cards}{warning}
<p class="label"><strong>All local reports</strong> · {flags}</p>
<nav aria-label="Worklist sections">{nav}<a href="#files">Local files</a></nav>
{body}
<section id="files" tabindex="-1"><h2>Local files</h2>
<p>Make a working copy of the blank response form. Match the full response key on each card to the trace ID in that copy. Record the source URL, reviewer, date, disposition and reason. Keep the originals intact.</p>
<nav aria-label="Local downloads">
<a href="responses.csv" download>Blank responses</a><a href="worklist.csv" download>Worklist</a>
<a href="reports.csv" download>Report register</a><a href="traces.csv" download>All traces</a>
<a href="events.csv" download>Notice history</a><a href="summary.json" download>Counts</a>
<a href="provenance.json" download>Provenance</a></nav></section></main>
<footer><p class="label">Keep identifiers private. Notice coverage varies by type. First seen refers only to this pair of snapshots. The notice date comes from the source. All prior decisions remain intact.</p></footer>
</body></html>
"""


def render(directory):
    summary, tasks = verified(directory)
    document = html(summary, tasks)
    with (directory / "worklist.html").open("x", encoding="utf-8", newline="") as stream:
        stream.write(document)
