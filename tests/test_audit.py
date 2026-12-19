import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from bidi_sitecheck.cli import audit, main, render_html, baseline_flags, Finding


START = '<!doctype html><html lang="en"><head><meta name="viewport" content="width=device-width"><title>Test</title></head><body>'
END = '</body></html>'


class AuditTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def page(self, name, content):
        target = self.root / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
        return target

    def codes(self, pairs=None):
        return {f.code for f in audit(self.root, pairs)[1]}

    def test_clean_bilingual_fixture(self):
        count, findings = audit(Path(__file__).parent.parent / "examples/site", [("en", "ar")])
        self.assertEqual(count, 2)
        self.assertEqual(findings, [])

    def test_basic_direction_and_metadata(self):
        self.page("index.html", '<html lang="ar"><p dir="bad">مرحباً بكم في موقعنا</p></html>')
        self.assertTrue({"RTL_ROOT", "INVALID_DIR", "VIEWPORT", "PAGE_TITLE", "RTL_BLOCK"} <= self.codes())

    def test_direction_auto_and_explicit_latin_script(self):
        self.page("index.html", START.replace('lang="en"', 'lang="ar-Latn"') +
                  '<p dir="auto">مرحباً بكم في موقعنا</p>' + END)
        self.assertFalse({"RTL_ROOT", "RTL_BLOCK"} & self.codes())

    def test_link_resolution(self):
        self.page("index.html", START +
                  '<a href="/about#contact">OK</a><a href="missing.html">Bad</a>'
                  '<a href="/about#absent">Missing ID</a><a href="#first">OK</a>'
                  '<main id="first"></main><aside id="first"></aside>' + END)
        self.page("about/index.html", START + '<section id="contact"></section>' + END)
        count, findings = audit(self.root)
        self.assertEqual(count, 2)
        self.assertEqual({f.code for f in findings}, {"LOCAL_LINK", "MISSING_FRAGMENT", "DUPLICATE_ID"})

    def test_route_parity(self):
        self.page("en/index.html", START + END)
        self.page("ar/index.html", START + END)
        self.page("en/menu.html", START + END)
        self.assertIn("LOCALE_ROUTE", self.codes([("en", "ar")]))

    def test_locale_language(self):
        self.page("en/index.html", START + END)
        self.page("ar/index.html", START + END)
        count, findings = audit(self.root, [("en", "ar")])
        self.assertEqual(count, 2)
        self.assertEqual([(f.file, f.code) for f in findings], [("ar/index.html", "LOCALE_LANG")])

    def test_locale_navigation_is_opt_in(self):
        self.page("en/index.html", START + '<a href="/ar/">Arabic</a>' + END)
        self.page("ar/index.html", START.replace('lang="en"', 'lang="ar" dir="rtl"') + END)
        self.assertNotIn("LOCALE_NAV", self.codes([("en", "ar")]))
        _, findings = audit(self.root, [("en", "ar")], locale_navigation=True)
        self.assertEqual([(f.file, f.code) for f in findings], [("ar/index.html", "LOCALE_NAV")])

    def test_legacy_named_anchor(self):
        self.page("index.html", START + '<a href="#old">Jump</a><a name="old"></a>' + END)
        self.assertNotIn("MISSING_FRAGMENT", self.codes())

    def test_explicit_nested_direction_is_not_a_false_positive(self):
        self.page("index.html", START + '<p><span dir="rtl">مرحباً بكم في موقعنا</span></p><button lang="ar">العربية</button>' + END)
        self.assertNotIn("RTL_BLOCK", self.codes())

    def test_templates_not_treated_as_active_ids(self):
        self.page("index.html", START + '<div id="a"></div><template><div id="a"></div></template>' + END)
        self.assertNotIn("DUPLICATE_ID", self.codes())

    def test_base_href_skips_local_links(self):
        self.page("index.html", START + '<base href="/different/"><a href="missing">Link</a>' + END)
        self.assertIn("BASE_URL", self.codes())
        self.assertNotIn("LOCAL_LINK", self.codes())

    def test_label_and_image_checks(self):
        self.page("index.html", START +
                  '<label for="okay">Name</label><input id="okay"><label>Wrapped<input></label>'
                  '<input id="bad"><input type="hidden"><select aria-label="Option"></select>'
                  '<img src="a.png" alt=""><img src="b.png">' + END)
        _, findings = audit(self.root)
        self.assertEqual(sum(f.code == "FIELD_LABEL" for f in findings), 1)
        self.assertEqual(sum(f.code == "IMAGE_ALT" for f in findings), 1)

    def test_mail_external_and_whatsapp_links(self):
        self.page("index.html", START +
                  '<a href="https://example.invalid/path">External</a>'
                  '<a href="mailto:test@example.invalid">Mail</a>'
                  '<a href="https://wa.me/%2B97400000000">Invalid syntax</a>'
                  '<a href="https://wa.me/97400000000?text=Hello">Valid syntax only</a>' + END)
        _, findings = audit(self.root)
        self.assertEqual([f.code for f in findings], ["WHATSAPP_NUMBER"])

    def test_form_http_action(self):
        self.page("index.html", START + '<form action="http://example.invalid"></form>' + END)
        self.assertIn("INSECURE_FORM", self.codes())

    def test_report_escapes_payload(self):
        result = render_html(1, [Finding("<script>", 1, "warning", "TEST", "<img onerror=alert(1)>")])
        self.assertIn("&lt;script&gt;", result)
        self.assertNotIn("<img onerror", result)

    def test_json_and_exit_codes(self):
        self.page("index.html", START + '<img src="x">' + END)
        with contextlib.redirect_stdout(io.StringIO()) as stream:
            status = main([str(self.root), "--format", "json", "--fail-on", "warning"])
        self.assertEqual(status, 1)
        self.assertEqual(json.loads(stream.getvalue())["summary"]["warning"], 1)

    def test_no_html_is_always_error(self):
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(main([str(self.root), "--fail-on", "none"]), 2)

    def test_report_refuses_overwrite(self):
        path = self.page("index.html", START + END)
        before = path.read_bytes()
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as exc:
            main([str(self.root), "--output", str(path)])
        self.assertEqual(exc.exception.code, 2)
        self.assertEqual(path.read_bytes(), before)

    def test_baseline_matches_line_changes_and_multiplicity(self):
        previous = [{"file":"a.html","line":2,"level":"warning","code":"X","message":"Issue"}]
        findings = [Finding("a.html", 10, "warning", "X", "Issue"), Finding("a.html", 11, "warning", "X", "Issue")]
        self.assertEqual(baseline_flags(findings, previous), [True, False])

    def test_cli_baseline_only_fails_on_new_findings(self):
        self.page("index.html", START + '<img src="x">' + END)
        with contextlib.redirect_stdout(io.StringIO()) as stream:
            self.assertEqual(main([str(self.root), "--format", "json", "--fail-on", "warning"]), 1)
        old = self.root / "old.json"
        old.write_text(stream.getvalue())
        with contextlib.redirect_stdout(io.StringIO()) as stream:
            self.assertEqual(main([str(self.root), "--format", "json", "--baseline", str(old), "--fail-on", "warning"]), 0)
        self.assertTrue(json.loads(stream.getvalue())["findings"][0]["known"])


if __name__ == "__main__":
    unittest.main()
