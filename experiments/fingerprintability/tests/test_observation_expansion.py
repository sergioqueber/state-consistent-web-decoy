import hashlib
import json
import runpy
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from observation_report import FIELDS, compare_http, plan, validate
from technology_observer import classify
from lab.provenance import code_digest

REPORT = runpy.run_path(str(ROOT / "run-observation-expansion.py"))["write_report"]


class TechnologyTests(unittest.TestCase):
    nmap = """<nmaprun><host><status state="up"/><ports><port protocol="tcp" portid="80">
        <state state="open"/><service name="http" product="nginx" version="1.28.3" method="probed"/>
        </port></ports></host><runstats><finished exit="success"/></runstats></nmaprun>"""
    whatweb = '[{"target":"http://reference/","http_status":200,"plugins":{"HTTPServer":{"string":["nginx"]}}}]'

    def classify(self, tool, raw, stderr="", code=0):
        with TemporaryDirectory() as temp:
            path = Path(temp) / "raw"
            path.write_text(raw, encoding="utf-8")
            return classify(tool, path, stderr, code)

    def test_extracts_nmap_service_and_versions(self):
        self.assertEqual(self.classify("Nmap", self.nmap), ("completed", ["1.28.3", "http", "nginx"]))
        self.assertEqual(self.classify("Nmap", self.nmap.replace('method="probed"', 'method="table"')),
                         ("inconclusive", []))

    def test_extracts_whatweb_technology(self):
        self.assertEqual(self.classify("WhatWeb", self.whatweb), ("completed", ["HTTPServer", "nginx"]))
        self.assertEqual(self.classify("WhatWeb", "[]"), ("inconclusive", []))

    def test_failures_override_output(self):
        self.assertEqual(self.classify("Nmap", self.nmap, code=2), ("failed", []))
        self.assertEqual(self.classify("Nmap", self.nmap.replace("<host>", '<host timedout="true">')),
                         ("failed", []))
        self.assertEqual(self.classify("WhatWeb", self.whatweb, stderr="Connection refused"), ("failed", []))
        self.assertEqual(self.classify("WhatWeb", '[{"error":"unavailable"}]'), ("failed", []))

    def test_incomplete_output_is_inconclusive(self):
        self.assertEqual(self.classify("Nmap", "<nmaprun>"), ("inconclusive", []))
        self.assertEqual(self.classify("WhatWeb", '[{"plugins":{}}]'), ("inconclusive", []))


class ObservationTests(unittest.TestCase):
    def test_digest_uses_platform_independent_relative_paths(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            entrypoint = root / "start"
            entrypoint.write_bytes(b"entry")
            package = root / "package"
            (package / "nested").mkdir(parents=True)
            (package / "nested" / "module.py").write_bytes(b"source")
            expected = hashlib.sha256(
                b"entrypoint\0" + hashlib.sha256(b"entry").digest()
                + b"nested/module.py\0" + hashlib.sha256(b"source").digest()
            ).hexdigest()
            self.assertEqual(code_digest(package, entrypoint), expected)

    def check(self, rows, name):
        return next(r for r in compare_http(rows, "A", "reference", "middle") if r["check"] == name)

    def test_legitimate_head_rejection_and_status_difference(self):
        get = dict(observation="home-initial", status="completed", http_status=200)
        head = dict(observation="home-head", status="completed", http_status=405,
                    body_bytes=0, allow=["GET, OPTIONS"])
        self.assertEqual(self.check([get, head], "get-head")["outcome"], "inapplicable")
        self.assertEqual(self.check([get, dict(head, http_status=200)], "get-head")["outcome"], "consistent")
        self.assertEqual(self.check([get, dict(head, http_status=404)], "get-head")["outcome"], "inconsistent")

    def test_equal_error_and_cookie_overlap_are_descriptive(self):
        left = dict(observation="missing-one", status="completed", http_status=404, error_hr=["<hr>"], body_sha256="same")
        right = dict(left, observation="missing-two")
        self.assertEqual(self.check([left, right], "error-serialization")["outcome"], "observed")
        first = dict(observation="home-initial", status="completed", cookies={"visitor": "token"})
        returning = dict(first, observation="home-returning")
        fresh = dict(first, observation="home-fresh", cookies={"visitor": "other"})
        self.assertEqual(self.check([first, returning, fresh], "cookie-continuity")["observed"],
                         {"initial_names": ["visitor"], "retained": ["visitor"], "fresh_overlap": []})

    def test_publication_compares_plan_and_distinguishes_errors(self):
        home = dict(observation="home-initial", status="completed", edition=2)
        notes = dict(home, observation="notes")
        bookmark = dict(home, observation="historical", edition=1)
        self.assertEqual(self.check([home, notes, bookmark], "publication-editions")["outcome"], "consistent")
        self.assertEqual(self.check([home, notes], "publication-editions")["outcome"], "missing")
        self.assertEqual(self.check([home, notes, dict(bookmark, status="failed")], "publication-editions")["outcome"], "failed")

    def test_missing_and_duplicate_slots_block_reporting(self):
        expected = list(plan("technology", ("A", "B", "C"), False))
        rows = [dict(zip(FIELDS, s), status="completed") for s in expected]
        self.assertEqual(len(expected), 80)
        self.assertTrue(validate(expected, rows)["complete"])
        incomplete = [*rows[1:], rows[-1]]
        result = validate(expected, incomplete)
        self.assertEqual(len(result["missing"]), 1)
        self.assertEqual(len(result["duplicates"]), 1)
        with TemporaryDirectory() as temp:
            root = Path(temp)
            self.assertFalse(REPORT(root, "technology", expected, incomplete))
            self.assertFalse(json.loads((root / "completeness.json").read_text())["complete"])
            self.assertNotIn("| Config", (root / "report.md").read_text())
