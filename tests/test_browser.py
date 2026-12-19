import json
import os
import tempfile
import unittest
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import urlopen

from bidi_sitecheck.browser import local_site, load_scenarios, run_browser


EXAMPLE = Path(__file__).parent.parent / "examples/switch"
CHROMIUM = os.environ.get("BIDI_TEST_CHROMIUM")
EXECUTABLE = None if CHROMIUM == "auto" else CHROMIUM


class BrowserInputTest(unittest.TestCase):
    def test_scenario_example(self):
        scenarios = load_scenarios(EXAMPLE / "scenarios.json")
        self.assertEqual(len(scenarios[0]["steps"]), 2)

    def test_bad_scenario_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "scenario.json"
            path.write_text(json.dumps({"scenarios":[{"name":"bad","page":"index.html","steps":[{"click":"#x","dir":[]}]}]}))
            with self.assertRaises(ValueError):
                load_scenarios(path)

    def test_server_read_only_and_no_hidden_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            parent = Path(tmp)
            root = parent / "site"
            root.mkdir()
            (root / "index.html").write_text("<p>Test</p>")
            (root / ".env").write_text("synthetic-value")
            (parent / "outside.html").write_text("outside")
            (root / "outside.html").symlink_to(parent / "outside.html")
            with local_site(root) as origin:
                with urlopen(origin + "/index.html") as result:
                    self.assertEqual(result.status, 200)
                for path in ("/.env", "/%2e%2e/outside.html", "/outside.html"):
                    with self.assertRaises(HTTPError) as err:
                        urlopen(origin + path)
                    self.assertEqual(err.exception.code, 404)

    def test_unavailable_browser_reports_failure(self):
        findings, coverage = run_browser(EXAMPLE, [390], [], 1, "/nonexistent-bidi-test-browser")
        self.assertIn("BROWSER_UNAVAILABLE", {f.code for f in findings})
        self.assertEqual(coverage["status"], "incomplete")
        self.assertEqual(coverage["rendered"], 0)

    def test_single_file_does_not_expose_siblings(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            page = root / "index.html"
            page.write_text("<p>Test</p>")
            (root / "private.json").write_text("{}")
            with local_site(root, page) as origin:
                with urlopen(origin + "/index.html") as result:
                    self.assertEqual(result.status, 200)
                with self.assertRaises(HTTPError):
                    urlopen(origin + "/private.json")


@unittest.skipUnless(CHROMIUM, "Set BIDI_TEST_CHROMIUM to exercise actual Chromium")
class BrowserIntegrationTest(unittest.TestCase):
    def test_good_round_trip(self):
        findings, coverage = run_browser(EXAMPLE, [390], load_scenarios(EXAMPLE / "scenarios.json"),
                                         1, EXECUTABLE, timeout=3000)
        self.assertEqual(coverage["status"], "completed", findings)
        self.assertEqual(coverage["rendered"], 1)
        self.assertEqual(coverage["scenario_passed"], 2, findings)
        self.assertFalse(any(f.code in {"BROWSER_OVERFLOW", "SWITCH_EXPECTATION", "BROWSER_RTL"} for f in findings), findings)
        self.assertEqual([x["direction"] for x in coverage["observations"][-2:]], ["rtl","ltr"])

    def test_detects_both_render_and_switch_defects(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "index.html").write_text(
                '<html lang="en"><head><meta name="viewport" content="width=device-width"></head>'
                '<body><button id="ar">Switch</button><h1 style="width:650px">Example</h1>'
                '<script>document.getElementById("ar").onclick=()=>document.documentElement.lang="ar";'
                'fetch("https://example.invalid/test").catch(()=>{});</script></body></html>',
                encoding="utf-8")
            steps = [{"name":"broken switch","page":"index.html","steps":[{"click":"#ar","lang":"ar","dir":"rtl"}]}]
            findings, coverage = run_browser(root, [390], steps, 1, EXECUTABLE, timeout=1000)
            self.assertIn("BROWSER_OVERFLOW", {f.code for f in findings}, findings)
            self.assertIn("SWITCH_EXPECTATION", {f.code for f in findings}, findings)
            self.assertEqual(coverage["scenario_passed"], 0)
            self.assertGreaterEqual(coverage["external_or_write_requests_blocked"], 1)
