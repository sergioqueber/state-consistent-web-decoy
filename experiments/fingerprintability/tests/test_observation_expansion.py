import hashlib
import io
import json
import runpy
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from email.message import Message
from http.client import HTTPResponse
from http.cookiejar import CookieJar
from types import SimpleNamespace
from unittest.mock import Mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from observation_report import FIELDS, compare_http, plan, validate
from http_observer import cookie_changes, response_cookies, run
from technology_observer import classify
from lab.provenance import code_digest

OBSERVATION_RUNNER = runpy.run_path(str(ROOT / "run-observation-expansion.py"))
REPORT = OBSERVATION_RUNNER["write_report"]
COLLECT_HTTP = OBSERVATION_RUNNER["collect_http"]
TARGETED = runpy.run_path(str(ROOT / "targeted" / "probe.py"))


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
    def test_truncated_http_responses_do_not_interrupt_probes(self):
        complete = b"Content-Length: 2\r\n\r\nok"
        truncated = (b"Transfer-Encoding: chunked\r\n\r\n2\r\no", b"Content-Length: 2\r\n\r\no")

        def response(framing):
            wire = b"HTTP/1.1 200 OK\r\nContent-Type: text/plain\r\n" + framing
            reply = HTTPResponse(SimpleNamespace(makefile=lambda *_: io.BytesIO(wire)))
            reply.begin()
            return reply

        for middle in truncated:
            with self.subTest(framing=middle):
                client = Mock()
                client.open.side_effect = [response(framing) for framing in (complete, middle, complete)]
                probes = [("probe-" + str(i), "GET", "/", "returning") for i in range(3)]
                with patch.dict(run.__globals__, dict(browser=lambda: (client, CookieJar()), probes=lambda _: probes)):
                    rows = list(run("A", "http://reference"))
                self.assertEqual([row["status"] for row in rows], ["completed", "failed", "completed"])
                self.assertNotIn("body_sha256", rows[1])

                observe = TARGETED["observe"]
                client.open.side_effect = [response(framing) for framing in (complete, middle, complete)]
                with TemporaryDirectory() as temp, patch.dict(
                    observe.__globals__, dict(build_opener=lambda *args: client, Path=lambda _: Path(temp))
                ):
                    rows = [observe("http://reference", "GET", "/", str(i)) for i in range(3)]
                self.assertEqual([row["execution"] for row in rows], ["completed", "failed", "completed"])
                self.assertNotIn("body_sha256", rows[1])

    def test_teardown_removes_only_the_observation_project_volumes_after_archiving(self):
        exercise = OBSERVATION_RUNNER["exercise"]
        for config, suffix, site in (("A", "ab", "reference"), ("C", "c", "nginx-control")):
            with self.subTest(configuration=config), TemporaryDirectory() as temp:
                root = Path(temp)
                output = root / "observation-http-test"
                output.mkdir()
                rows = []
                teardown = []

                def docker(*args, **kwargs):
                    if "down" in args:
                        self.assertTrue((output / suffix / "provenance.json").is_file())
                        self.assertIn("completed", (output / "observations.jsonl").read_text())
                        teardown.append(args)
                    stdout = "true" if args[0] == "network" else ""
                    return subprocess.CompletedProcess(args, 0, stdout, "")

                with patch.dict(exercise.__globals__, dict(
                    SITES={"A": ("reference",), "C": ("nginx-control",)}, docker=docker,
                    start_stock=Mock(), prepare_lab_images=Mock(), apply_lifecycle=Mock(),
                    collect_http=lambda *args: [{"status": "completed"}],
                    save_provenance=lambda path, *_args, **_kwargs: path.write_text("{}"),
                )):
                    exercise(output, "http", (config,), True, rows)

                self.assertEqual(rows[0]["site"], site)
                self.assertEqual(len(teardown), 1)
                self.assertEqual(teardown[0][:3], ("compose", "-p", f"fingerprint-observe-http-{suffix}-test"))
                self.assertEqual(teardown[0][-2:], ("down", "--volumes"))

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
        observed = self.check([get, dict(head, http_status=200, body_bytes=5, content_length="25")], "get-head")
        self.assertEqual(observed["outcome"], "consistent")
        self.assertEqual(observed["observed"]["head_client_delivered_bytes"], 5)
        self.assertEqual(observed["observed"]["content_length"], [None, "25"])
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
        home = dict(observation="home-initial", status="completed", edition=2, http_status=200, page_text="Edition 2")
        notes = dict(home, observation="notes")
        bookmark = dict(home, observation="historical", edition=1)
        self.assertEqual(self.check([home, notes, bookmark], "publication-schedule")["outcome"], "consistent")
        self.assertEqual(self.check([home, notes], "publication-schedule")["outcome"], "missing")
        self.assertEqual(self.check([home, notes, dict(bookmark, status="failed")], "publication-schedule")["outcome"], "failed")
        genuine = [home, notes, bookmark]
        frozen = [dict(home, edition=1, page_text="Edition 1"), dict(notes, edition=1, page_text="Edition 1"), bookmark]
        checks = {r["check"]: r["outcome"] for r in compare_http(frozen, "B", "snare", "middle", genuine)}
        self.assertEqual(checks["publication-schedule"], "consistent")
        self.assertEqual(checks["reference-publication-agreement"], "inconsistent")
        for observed, expected_result in ((genuine, "consistent"),
            ([dict(home, http_status=302), notes, bookmark], "inconclusive")):
            checks = {r["check"]: r["outcome"] for r in compare_http(observed, "B", "extended", "middle", genuine)}
            self.assertEqual(checks["reference-publication-agreement"], expected_result)

    def test_cookie_attributes_are_separate_from_jar_retention(self):
        headers = Message()
        headers.add_header("Set-Cookie", "visitor=secret; Path=/; Domain=lab.test; HttpOnly; Secure; SameSite=Lax; Max-Age=30")
        issued, unparsed = response_cookies(headers)
        self.assertEqual(unparsed, 0)
        self.assertEqual(issued[0]["name"], "visitor")
        self.assertEqual(issued[0]["max_age"], "30")
        self.assertEqual(issued[0]["samesite"], "Lax")
        self.assertTrue(issued[0]["httponly"] and issued[0]["secure"])
        self.assertNotIn("secret", json.dumps(issued))
        key = ("visitor", "lab.test", "/")
        before = {key: ("old-hash", 100)}
        for after, action in ((before, "retained"), ({key: ("old-hash", 120)}, "renewed"),
                              ({key: ("new-hash", 100)}, "replaced"), ({}, "removed")):
            self.assertEqual(cookie_changes(before, after)[0]["action"], action)

    def test_malformed_observations_never_count_as_success(self):
        slot = ("A", "before", "snare", "home-head")
        row = dict(zip(FIELDS, slot), status="completed", exit=0, method="HEAD", path="/",
                   visitor="independent", elapsed_ms=1, http_status=200, body_bytes=0,
                   body_sha256="a"*64, body_limit_exceeded=False, edition=None, saved_edition=None,
                   page_text="", preview_contains_input=None, server=[], allow=[], location=[],
                   content_type=None, content_length=None, header_order=[], error_hr=[], cookies={},
                   set_cookies=[], unparsed_set_cookies=0, cookie_changes=[])
        self.assertTrue(validate([slot], [row])["complete"])
        for change in (dict(status="unknown"), dict(exit=23), dict(method="GET"), dict(path="/notes"),
                       dict(visitor="fresh"), dict(http_status="200"), dict(set_cookies=[{}])):
            report = validate([slot], [dict(row, **change)])
            self.assertFalse(report["complete"])
            self.assertEqual(report["valid_observations"], 0)
            self.assertFalse(report["execution_counts"])
            self.assertEqual(len(report["malformed"]), 1)

    def test_invalid_technology_evidence_is_malformed(self):
        for tool, evidence in (("Nmap", {"services": [{"name": "http", "method": "table"}]}),
                               ("Nmap", {"host_timeout": False, "services": [{"name": "ssh", "method": "probed"}]}),
                               ("WhatWeb", {"http_status": "200", "plugins": ["HTTPServer"]})):
            slot = ("A", "before", "snare", tool)
            row = dict(zip(FIELDS, slot), status="completed", exit=0,
                       coverage="technology", labels=["http"], evidence=evidence)
            report = validate([slot], [row])
            self.assertFalse(report["complete"])
            self.assertEqual(report["valid_observations"], 0)

    def test_nonzero_collector_exit_does_not_promote_partial_output(self):
        partial = '{"observation":"home-initial","status":"completed"}\n{'
        result = subprocess.CompletedProcess([], 124, partial, "timeout")
        with TemporaryDirectory() as temp, patch.dict(COLLECT_HTTP.__globals__, {
            "run_detector": lambda *args: (result, "timed out"),
        }):
            rows = COLLECT_HTTP(Path(temp), "partial", "image", "A", "network", "snare", 80)
            self.assertEqual(rows[0]["status"], "failed")
            self.assertEqual(rows[0]["error"], "timed out")
            self.assertEqual(rows[1]["collector_line"], 2)
            self.assertIn("collector_error", rows[2])

    def test_missing_and_duplicate_slots_block_reporting(self):
        expected = list(plan("technology", ("A", "B", "C"), False))
        rows = [dict(zip(FIELDS, s), status="failed", exit=1, coverage="technology",
                     labels=[], evidence={}) for s in expected]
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
