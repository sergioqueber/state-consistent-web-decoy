import json
import runpy
import sys
import unittest
from pathlib import Path
from subprocess import CompletedProcess
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
RUNNER = runpy.run_path(str(ROOT / "run-targeted-investigation.py"))
SUMMARISER = runpy.run_path(str(ROOT / "summarize-targeted.py"))
FIELDS = ("site", "client", "step", "method", "path", "form")


class TargetedPlanTests(unittest.TestCase):
    def test_plans_are_unique_and_file_control_is_genuine_only(self):
        clone = list(RUNNER["steps"]("clone"))
        profile = list(RUNNER["steps"]("profile"))
        for plan, size in ((clone, 49), (profile, 22)):
            self.assertEqual(len(plan), size)
            self.assertEqual(len(plan), len(set(plan)))
        self.assertEqual([row[0] for row in clone + profile if row[-1] == "reference-file"], ["reference-fixture"])
        self.assertEqual({row[1] for row in profile if row[2] == "home"}, {"client-one", "client-two"})

    def test_coverage_distinguishes_recorded_transport_failure_and_missing_slot(self):
        plan = list(RUNNER["steps"]("profile"))[:2]
        rows = [dict(zip(FIELDS, step), execution="failed", id=str(i)) for i, step in enumerate(plan)]
        coverage = RUNNER["completeness"]
        self.assertTrue(coverage(plan, rows)["complete"])
        self.assertEqual(coverage(plan, rows[:1])["missing"], plan[1:])
        self.assertEqual(coverage(plan, rows + rows[:1])["duplicates"], plan[:1])
        self.assertTrue(coverage(plan, rows + [dict(rows[0], path="/elsewhere")])["unexpected"])
        self.assertEqual(coverage(plan, [dict(rows[0], execution="completed"), rows[1]])["invalid"], ["0"])

    def test_embedded_event_collector_is_valid_python(self):
        compile(RUNNER["EVENT_SCRIPT"], "event collector", "exec")

    def test_outbox_drain_is_independent_of_http_coverage_and_event_collection(self):
        run = RUNNER["run"]
        scenarios = (
            ("drained", "profile", [2, 0], [0, 1], 0, True, True),
            ("deadline", "profile", [2, 1], [0, 1, 10], 1, False, False),
            ("stock", "clone", [], [], None, None, True),
        )
        for label, mode, samples, times, pending, drained, delivered in scenarios:
            with self.subTest(label=label), TemporaryDirectory() as directory:
                root = Path(directory)
                raw = root / label
                project = f"fingerprint-targeted-{mode}-{label}"
                step = ("snare", "client-one", "home", "GET", "/", None)
                remaining = Mock(side_effect=samples)
                clock = Mock()
                clock.monotonic.side_effect = times

                def docker(*args, **kwargs):
                    stdout = ""
                    if args[0] == "network":
                        stdout = "true"
                    elif args[0] == "inspect":
                        stdout = json.dumps({f"{project}_{name}": {"IPAddress": args[-1]}
                                             for name in ("lab", "extended-backend")})
                    elif "ps" in args:
                        stdout = args[-1]
                    elif "/targeted/probe.py" in args:
                        stdout = json.dumps(dict(execution="completed", status=200, body_sha256="a" * 64))
                    elif "/telemetry/pending" in args[-1]:
                        stdout = str(remaining())
                    elif RUNNER["EVENT_SCRIPT"] in args and "tanner" in args:
                        stdout = json.dumps({"id": args[-1]})
                    elif "fixture-clone" in args:
                        stdout = "{}"
                    return CompletedProcess(args, 0, stdout, "")

                def provenance(path, *args, **kwargs):
                    path.write_text('{"services": {}}', encoding="utf-8")

                with patch.dict(run.__globals__, dict(docker=docker, steps=lambda _: [step],
                                                       time=clock, prepare_lab_images=Mock(),
                                                       save_provenance=provenance)), patch.dict("os.environ"):
                    self.assertTrue(run(mode, raw))

                self.assertEqual(remaining.call_count, len(samples))
                if mode == "profile":
                    # The summary should use the recorded fields even if the last-poll log is unavailable.
                    (raw / "pending.stdout").unlink()
                output = root / "processed"
                SUMMARISER["export"](raw, output, mode)
                summary = json.loads((output / "summary.json").read_text(encoding="utf-8"))
                self.assertTrue(summary["coverage"]["complete"])
                self.assertTrue(summary["coverage"]["telemetry_collected"])
                self.assertEqual(summary["coverage"]["telemetry_pending"], pending)
                self.assertIs(summary["coverage"]["telemetry_drained"], drained)
                self.assertEqual(summary["telemetry"]["matched_slots"], 1)
                self.assertIs(summary["telemetry"]["delivery_complete"], delivered)
                self.assertEqual(summary.get("pending_at_collection"), pending)
