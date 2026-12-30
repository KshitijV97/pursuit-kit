"""Link, asset and header validation for generated static guide output."""
from pathlib import Path
import tempfile
import unittest

from scripts import build_guide, check_guide

GOOGLE = "https://pursuit-kit-public.onrender.com"
EMAIL = "https://pursuit-kit-email.run.app"


class CheckGuide(unittest.TestCase):
    def build(self, **options):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        output = Path(self.temp.name) / "guide"
        build_guide.build_guide(output, **options)
        return output

    def test_generated_guides_pass_checks(self):
        for options in ({"google_origin": GOOGLE}, {"google_origin": GOOGLE, "email_origin": EMAIL}):
            with self.subTest(options=options):
                output = self.build(**options)
                self.assertEqual(check_guide.check_guide(output), [])

    def test_broken_links_assets_headers_and_markup_are_reported(self):
        output = self.build(google_origin=GOOGLE)
        js_file = next(output.glob("connect.*.js"))
        js_file.unlink()
        problems = check_guide.check_guide(output)
        self.assertTrue(any("missing local asset" in problem for problem in problems), problems)

    def test_inline_handlers_external_scripts_and_forms_are_reported(self):
        output = self.build(google_origin=GOOGLE)
        index = output / "index.html"
        index.write_text(index.read_text().replace(
            '<main class="shell" id="guide" data-state="idle">',
            '<main class="shell" id="guide" data-state="idle">'
            '<script src="https://evil.example/x.js"></script>'
            '<button onclick="alert(1)">x</button><form></form>'))
        problems = check_guide.check_guide(output)
        self.assertTrue(any("inline event handler" in item for item in problems), problems)
        self.assertTrue(any("non-local asset reference" in item for item in problems), problems)
        self.assertTrue(any("form tag" in item for item in problems), problems)
        self.assertTrue(any("form tag" in item for item in problems), problems)

    def test_header_mismatches_are_reported(self):
        output = self.build(google_origin=GOOGLE)
        headers = output / "_headers"
        headers.write_text(headers.read_text().replace(
            "connect-src " + GOOGLE + ";", "connect-src " + GOOGLE + " https://extra.run.app;"))
        problems = check_guide.check_guide(output)
        self.assertTrue(any("connect-src" in item for item in problems), problems)
        headers.write_text(headers.read_text().replace(
            "script-src 'self'", "script-src 'self' 'unsafe-inline'"))
        problems = check_guide.check_guide(output)
        self.assertTrue(any("unsafe-inline" in item or "script/style" in item for item in problems), problems)
        headers.write_text(headers.read_text().replace(
            "/index.html\n  Cache-Control: no-cache", "/index.html\n  Cache-Control: public, max-age=3600"))
        problems = check_guide.check_guide(output)
        self.assertTrue(any("/index.html" in item and "no-cache" in item for item in problems), problems)

    def test_invalid_config_or_missing_directory_fails(self):
        output = self.build(google_origin=GOOGLE)
        config = output / "config.js"
        config.write_text(config.read_text().replace(GOOGLE + "/mcp", "https://other.run.app/mcp"))
        problems = check_guide.check_guide(output)
        self.assertTrue(any("config.js" in item for item in problems), problems)
        self.assertTrue(check_guide.check_guide(Path(tempfile.gettempdir()) / "no-such-guide-dir"))


if __name__ == "__main__":
    unittest.main()
