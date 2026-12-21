import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from lab.experiment import BASELINES, SESSIONS, SITES, EditionParser, run, summarize
from lab.site import create_app


class LabTests(unittest.TestCase):
    def test_release_lifecycle(self):
        def editions(browser):
            result = []
            for path in ("/", "/release-notes"):
                parser = EditionParser()
                parser.feed(browser.get(path).get_data(as_text=True))
                result.append(parser.edition)
            return result

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            browser = create_app(root).test_client()
            self.assertEqual(editions(browser), [1, 1])
            self.assertEqual(browser.post("/_publish").status_code, 204)
            self.assertEqual(editions(browser), [2, 2])
            self.assertEqual(editions(create_app(root).test_client()), [2, 2])

    def test_metric_denominators(self):
        summary = summarize([{"phase": "before", "home": 1, "notes": 1},
                             {"phase": "published", "home": 1, "notes": 2}])
        self.assertEqual(summary["staleness_rate"], 0.5)
        self.assertEqual(summary["disagreement_rate"], 0.5)

    def test_baselines_follow_publication_without_receiving_publish_commands(self):
        requests = []
        published = False

        def fetch(url, data=None):
            nonlocal published
            if url.endswith("/health"):
                return "ready"
            if data is not None:
                requests.append(url)
                if url.endswith("/_publish"):
                    published = True
                return ""
            version = 2 if published and url.startswith("http://reference/") else 1
            return f'<main data-release="{version}"></main>'

        with tempfile.TemporaryDirectory() as output, patch("lab.experiment.fetch", fetch):
            run(42, output, SITES + BASELINES)
            directory, = Path(output).iterdir()
            summary = json.loads((directory / "summary.json").read_text())

        self.assertEqual(set(summary), {"reference", "snare", "opencanary"})
        self.assertEqual(summary["reference"]["staleness_rate"], 0)
        self.assertEqual([url for url in requests if url.endswith("/_publish")],
                         ["http://reference-app:8000/_publish"])
        for site in BASELINES:
            self.assertIn(f"http://{site}-app:9000/reset", requests)
            self.assertIn(f"http://{site}-app:9000/restart", requests)
            self.assertEqual(summary[site]["sessions"], 3 * SESSIONS)
            self.assertEqual(summary[site]["staleness_rate"], 1)
