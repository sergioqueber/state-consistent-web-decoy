import unittest

from fixture import digest, representation, ROOT
from summarize import completeness, memory_mib, quantify, response_correct, series_projects, workload_issues


class ObservationTests(unittest.TestCase):
    def setUp(self):
        self.plan = [dict(id="phase-0", phase="phase", method="GET", target=ROOT)]
        body, _ = representation(ROOT)
        self.response = dict(self.plan[0], completed=True, latency_ms=20.0, status=200, bytes=len(body),
                             sha256=digest(body))

    def test_complete_plan_and_expected_bytes(self):
        self.assertTrue(completeness(self.plan, [self.response])["complete"])
        self.assertTrue(response_correct(self.response, 16384))
        self.assertFalse(response_correct(dict(self.response, sha256="0" * 64), 16384))

    def test_missing_duplicate_unexpected_and_malformed_slots(self):
        for rows, field in (([], "missing"), ([self.response] * 2, "duplicates"),
                            ([dict(self.response, id="unknown")], "unexpected"),
                            ([dict(self.response, sha256="invalid")], "invalid"),
                            ([dict(self.response, target=[])], "invalid")):
            with self.subTest(field=field):
                result = completeness(self.plan, rows)
                self.assertFalse(result["complete"])
                self.assertTrue(result[field])
        self.assertFalse(completeness([], [])["complete"])

    def test_transport_failure_is_a_collected_slot_but_not_correct(self):
        failed = dict(self.plan[0], completed=False, latency_ms=3000.0, failure="TimeoutError")
        self.assertTrue(completeness(self.plan, [failed])["complete"])
        self.assertFalse(response_correct(failed, 16384))
        self.assertIsNone(quantify([1, 2, 3])["p99"])
        self.assertEqual(quantify(list(range(1, 101)))["p99"], 99)

    def test_docker_cli_units(self):
        self.assertEqual(memory_mib("1.5GiB / 4GiB"), 1536)
        self.assertEqual(memory_mib("256KiB / 384MiB"), .25)

    def test_response_cannot_redefine_expected_status_or_representation(self):
        self.assertFalse(completeness(self.plan, [dict(self.response, expected_status=200)])["complete"])
        planned = [dict(self.plan[0], versions=[1, 2])]
        self.assertFalse(completeness(planned, [dict(self.response, versions=[3])])["complete"])

    def test_timing_windows_must_cover_all_workload_phases(self):
        settings = {"rates": [1, 2], "seconds": 1, "scenario": "workload"}
        plan = [{"phase": "rate-1"}, {"phase": "rate-2"}, {"phase": "rate-2"}]
        windows = [dict(phase=f"rate-{rate}", offered_rps=rate, duration_s=1, start_ns=rate, end_ns=rate + 1)
                   for rate in settings["rates"]]
        self.assertEqual(workload_issues(plan, [], windows, settings), [])
        self.assertTrue(workload_issues(plan, [], windows[:1], settings))
        self.assertTrue(workload_issues(plan, [], windows + windows[:1], settings))
        self.assertTrue(workload_issues(plan, [{"phase": "rate-1", "id": "missing-delay"}], windows, settings))

    def test_series_aggregation_excludes_duplicate_projects_and_mismatched_metadata(self):
        plan = [{"cell": "D", "repeat": 1}]
        report = {"plan": plan[0], "project": "test", "collected": True}
        run = dict(plan[0], complete=True)
        self.assertEqual(series_projects(plan, [report], {"test": run}), ["test"])
        self.assertEqual(series_projects(plan, [report, report], {"test": run}), [])
        self.assertEqual(series_projects(plan, [report], {"test": dict(run, cell="C")}), [])
