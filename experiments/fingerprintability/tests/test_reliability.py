import csv
import hashlib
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
EXPANSION = runpy.run_path(str(ROOT / "run-fingerprint-expansion.py"))
EXPANSION_SUMMARY = runpy.run_path(str(ROOT / "summarize-fingerprint-expansion.py"))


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
        text = f"Edition {edition}"
        return dict(row, status=200, edition=edition, text=text, jar={}, sha256=hashlib.sha256(text.encode()).hexdigest())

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
        self.assertEqual(group["transport_failures"], 0)

    def test_invalid_response_evidence_prevents_scoring(self):
        rows = self.traces[self.ab / "ab-requests.jsonl"]
        rows = [r for r in rows if r["config"] == "A" and r["site"] == "snare"
                and r["scenario"] == "steady" and r["visitor"] == "return-0" and r["role"] == "current"]
        for row in rows:
            row.pop("sha256")  # Even equal statuses across restart do not prove preservation.
        bad = ({"sha256": "z" * 64}, {"edition": []}, {"edition": True}, {"status": "200"},
               {"status": True}, {"status": 600}, {"status": None}, {"text": []}, {"jar": {"cookie": []}})
        trace = self.traces[self.ab / "ab-requests.jsonl"]
        for row, fields in zip(trace, bad):
            row.update(fields)
        result, report, out = self.run_scorer()
        self.assertEqual(result, 1)
        self.assertEqual(len(report["traces"][0]["malformed"]), len(rows) + len(bad))
        self.assertFalse((out / "behaviour-metrics.json").exists())

    def test_transport_failure_has_a_slot_but_no_response_evidence(self):
        rows = self.traces[self.c / "c-restarted.jsonl"]
        row = next(r for r in rows if r["visitor"] == "return-0")
        row.update(status=None, edition=None, text=None, error="connection reset")
        row.pop("sha256")
        result, report, out = self.run_scorer()
        self.assertEqual(result, 0)
        self.assertEqual(report["status"], "complete")
        metrics = json.loads((out / "behaviour-metrics.json").read_text())
        group = next(r for r in metrics if r["config"] == "C" and r["site"] == row["site"])
        self.assertEqual(group["transport_failures"], 1)
        self.assertEqual(group["restart_representation_preservation"]["count"], 5)
        self.assertEqual(group["restart_representation_preservation"]["total"], 6)


class SignatureCheckpointTests(unittest.TestCase):
    def test_metadata_survives_collector_failure_and_tracks_phase_progress(self):
        main = EXPANSION["main"]
        for broken_phase, finished in (("before", []), ("middle", ["before"]),
                                       (None, ["before", "middle", "restarted"])):
            with self.subTest(broken_phase=broken_phase), TemporaryDirectory() as temp:
                root = Path(temp)

                def prepare(output):
                    rules = output / "rules"
                    rules.mkdir(parents=True)
                    template = rules / "sample.yaml"
                    template.write_bytes(b"id: sample\n")
                    return rules, [template]

                def docker(*args, **kwargs):
                    if "ps" in args:
                        stdout = args[-1]
                    elif "NetworkSettings" in args[-2]:
                        network = "extended-backend" if args[-1] == "extended-app" else "lab"
                        stdout = json.dumps({f"{EXPANSION['PROJECT']}_{network}": {"IPAddress": "172.20.0.2"}})
                    else:
                        stdout = "{}"
                    return subprocess.CompletedProcess(args, 0, stdout, "")

                def match(output, rules, phase, site, route, signature, ip):
                    metadata = json.loads((output / "metadata.json").read_text(encoding="utf-8"))
                    self.assertIn(phase, metadata["editions"])
                    self.assertEqual(metadata["status"], "incomplete")
                    return dict(site=site, phase=phase, status="matched")

                def collect_nuclei(output, rule, phase, site, route):
                    if phase == broken_phase:
                        raise RuntimeError("simulated failure")
                    return dict(site=site, phase=phase, status="no_match")

                with patch.dict(main.__globals__, dict(RUNS=root, SITES=("reference",), IDS=(430,),
                                                        prepare=prepare, docker=docker, honey=match,
                                                        nuclei=collect_nuclei, git=lambda *a: "revision",
                                                        prepare_lab_images=lambda: None,
                                                        save_provenance=lambda path, _: path.write_text("{}"))):
                    if broken_phase:
                        with self.assertRaisesRegex(RuntimeError, "collector error"):
                            main()
                    else:
                        main()
                archive = next(root.iterdir())
                metadata = json.loads((archive / "metadata.json").read_text(encoding="utf-8"))
                self.assertEqual(metadata["status"], "incomplete" if broken_phase else "complete")
                self.assertEqual(metadata["completed_phases"], finished)
                self.assertEqual(metadata["rule_sha256"], {"sample.yaml": hashlib.sha256(b"id: sample\n").hexdigest()})
                self.assertTrue(metadata["sources"])
                self.assertIn(EXPANSION["NUCLEI"], metadata["images"])
                self.assertTrue((archive / "provenance.json").is_file())
                with (archive / "observations.csv").open(newline="", encoding="utf-8") as handle:
                    rows = list(csv.DictReader(handle))
                if broken_phase:
                    self.assertTrue(any(row["phase"] == broken_phase and row["status"] == "matched" for row in rows))
                    with self.assertRaisesRegex(ValueError, "Incomplete fingerprintability experiment"):
                        EXPANSION_SUMMARY["main"](archive, root / "summary")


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
