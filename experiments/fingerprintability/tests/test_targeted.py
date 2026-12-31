import runpy
import unittest
from pathlib import Path

RUNNER = runpy.run_path(str(Path(__file__).resolve().parents[1] / "run-targeted-investigation.py"))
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
