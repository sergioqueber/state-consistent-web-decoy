import csv
import json
import runpy
import subprocess
from concurrent.futures import ThreadPoolExecutor
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
SCORE = runpy.run_path(str(ROOT / "score-behavioural-study.py"))
RUNNER = runpy.run_path(str(ROOT / "fingerprint_runner.py"))
SUMMARIZE = runpy.run_path(str(ROOT / "summarize-fingerprint-configurations.py"))


class BehaviouralCompletenessTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.ab = self.root / "ab"
        self.c = self.root / "c"
        self.ab.mkdir()
        self.c.mkdir()
        self.traces = {
            path: [self.observation(slot) for slot in sorted(planned)]
            for path, planned in SCORE["expected_traces"](self.ab, self.c)
        }

    def observation(self, slot):
        row = dict(zip(SCORE["SLOT_FIELDS"], slot))
        edition = SCORE["edition_expected"](row["scenario"], row["site"], row["phase"])
        if row["role"] == "bookmark":
            edition = 1
        return dict(row, status=200, edition=edition, text=f"Edition {edition}", jar={}, sha256=str(edition))

    def run_scorer(self):
        for path, rows in self.traces.items():
            path.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
        out = self.root / "report"
        result = SCORE["main"](self.ab, self.c, out)
        report = json.loads((out / "completeness.json").read_text())
        self.assertEqual((out / "behaviour-metrics.json").exists(), result == 0)
        return result, report, out

    def test_complete_run(self):
        result, report, _ = self.run_scorer()
        self.assertEqual(result, 0)
        self.assertEqual(report["status"], "complete")
        self.assertEqual([r["expected"] for r in report["traces"]], [3288, 60, 60])
        self.assertEqual([r["observed"] for r in report["traces"]], [3288, 60, 60])

    def test_missing_configuration_and_phase(self):
        path = self.ab / "ab-requests.jsonl"
        self.traces[path] = [r for r in self.traces[path] if r["config"] != "B" and r["phase"] != "middle"]
        self.traces.pop(self.c / "c-restarted.jsonl")
        result, report, _ = self.run_scorer()
        self.assertEqual(result, 1)
        self.assertIn("B", {r["config"] for r in report["traces"][0]["missing"]})
        self.assertIn("middle", {r["phase"] for r in report["traces"][0]["missing"]})
        self.assertFalse(report["traces"][2]["present"])
        self.assertEqual(len(report["traces"][2]["missing"]), 60)

    def test_individual_missing_and_unexpected_slots(self):
        rows = self.traces[self.ab / "ab-requests.jsonl"]
        missing = rows.pop(0)
        rows.append(dict(missing, visitor="not-planned", path="/other"))
        result, report, _ = self.run_scorer()
        self.assertEqual(result, 1)
        expected = {field: missing[field] for field in SCORE["SLOT_FIELDS"]}
        self.assertEqual(report["traces"][0]["missing"], [expected])
        self.assertEqual(report["traces"][0]["unexpected"], [dict(expected, visitor="not-planned", path="/other")])

    def test_empty_traces(self):
        self.traces = dict.fromkeys(self.traces, [])
        result, report, _ = self.run_scorer()
        self.assertEqual(result, 1)
        self.assertEqual(sum(len(trace["missing"]) for trace in report["traces"]), 3408)

    def test_one_correct_observation_cannot_produce_perfect_score(self):
        path = self.ab / "ab-requests.jsonl"
        first = self.traces[path][0]
        self.traces = dict.fromkeys(self.traces, [])
        self.traces[path] = [first]
        result, report, out = self.run_scorer()
        self.assertEqual(result, 1)
        self.assertEqual(report["status"], "incomplete")
        self.assertEqual(report["traces"][0]["observed"], 1)
        self.assertFalse((out / "behaviour-comparison.csv").exists())

    def test_duplicate_invalidates_otherwise_complete_run(self):
        rows = self.traces[self.ab / "ab-requests.jsonl"]
        rows.append(rows[0])
        result, report, _ = self.run_scorer()
        self.assertEqual(result, 1)
        self.assertEqual(report["traces"][0]["duplicates"][0]["count"], 2)
        self.assertFalse(report["traces"][0]["missing"])

    def test_bad_response_remains_an_observation(self):
        rows = self.traces[self.ab / "ab-requests.jsonl"]
        row = next(r for r in rows if r["config"] == "A" and r["site"] == "snare" and r["role"] == "current")
        row["status"] = 500
        result, report, out = self.run_scorer()
        self.assertEqual(result, 0)
        self.assertFalse(report["traces"][0]["missing"])
        metrics = json.loads((out / "behaviour-metrics.json").read_text())
        group = next(r for r in metrics if all(r[k] == row[k] for k in ("config", "site", "scenario")))
        self.assertEqual(group["expected_content"]["count"], 71)
        self.assertEqual(group["expected_content"]["total"], 72)


class HoneydetVerdictTests(unittest.TestCase):
    reply = "\x1b[32m[Debug] Full Response received: HTTP/1.1 200 OK\x1b[0m\nContent-Type: text/html\n"
    negative = '[{"Host":"reference","Port":80,"IsHoneypot":false,"HoneypotType":""}]'

    def verdict(self, log, exit_code=0):
        return RUNNER["parse_honeydet"](log, "", exit_code)

    def test_explicit_positive(self):
        report = '[{"Host":"snare","Port":80,"IsHoneypot":true,"HoneypotType":"snare-tanner-sess-uuid-cookie"}]'
        self.assertEqual(self.verdict(self.reply + report), ("matched", ["200"]))

    def test_explicit_negative(self):
        for evidence in ("[Debug] Regex match result: false", "[Debug] Comparing string: Response contains Output? false"):
            self.assertEqual(self.verdict(self.reply + evidence + "\n" + self.negative + "\n"), ("no_match", ["200"]))

    def test_http_without_sufficient_verdict(self):
        for tail in ("", "[]", "null", "[{", '[{"IsHoneypot":"false"}]', self.negative):
            with self.subTest(tail=tail):
                self.assertEqual(self.verdict(self.reply + tail), ("inconclusive", ["200"]))

    def test_transport_timeout_overrides_fallback_negative(self):
        output = self.reply + "[Debug] Error reading response: read tcp: i/o timeout\n" + self.negative
        self.assertEqual(self.verdict(output), ("failed", ["200"]))
        self.assertEqual(self.verdict("", 1), ("failed", []))
        refused = "[Debug] Unable to connect to host reference:80: connection refused\n"
        self.assertEqual(self.verdict(refused + self.negative), ("failed", []))

    def test_process_timeout_is_archived_in_csv(self):
        with TemporaryDirectory() as temp:
            path = Path(temp)
            honey = RUNNER["honey"]
            with patch.dict(honey.__globals__, {"docker": lambda *a, **k: self.timeout()}):
                row = honey(path, path, "before", "reference", "nginx", 430, "")
            RUNNER["write_observations"](path, [row])
            with (path / "observations.csv").open(newline="", encoding="utf-8") as handle:
                self.assertEqual(next(csv.DictReader(handle))["status"], "failed")
            self.assertIn("timed out", (path / row["log"]).with_suffix(".stderr").read_text())

    def timeout(self):
        raise subprocess.TimeoutExpired(["docker"], 1, output=self.reply.encode())

    def test_control_denominator_excludes_uncertain_outcomes(self):
        counts = SUMMARIZE["verdict_counts"]([{"status": s} for s in ("matched", "no_match", "inconclusive", "failed")])
        self.assertEqual(counts, {"matches": 1, "no_matches": 1, "completed": 2, "inconclusive": 1, "failed": 1})

    def test_nuclei_jsonl_is_bound_to_template_and_target(self):
        parser = RUNNER["parse_nuclei"]
        log = "Templates loaded for current scan: 1\nHTTP/1.1 200 OK\n"
        target = "http://snare:8000"
        finding = {"template-id": "sample", "host": "snare", "url": target,
                   "matched-at": target + "/"}
        self.assertEqual(parser(json.dumps(finding), log, 0, "sample", target)[0], "matched")
        self.assertEqual(parser(json.dumps(dict(finding, url="/" + target)), log, 0, "sample", target)[0],
                         "matched")
        for bad in ([], {"url": target}, dict(finding, **{"template-id": "other"}),
                    dict(finding, **{"matched-at": "http://other:8000/"}), dict(finding, host="other"),
                    dict(finding, url="http://snare/"), dict(finding, url="http://snare:bad/"),
                    dict(finding, url="/http://other:8000")):
            with self.subTest(bad=bad):
                self.assertEqual(parser(json.dumps(bad), log, 0, "sample", target)[0], "inconclusive")
        for output in ("not JSON", json.dumps(finding) + "\n{"):
            self.assertEqual(parser(output, log, 0, "sample", target)[0], "inconclusive")
            self.assertEqual(parser(output, log, 124, "sample", target)[0], "failed")

    def test_normalised_published_nuclei_probe_is_inconclusive(self):
        rule = "snare-honeypot-detection"
        log = "Templates loaded for current scan: 1\nGET / HTTP/1.1\nHTTP/1.1 200 OK\n"
        log += "[INF] Scan completed in 1.0 seconds. No results found.\n"
        self.assertEqual(RUNNER["parse_nuclei"]("", log, 0, rule, "http://snare")[0], "inconclusive")
        self.assertEqual(RUNNER["parse_nuclei"]("", log, 0, "other-rule", "http://snare")[0], "no_match")

    def test_nuclei_timeout_is_archived_without_losing_other_checks(self):
        nuclei = RUNNER["nuclei"]
        runner = nuclei.__globals__

        def fake_docker(*args, **kwargs):
            if args[0] == "rm":
                return subprocess.CompletedProcess(args, 0, "", "")
            if "http://timeout-app:8000" in args:
                raise subprocess.TimeoutExpired(args, 2, output=b'{"unfinished":',
                                                stderr=b"HTTP/1.1 200 OK\npartial")
            return subprocess.CompletedProcess(args, 0, "", "Templates loaded for current scan: 1\nHTTP/1.1 200 OK\n[INF] Scan completed in 1 seconds. No results found.\n")

        with TemporaryDirectory() as temp, patch.dict(runner, {"docker": fake_docker}):
            root = Path(temp)
            template = root / "rule.yaml"
            template.write_text("id: sample\n", encoding="utf-8")
            with ThreadPoolExecutor(max_workers=1) as pool:
                jobs = {pool.submit(nuclei, root, template, "middle", site, "direct"): site
                        for site in ("before-timeout", "timeout", "after-timeout")}
                rows = []
                RUNNER["collect_checks"](root, jobs, rows)
            with (root / "observations.csv").open(newline="", encoding="utf-8") as handle:
                saved = {row["site"]: row for row in csv.DictReader(handle)}
            self.assertEqual({name: row["status"] for name, row in saved.items()},
                             {"before-timeout": "no_match", "timeout": "failed", "after-timeout": "no_match"})
            failed = saved["timeout"]
            self.assertEqual((failed["configuration"], failed["phase"], failed["rule"], failed["exit"]),
                             ("B", "middle", "sample", "124"))
            self.assertIn("timed out after 2 seconds", failed["reason"])
            self.assertIn("partial", (root / failed["log"]).read_text())
            self.assertEqual((root / failed["log"]).with_suffix(".stdout").read_text(), '{"unfinished":')
            self.assertEqual(SUMMARIZE["verdict_counts"](saved.values())["no_matches"], 2)

    def test_unexpected_error_preserves_other_completed_rows(self):
        def broken():
            raise RuntimeError("collector crashed")

        with TemporaryDirectory() as temp, ThreadPoolExecutor(max_workers=1) as pool:
            root = Path(temp)
            first = pool.submit(lambda: {"site": "first", "status": "matched"})
            error = pool.submit(broken)
            later = pool.submit(lambda: {"site": "later", "status": "no_match"})
            with self.assertRaisesRegex(RuntimeError, "collector error"):
                RUNNER["collect_checks"](root, {first: "first", error: "broken", later: "later"}, [])
            with (root / "observations.csv").open(newline="", encoding="utf-8") as handle:
                self.assertEqual({row["site"] for row in csv.DictReader(handle)}, {"first", "later"})
            self.assertIn("collector crashed", (root / "collector-errors.jsonl").read_text())
