import tempfile
import unittest
from pathlib import Path

from lab.refresh_study import returning_session_ids
from lab.site import create_app
from lab.study import reconcile
from lab.verdicts import score


class StudyTests(unittest.TestCase):
    def test_bookmark_preserves_content_across_publication_and_restart(self):
        with tempfile.TemporaryDirectory() as state:
            client = create_app(Path(state)).test_client()
            original = client.get("/releases/1").data
            self.assertEqual(original, client.get("/release-notes").data)
            self.assertEqual(client.get("/releases/2").status_code, 404)
            client.post("/_publish")
            for browser in (client, create_app(Path(state)).test_client()):
                self.assertEqual(original, browser.get("/releases/1").data)
                self.assertNotEqual(original, browser.get("/release-notes").data)
                self.assertEqual(browser.get("/release-notes").data, browser.get("/releases/2").data)

    def test_reconciliation_counts_only_eligible_requests(self):
        rows = [dict(id=i, visitor="return-0", upstream=i != 0, path="/", method="GET")
                for i in range(3)]
        event = dict(id=1, session="a", path="/other", method="POST")
        result = reconcile(rows, [event, event])
        self.assertEqual(result["coverage"], 0.5)
        self.assertEqual(result["missing"], [2])
        self.assertEqual(result["duplicates"], 1)
        self.assertEqual(result["unclassified_duplicates"], 1)
        self.assertEqual(result["edge_only"], 1)
        self.assertEqual(result["path_mismatches"], 2)
        self.assertEqual(result["method_mismatches"], 2)
        self.assertEqual(result["complete_returning"], 0)

    def test_repeated_delivery_and_distinct_events_for_one_request(self):
        row = dict(id=1, visitor="return-0", upstream=True, path="/", method="GET")
        event = dict(id=1, session="a", path="/", method="GET")
        records = [dict(event, event_id=value) for value in ("first", "first", "second", None)]
        result = reconcile([row], records)
        self.assertEqual(result["matched"], 1)
        self.assertEqual(result["coverage"], 1.0)
        self.assertEqual(result["duplicates"], 3)
        self.assertEqual(result["repeated_event_ids"], 1)
        self.assertEqual(result["extra_distinct_events"], 1)
        self.assertEqual(result["unclassified_duplicates"], 1)

    def test_anonymous_observation_counts_toward_coverage(self):
        row = dict(id=1, visitor="return-0", upstream=True, path="/", method="GET")
        event = dict(id=1, session=None, anonymous=True, path="/", method="GET")
        result = reconcile([row], [event])
        self.assertEqual(result["coverage"], 1.0)
        self.assertEqual(result["anonymous_requests"], 1)
        self.assertIsNone(result["stable_returning_rate"])

    def test_returning_session_ids_counts_only_first_issue(self):
        rows = [dict(visitor="returning", phase="before"),
                dict(visitor="returning", phase="before", issued_session_sha256="a"),
                dict(visitor="returning", phase="after", issued_session_sha256="a"),
                dict(visitor="returning", phase="after", issued_session_sha256="b"),
                dict(visitor="fresh", phase="after", issued_session_sha256="c")]
        self.assertEqual(returning_session_ids(rows),
                         {"before": dict(requests=2, new_ids=1), "after": dict(requests=2, new_ids=1)})

    def test_detection_and_false_positive_denominators(self):
        generic = dict(status="completed", labels=["nginx"])
        match = dict(status="completed", labels=["explicit"])
        failure = dict(status="failed", labels=[])
        record = dict(tool="Nuclei", site="snare", scenario="one", coverage="verified",
                      settings="fixed", revision="test", version="test", explicit_labels=["explicit"],
                      visits=[generic, match, generic])
        reports = [record, dict(record, scenario="two", visits=[match, failure, generic]),
                   dict(record, site="reference"), dict(record, site="opencanary", coverage="unverified"),
                   dict(record, tool="WhatWeb", coverage="technology", explicit_labels=[])]
        original, genuine, unsupported, tech = score(reports)
        self.assertEqual(original["first_visit"], dict(count=1, valid=2, rate=0.5))
        self.assertEqual(original["by_third"], dict(count=1, valid=1, rate=1.0))
        self.assertEqual(original["scenarios"][0]["first_observed_match"], 2)
        self.assertEqual(genuine["metric"], "false_positive")
        self.assertIsNone(unsupported["by_third"]["rate"])
        self.assertIsNone(tech["first_visit"]["rate"])
        with self.assertRaises(ValueError):
            score([record, record])
