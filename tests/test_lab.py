import tempfile
import unittest
from pathlib import Path

from lab.experiment import EditionParser, summarize
from lab.site import create_app


class LabTests(unittest.TestCase):
    def test_release_lifecycle(self):
        for name in ("reference", "static", "stateful"):
            with self.subTest(name=name), tempfile.TemporaryDirectory() as directory:
                def client():
                    return create_app(name, Path(directory), 42).test_client()

                def editions(browser):
                    result = []
                    for path in ("/", "/release-notes"):
                        parser = EditionParser()
                        parser.feed(browser.get(path).get_data(as_text=True))
                        result.append(parser.edition)
                    return result

                browser = client()
                self.assertEqual(editions(browser), [1, 1])
                self.assertEqual(browser.post("/_publish").status_code, 204)
                expected = [1, 1] if name == "static" else [2, 2]
                self.assertEqual(editions(browser), expected)
                self.assertEqual(editions(client()), expected)

    def test_randomized_replay(self):
        def replay():
            browser = create_app("randomized", Path("."), 42).test_client()
            return [browser.get("/").data for _ in range(24)]
        self.assertEqual(replay(), replay())
        self.assertEqual(len(set(replay())), 2)

    def test_metric_denominators(self):
        summary = summarize([{"phase": "before", "home": 1, "notes": 1},
                             {"phase": "published", "home": 1, "notes": 2}])
        self.assertEqual(summary["staleness_rate"], 0.5)
        self.assertEqual(summary["disagreement_rate"], 0.5)
