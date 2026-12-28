"""Exercise the command boundary and both complete frozen examples."""

import json
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = ROOT / "examples"
GUARD = """
import runpy
import sys
def guard(event, args):
    if event.startswith(("socket.", "urllib.", "http.client.", "subprocess.", "os.exec", "os.spawn",
                         "os.posix_spawn", "os.system")):
        print("BLOCKED EXTERNAL OPERATION", event, file=sys.stderr)
        raise RuntimeError("Unexpected network or process access.")
sys.addaudithook(guard)
runpy.run_module("notice_impact", run_name="__main__", alter_sys=True)
"""


def files(root):
    return {p.name: p.read_bytes() for p in root.iterdir()}


class Commands(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def invoke(self, *args, code=0):
        result = subprocess.run(
            [sys.executable, "-E", "-S", "-B", "-X", "utf8", "-c", GUARD, *map(str, args)],
            cwd=ROOT,
            capture_output=True,
            encoding="utf-8",
            timeout=30,
            check=False,
        )
        self.assertNotIn("BLOCKED EXTERNAL OPERATION", result.stderr)
        self.assertNotIn("Traceback", result.stderr)
        self.assertEqual(result.returncode, code, result.stderr)
        return result.stdout

    def test_both_three_command_examples_without_site_network_or_subprocesses(self):
        for name in ("demo", "evidencetrail"):
            with self.subTest(example=name):
                data = EXAMPLES / name
                expected = EXAMPLES / ("expected-" + name)
                out = self.root / name
                before = files(data)
                diagnostics = json.loads(self.invoke("validate", data))
                self.assertTrue(diagnostics["synthetic"])
                self.assertFalse(diagnostics["source_unavailable"])
                counts = json.loads(self.invoke("compare", data, "--output", out))
                self.assertEqual(counts, json.loads((expected / "summary.json").read_bytes()))
                self.assertIn("Created worklist.html", self.invoke("render", out))
                self.assertEqual(len(files(out)), 8)
                self.assertEqual(files(out), files(expected))
                self.assertEqual(files(data), before)

    def test_manifest_command_never_updates_inputs(self):
        src = EXAMPLES / "evidencetrail"
        original = files(src)
        m = json.loads(
            self.invoke(
                "manifest",
                src,
                "--earlier-date",
                "2026-01-31",
                "--later-date",
                "2026-02-28",
                "--synthetic",
                "--index-format",
                "evidencetrail",
            )
        )
        self.assertEqual(m, json.loads(original["manifest.json"]))
        self.assertEqual(files(src), original)

    def test_missing_later_source_is_an_explicit_nonzero_outcome(self):
        src = self.root / "example"
        shutil.copytree(EXAMPLES / "demo", src)
        (src / "later.csv").unlink()
        out = self.root / "out"
        self.assertEqual(
            json.loads(self.invoke("validate", src, code=3))["source_unavailable"], ["later"]
        )
        report = json.loads(self.invoke("compare", src, "--output", out, code=3))
        self.assertIsNone(report["notice_changes"])
        self.invoke("render", out)
        page = (out / "worklist.html").read_text(encoding="utf-8")
        self.assertIn("Comparison unavailable", page)
        self.assertNotIn("0 review tasks", page)

    def test_zero_actions_leave_coverage_warning(self):
        src = self.root / "example"
        shutil.copytree(EXAMPLES / "evidencetrail", src)
        (src / "crosswalk.csv").write_bytes(b"report_id,doi,pmid\nDEMO-01,,0\n")
        out = self.root / "out"
        counts = json.loads(self.invoke("compare", src, "--output", out))
        self.assertEqual(counts["review"]["tasks"], 0)
        self.assertEqual(counts["report_status"]["missing_id"], 1)
        self.invoke("render", out)
        self.assertIn(
            "incomplete source coverage", (out / "worklist.html").read_text(encoding="utf-8")
        )

    def test_bad_bundle_unsupported_option_and_changed_output(self):
        src = self.root / "example"
        shutil.copytree(EXAMPLES / "demo", src)
        out = self.root / "out"
        self.invoke("compare", src, "--output", out, "--overwrite", code=2)
        self.assertFalse(out.exists())
        self.invoke("compare", src, "--output", out)
        self.invoke("compare", src, "--output", out, code=2)
        (out / "responses.csv").write_bytes(b"changed")
        self.invoke("render", out, code=2)
        self.assertFalse((out / "worklist.html").exists())
        (src / "earlier.csv").write_bytes(b"changed")
        self.invoke("compare", src, "--output", self.root / "extra", code=2)
        self.assertFalse((self.root / "extra").exists())

    def test_aggregate_accounting_without_external_data(self):
        # Arithmetic checks only. The separate SQLite verifier needs the two pinned public files.
        data = json.loads((ROOT / "studies/notice-dates/summary.json").read_bytes())
        a, b = (data["snapshots"][name] for name in ("earlier", "later"))
        changes = data["changes"]
        additions = data["new_records"]
        same_keys = changes["unchanged"] + changes["changed"]
        self.assertEqual(a["records"], same_keys + changes["disappeared"])
        self.assertEqual(b["records"], same_keys + changes["new"])
        for source in (a, b):
            self.assertEqual(source["records"], sum(source["original_identifiers"].values()))
        self.assertEqual(changes["new"], sum(additions["stated_years"].values()))
        self.assertEqual(changes["new"], sum(additions["types"].values()))
        self.assertEqual(additions["before_earlier_snapshot"], changes["new"])
        self.assertLess(additions["latest_notice_date"], a["source_date"])
        self.assertEqual(additions["dated_later_snapshot"], 0)


if __name__ == "__main__":
    unittest.main()
