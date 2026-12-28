"""Behavior of the review register, immutable traces and local output boundary."""

import csv
from hashlib import sha256
import json
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from notice_impact.exports import compare, safe, verified
from notice_impact.inputs import load, pin
from notice_impact.render import render

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"


def rows(root, name):
    with (root / (name + ".csv")).open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def rewrite(root, name, records):
    with (root / (name + ".csv")).open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, list(records[0]))
        writer.writeheader()
        writer.writerows(records)


def contents(path):
    return {f.name: f.read_bytes() for f in path.iterdir()}


class ComparisonTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.bundle = self.root / "data"
        self.out = self.root / "comparison"
        shutil.copytree(EXAMPLES / "demo", self.bundle)

    def repin(self):
        manifest = pin(self.bundle, ("2026-01-31", "2026-02-28"), synthetic=True)
        (self.bundle / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")

    def test_conservation_and_blank_responses(self):
        raw = contents(self.bundle)
        result = compare(self.bundle, self.out)
        self.assertEqual(
            result["notice_changes"], dict(new=9, changed=1, unchanged=3, disappeared=1)
        )
        self.assertEqual(
            result["notice_linkage"],
            dict(matched=9, conflict=2, ambiguous=1, missing_original_id=1, no_local_match=1),
        )
        self.assertEqual(
            result["review"],
            dict(
                tasks=15,
                notice_records=9,
                reports_including_candidates=9,
                extractions=5,
                decisions=5,
            ),
        )
        self.assertEqual(
            result["trace_actions"],
            dict(check_notice=9, resolve_disappearance=1, resolve_identifiers=5, reference_only=3),
        )
        self.assertEqual(len(rows(self.out, "events")), 14)
        self.assertEqual(len(rows(self.out, "traces")), 18)
        tasks = rows(self.out, "worklist")
        self.assertEqual(
            tasks, [r for r in rows(self.out, "traces") if r["action"] != "reference_only"]
        )
        keys = [r["trace_id"] for r in tasks]
        self.assertEqual(len(set(keys)), 15)
        self.assertTrue(all(len(k) == 64 for k in keys))
        self.assertEqual(
            rows(self.out, "responses"),
            [
                dict(trace_id=k, source_url="", reviewer="", date="", disposition="", reason="")
                for k in keys
            ],
        )
        self.assertEqual(verified(self.out), (result, tasks))
        render(self.out)
        self.assertEqual(contents(self.bundle), raw)

    def test_only_original_identifiers_and_separate_missing_states(self):
        # Both the notice DOI and notice PMID are supplied for an unrelated report.
        cross = rows(self.bundle, "crosswalk")
        cross[5]["pmid"] = "990000100"
        rewrite(self.bundle, "crosswalk", cross)
        compare(self.bundle, self.out)
        reg = {r["report_id"]: r for r in rows(self.out, "reports")}
        self.assertEqual(reg["R06"]["status"], "no_matching_notice")
        self.assertEqual(reg["R07"]["status"], "missing_id")
        events = {r["record_id"]: r for r in rows(self.out, "events")}
        self.assertEqual(events["111"]["linkage"], "missing_original_id")
        self.assertEqual(events["112"]["linkage"], "no_local_match")
        self.assertEqual(events["105"]["basis"], "pmid")
        self.assertEqual(events["105"]["candidates"], "1")
        task = next(t for t in rows(self.out, "worklist") if t["record_id"] == "105")
        self.assertEqual(
            (task["report_id"], task["level"], task["extraction_id"], task["decision_id"]),
            ("R05", "extraction", "E5", ""),
        )

    def test_multiple_notices_fields_and_decisions_do_not_spread_across_study(self):
        compare(self.bundle, self.out)
        traces = rows(self.out, "traces")
        for rid in ["100", "106"]:
            subset = [r for r in traces if r["record_id"] == rid]
            self.assertEqual({(r["study_id"], r["report_id"]) for r in subset}, {("S1", "R01")})
            self.assertEqual(
                [(t["extraction_id"], t["decision_id"], t["prior_disposition"]) for t in subset],
                [("E1", "D1", "Retain"), ("E2", "D2", "Defer"), ("E2", "D3", "Check again")],
            )
        other = [r for r in traces if r["record_id"] == "101"]
        self.assertEqual(
            [(r["study_id"], r["report_id"], r["action"]) for r in other],
            [("S1", "R02", "reference_only")],
        )

    def test_metadata_only_change_and_two_dates(self):
        compare(self.bundle, self.out)
        before = rows(self.bundle, "earlier")[0]
        after = rows(self.bundle, "later")[0]
        self.assertEqual([key for key in before if before[key] != after[key]], ["Notes"])
        events = {r["record_id"]: r for r in rows(self.out, "events")}
        a = events["100"]
        self.assertNotEqual(a["earlier_record_sha256"], a["later_record_sha256"])
        self.assertEqual(
            (a["change"], a["first_observed"], a["later_notice_date"]),
            ("changed", "2026-01-31", "2024-01-16"),
        )
        self.assertEqual(events["106"]["first_observed"], "2026-02-28")

    def test_reinstatement_preserves_earlier_retraction_and_prior_decision(self):
        compare(self.bundle, self.out)
        trace = [r for r in rows(self.out, "traces") if r["decision_id"] == "D4"]
        self.assertEqual(
            [(r["record_id"], r["later_type"], r["action"], r["prior_disposition"]) for r in trace],
            [
                ("102", "Retraction", "reference_only", "Retain"),
                ("103", "Reinstatement", "check_notice", "Retain"),
            ],
        )

    def test_conflicts_and_ambiguity_stop_at_candidates(self):
        compare(self.bundle, self.out)
        tasks = rows(self.out, "worklist")
        for key, label, want in [
            ("107", "conflict", ["R02", "R03"]),
            ("108", "ambiguous", ["R08", "R09"]),
            ("113", "conflict", ["R12"]),
        ]:
            subset = [r for r in tasks if r["record_id"] == key]
            self.assertEqual([r["report_id"] for r in subset], want)
            for r in subset:
                self.assertEqual(
                    (r["linkage"], r["action"], r["level"]),
                    (label, "resolve_identifiers", "identifier"),
                )
                self.assertFalse(
                    any(
                        r[k] for k in ("field", "extraction_id", "decision_id", "prior_disposition")
                    )
                )
        self.assertNotIn("D6", [r["decision_id"] for r in tasks])

    def test_changed_original_identifier_cannot_transfer_a_decision(self):
        recs = rows(self.bundle, "later")
        recs[0].update(OriginalPaperDOI="10.99999/demo.b", OriginalPaperPubMedID="102")
        rewrite(self.bundle, "later", recs)
        self.repin()
        compare(self.bundle, self.out)
        subset = [r for r in rows(self.out, "worklist") if r["record_id"] == "100"]
        self.assertEqual(
            [(r["linkage"], r["report_id"], r["decision_id"]) for r in subset],
            [("conflict", "R01", ""), ("conflict", "R02", "")],
        )

    def test_changed_second_id_flags_conflict_even_with_only_a_doi_on_file(self):
        recs = rows(self.bundle, "later")
        recs[0]["OriginalPaperPubMedID"] = "88888"
        rewrite(self.bundle, "later", recs)
        cross = rows(self.bundle, "crosswalk")
        cross[0]["pmid"] = ""
        rewrite(self.bundle, "crosswalk", cross)
        self.repin()
        compare(self.bundle, self.out)
        subset = [r for r in rows(self.out, "worklist") if r["record_id"] == "100"]
        self.assertEqual(
            [(r["linkage"], r["report_id"], r["decision_id"]) for r in subset],
            [("conflict", "R01", "")],
        )

    def test_disappeared_is_unresolved_and_no_fields_are_invented(self):
        compare(self.bundle, self.out)
        gone = [r for r in rows(self.out, "worklist") if r["change"] == "disappeared"]
        self.assertEqual(len(gone), 1)
        task = gone[0]
        self.assertEqual(
            (task["report_id"], task["action"], task["level"], task["later_type"]),
            ("R04", "resolve_disappearance", "report", ""),
        )
        self.assertTrue(task["earlier_type"])
        self.assertFalse(task["decision_id"])

    def test_unchanged_definite_link_is_reference_but_conflict_needs_work(self):
        shutil.copyfile(self.bundle / "later.csv", self.bundle / "earlier.csv")
        self.repin()
        summary = compare(self.bundle, self.out)
        self.assertEqual(summary["notice_changes"]["unchanged"], 13)
        self.assertEqual(summary["review"]["tasks"], 5)
        self.assertEqual({r["action"] for r in rows(self.out, "worklist")}, {"resolve_identifiers"})

    def test_missing_sources_never_imply_zero_new_or_mass_disappearances(self):
        for i, name in enumerate(("earlier", "later")):
            (self.bundle / (name + ".csv")).unlink()
            out = self.root / str(i)
            summary = compare(self.bundle, out)
            self.assertEqual(summary["status"], "source_unavailable")
            self.assertEqual(summary["unavailable"], ["earlier", "later"][: i + 1])
            for key in ("notice_changes", "notice_linkage", "trace_actions", "review"):
                self.assertIsNone(summary[key])
            for table in ("events", "traces", "responses", "worklist"):
                self.assertFalse(rows(out, table))
            self.assertTrue(
                all(
                    r["status"] == "source_unavailable" and r["disappeared"] == ""
                    for r in rows(out, "reports")
                )
            )
            render(out)
            self.assertIn(
                "Comparison unavailable", (out / "worklist.html").read_text(encoding="utf-8")
            )

    def test_header_only_source_cannot_be_pinned(self):
        source = self.bundle / "later.csv"
        source.write_bytes(source.read_bytes().splitlines()[0] + b"\n")
        with self.assertRaisesRegex(ValueError, "no notices"):
            self.repin()

    def test_shuffling_local_and_public_inputs_preserves_meaning(self):
        compare(self.bundle, self.out)
        render(self.out)
        for table in ("crosswalk", "extractions", "decisions", "earlier", "later"):
            data = rows(self.bundle, table)[::-1]
            # The optional empty trailer is structural and can be dropped.
            rewrite(self.bundle, table, [{k: r[k] for k in reversed(r) if k} for r in data])
        self.repin()
        other = self.root / "other"
        compare(self.bundle, other)
        render(other)
        a = contents(self.out)
        b = contents(other)
        p = json.loads(a.pop("provenance.json"))
        q = json.loads(b.pop("provenance.json"))
        self.assertNotEqual(p["inputs"].pop("snapshots"), q["inputs"].pop("snapshots"))
        self.assertEqual(p, q)
        self.assertEqual(a, b)

    def test_revised_disposition_changes_only_its_trace_keys(self):
        compare(self.bundle, self.out)
        decisions = rows(self.bundle, "decisions")
        decisions[0]["disposition"] = "Escalate"
        rewrite(self.bundle, "decisions", decisions)
        second = self.root / "other"
        compare(self.bundle, second)
        for a, b in zip(rows(self.out, "traces"), rows(second, "traces"), strict=True):
            self.assertEqual(a["trace_id"] != b["trace_id"], a["decision_id"] == "D1")

    def test_no_overwrite_or_partial_writes(self):
        with self.assertRaises(ValueError):
            compare(self.bundle, self.bundle / "subdir")
        with patch("notice_impact.exports.run", side_effect=ValueError("Stop")):
            with self.assertRaisesRegex(ValueError, "Stop"):
                compare(self.bundle, self.out)
        self.assertFalse(self.out.exists())
        compare(self.bundle, self.out)
        render(self.out)
        prior = contents(self.out)
        with self.assertRaises(FileExistsError):
            compare(self.bundle, self.out)
        with self.assertRaises(FileExistsError):
            render(self.out)
        self.assertEqual(prior, contents(self.out))

    def test_damaged_output_and_modified_summary_fail_before_render(self):
        compare(self.bundle, self.out)
        f = self.out / "summary.json"
        info = json.loads(f.read_bytes())
        info["report_status"]["conflict"] = "<em>Invalid</em>"
        f.write_text(json.dumps(info))
        with self.assertRaisesRegex(ValueError, "verification failed"):
            render(self.out)
        p = self.out / "provenance.json"
        data = json.loads(p.read_bytes())
        data["outputs"][f.name]["sha256"] = sha256(f.read_bytes()).hexdigest()
        p.write_text(json.dumps(data))
        with self.assertRaisesRegex(ValueError, "comparison summary"):
            render(self.out)
        self.assertFalse((self.out / "worklist.html").exists())

    def test_dangerous_spreadsheet_prefixes_and_literal_html(self):
        for value in (
            "=1+1",
            "+Pending",
            "-4",
            "@field",
            "   =test",
            "\ufeff +test",
            "\tvalue",
            "'=a",
        ):
            self.assertEqual(safe(value), "'" + value)
        self.assertNotEqual(safe("=name"), safe("'=name"))
        recs = rows(self.bundle, "extractions")
        recs[0]["field"] = "<strong>literal & untrusted</strong>"
        rewrite(self.bundle, "extractions", recs)
        compare(self.bundle, self.out)
        row = next(r for r in rows(self.out, "worklist") if r["record_id"] == "109")
        self.assertEqual(
            (row["report_id"], row["field"], row["prior_disposition"]),
            ("'=R10", "'@Duration", "'+Pending"),
        )
        render(self.out)
        html = (self.out / "worklist.html").read_text(encoding="utf-8")
        self.assertIn("&lt;strong&gt;literal &amp; untrusted&lt;/strong&gt;", html)
        self.assertNotIn(recs[0]["field"], html)
        self.assertIn("=R10 · @Duration", html)
        self.assertNotIn("<script", html)
        self.assertNotIn('href="http', html)
        self.assertIn("default-src 'none'", html)


class EvidenceTrailTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.bundle = self.root / "data"
        shutil.copytree(EXAMPLES / "evidencetrail", self.bundle)

    def test_only_projected_metadata_can_affect_outputs(self):
        for table in ("crosswalk", "extractions", "decisions"):
            recs = rows(self.bundle, table)
            for r in recs:
                r.update(
                    answer="Synthetic\nanswer, never copied",
                    rationale="No rationale here",
                    reviewer="Reviewer X",
                    notes="Private notes",
                    value="do not copy",
                )
            rewrite(self.bundle, table, recs)
        out = self.root / "test"
        info = compare(self.bundle, out)
        render(out)
        self.assertEqual(contents(out), contents(EXAMPLES / "expected-evidencetrail"))
        self.assertEqual(info["review"]["decisions"], 1)
        self.assertEqual(info["review"]["extractions"], 2)
        decision = next(r for r in rows(out, "worklist") if r["level"] == "decision")
        self.assertEqual(decision["prior_disposition"], "Defer")
        self.assertRegex(decision["decision_id"], r"^ET-[a-f0-9]{64}$")

    def test_mismatched_keys_invalid_choice_and_claimed_status_are_rejected(self):
        source = rows(self.bundle, "decisions")[0]
        for name, value in [
            ("field", "Year"),
            ("left_record_id", "A2"),
            ("choice", "Other"),
            ("status", "Decision recorded"),
            ("report_id", "Z"),
        ]:
            rewrite(self.bundle, "decisions", [{**source, name: value}])
            with self.subTest(column=name), self.assertRaises(ValueError):
                load(self.bundle)

    def test_valid_choice_change_keeps_decision_identity(self):
        d = next(iter(load(self.bundle).decisions.values()))
        for choice in ("Use first reviewer", "Use second reviewer", "Enter a different value"):
            rec = rows(self.bundle, "decisions")[0]
            rewrite(
                self.bundle, "decisions", [{**rec, "choice": choice, "status": "Decision recorded"}]
            )
            current = next(iter(load(self.bundle).decisions.values()))
            self.assertEqual(current.decision_id, d.decision_id)
            self.assertEqual(current.disposition, choice)


if __name__ == "__main__":
    unittest.main()
