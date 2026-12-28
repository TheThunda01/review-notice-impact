"""Check the identifier and input contracts before any join."""

import csv
import io
import json
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
import unittest

from notice_impact.inputs import (
    COLUMNS,
    configuration,
    doi,
    load,
    local_indices,
    notice_day,
    parse_notices,
    pin,
    pmid,
    read_json,
)

DEMO = Path(__file__).resolve().parents[1] / "examples" / "demo"


class IdentifierTests(unittest.TestCase):
    def test_normalize_prefix_case_and_outer_spacing_only(self):
        for text in [
            " https://doi.org/10.99999/ABC ",
            "HTTP://DX.DOI.ORG/10.99999/AbC",
            "doi: 10.99999/abc",
            "10.99999/abc",
        ]:
            self.assertEqual(doi(text), "10.99999/abc")
        self.assertEqual(doi("10.99999/X.(S)"), "10.99999/x.(s)")
        self.assertNotEqual(doi("10.99999/x."), doi("10.99999/x"))
        self.assertEqual(doi("10.99999/abc%20b"), "10.99999/abc%20b")
        for value in [
            "10.99999/abc other",
            "xx10.99999/id",
            "https://not.example/10.99999/x",
            "10.123/short",
        ]:
            with self.assertRaises(ValueError):
                doi(value)

    def test_missing_values_and_pmid_digits(self):
        for value in ("", "Unavailable", "unavailable", " "):
            self.assertEqual(pmid(value), "")
            self.assertEqual(doi(value), "")
        for value in ("0", "00", "000"):
            self.assertEqual(pmid(value), "")
        self.assertEqual(pmid("00102 "), "102")
        for value in ("-1", "12.0", "123 12", "null", "１２"):
            with self.assertRaises(ValueError):
                pmid(value)

    def test_source_date_is_separate_from_notice_day(self):
        for day in ("12/6/2025 0:00", "12/06/2025 12:02:00", "2025-12-06", "12/6/2025"):
            self.assertEqual(notice_day(day), "2025-12-06")
        self.assertEqual(notice_day(""), "")
        with self.assertRaises(ValueError):
            notice_day("2/30/2026")


class SourceTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.case = Path(temp.name) / "bundle"
        shutil.copytree(DEMO, self.case)
        self.meta = self.case / "manifest.json"

    def test_manifest_is_reproducible_and_requires_ordered_iso_dates(self):
        expected = read_json(self.meta)
        actual = pin(self.case, ("2026-01-31", "2026-02-28"), synthetic=True)
        self.assertEqual(actual, expected)
        for day in ("20260131", "2026-02-28", "2026-03-01", "2026-02-30"):
            actual["snapshots"]["earlier"]["source_date"] = day
            self.meta.write_text(json.dumps(actual))
            with self.assertRaises(ValueError):
                configuration(self.case)
        self.meta.write_text('{"format_version": 1, "format_version": 1}')
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            configuration(self.case)

    def test_manifest_type_and_required_headers(self):
        for key, bad in [
            ("format_version", True),
            ("synthetic", "yes"),
            ("index_format", "other"),
            ("snapshots", {}),
        ]:
            m = read_json(DEMO / "manifest.json")
            m[key] = bad
            self.meta.write_text(json.dumps(m))
            with self.assertRaises(ValueError):
                load(self.case)
        for content in (b"", b"x", b"Record ID,RetractionNature\n1,Correction\n", b"\xff"):
            with self.assertRaises(ValueError):
                parse_notices(content, "sample")

    def test_hash_and_rows_are_checked_independently(self):
        m = read_json(self.meta)
        m["snapshots"]["later"]["rows"] += 1
        self.meta.write_text(json.dumps(m))
        with self.assertRaisesRegex(ValueError, "row count"):
            load(self.case)
        (self.case / "earlier.csv").write_bytes((self.case / "earlier.csv").read_bytes() + b"\n")
        with self.assertRaisesRegex(ValueError, "SHA-256"):
            load(self.case)

    def test_crossref_empty_trailer_and_no_trailer_agree(self):
        raw = (self.case / "earlier.csv").read_bytes()
        records = list(csv.reader(io.StringIO(raw.decode())))
        self.assertEqual(records[0], list(COLUMNS) + [""])
        output = io.StringIO()
        csv.writer(output).writerows(
            [list(reversed(row[:-1])) for row in records[:1] + records[1:][::-1]]
        )
        self.assertEqual(
            parse_notices(raw, "a"), parse_notices(output.getvalue().encode("utf-8-sig"), "b")
        )

    def test_duplicate_id_and_malformed_rows(self):
        raw = (self.case / "earlier.csv").read_text()
        header, row = raw.splitlines()[:2]
        for body in [
            row + "\n" + row,
            row.split(",", 1)[0],
            row + "nonempty",
            row.replace("Correction", "Unknown"),
            row.replace("1/16/2024", "13/16/2024"),
            row.replace("10.99999/demo.a", "invalid"),
            row.replace("100,", " ,", 1),
            row.replace("101,", "bad,"),
            row.replace("example", "bad\0value"),
        ]:
            with self.subTest(row=body), self.assertRaises(ValueError):
                parse_notices((header + "\n" + body + "\n").encode(), "test")
        with self.assertRaises(csv.Error):
            parse_notices((header + '\n1,"missing end').encode(), "test")

    def test_unmatched_and_duplicate_local_keys_fail_before_matching(self):
        for filename, extra in [
            ("crosswalk", "R01,S1,,0"),
            ("extractions", "NEW,R00,Year"),
            ("extractions", "E4,R01,Year"),
            ("extractions", "NEW,R01,Setting"),
            ("decisions", "D1,E3,Keep"),
            ("decisions", "NEW,absent,Keep"),
            ("decisions", "NEW,E2,"),
        ]:
            p = self.case / (filename + ".csv")
            original = p.read_bytes()
            p.write_bytes(original + (extra + "\n").encode())
            with self.subTest(record=extra), self.assertRaises(ValueError):
                local_indices(self.case, "generic")
            p.write_bytes(original)

    def test_preflight_counts_reports_fields_and_shared_ids(self):
        d = load(self.case).diagnostics()
        self.assertEqual(d["shared_identifiers"], {"doi": 1, "pmid": 0})
        self.assertEqual(d["reports_without_id"], 1)
        self.assertEqual(d["reports_without_extractions"], 5)
        self.assertEqual(d["extractions_without_decisions"], 3)
        self.assertEqual(
            [d["indices"][k]["rows"] for k in ("crosswalk", "extractions", "decisions")], [12, 8, 6]
        )
