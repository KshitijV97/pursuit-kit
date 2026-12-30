"""Guide builder validates release inputs and emits only public static files."""
import json
from html import unescape
from pathlib import Path
import re
import tempfile
import unittest

from hosted.config import Settings
from scripts import build_guide

GOOGLE = "https://pursuit-kit-public.onrender.com"
EMAIL = "https://pursuit-kit-email.run.app"
AUTH = "https://demo-project.supabase.co"
PAGES = "https://pursuit-kit-guide.pages.dev"


def constants(output):
    source = (output / "config.js").read_text()
    prefix = "window.PURSUIT_GUIDE_CONFIG = Object.freeze("
    assert source.startswith(prefix) and source.rstrip().endswith(");")
    return json.loads(source[len(prefix):source.rstrip().rindex(");")])


def csp(headers):
    return next(line.split(":", 1)[1].strip() for line in headers.splitlines()
                if "Content-Security-Policy:" in line)


class GuideBuild(unittest.TestCase):
    def test_default_ports_match_hosted_config(self):
        fields = Settings.__dataclass_fields__
        self.assertEqual(build_guide.DEFAULT_PORTS["codex"], fields["codex_callback_port"].default)
        self.assertEqual(build_guide.DEFAULT_PORTS["claude_code"], fields["claude_code_callback_port"].default)
        self.assertEqual(build_guide.DEFAULT_PORTS["opencode"], 19876)

    def test_origin_validation_requires_reviewed_https_and_no_ports(self):
        for value in ("http://pursuit-kit-public.onrender.com", "https://evil.example.com",
                      "https://user:pass@pursuit-kit-public.onrender.com",
                      "https://pursuit-kit-public.onrender.com/", "https://pursuit-kit-public.onrender.com/path",
                      "https://pursuit-kit-public.onrender.com?x=1", "https://pursuit-kit-public.onrender.com#x",
                      "https://pursuit-kit-public.onrender.com:443", "https://pursuit-kit-public.onrender.com:8443",
                      "https://PURSUIT-KIT-PUBLIC.onrender.com", "https://localhost:3000",
                      "http://127.0.0.1:8123", "javascript:alert(1)", ""):
            with self.subTest(value=value), self.assertRaises(ValueError):
                build_guide.validate_origin(value, "google-origin")
        self.assertEqual(build_guide.validate_origin("http://127.0.0.1:8123", "google-origin",
                                                     allow_fixture=True), "http://127.0.0.1:8123")
        self.assertEqual(build_guide.validate_origin("http://localhost:8123", "google-origin",
                                                     allow_fixture=True), "http://localhost:8123")
        for value in ("https://pursuit-kit-public.onrender.com", "https://x.pages.dev", "https://x.run.app"):
            self.assertEqual(build_guide.validate_origin(value, "origin"), value)
        self.assertEqual(build_guide.validate_origin(AUTH, "email-auth-origin", kind="supabase"), AUTH)
        with self.assertRaises(ValueError):
            build_guide.validate_origin("https://example.com", "email-auth-origin", kind="supabase")

    def test_required_origins_and_ports(self):
        with tempfile.TemporaryDirectory() as temp:
            output = Path(temp) / "guide"
            with self.assertRaises(ValueError):
                build_guide.build_guide(output)
            with self.assertRaises(ValueError):
                build_guide.build_guide(output, email_auth_origin=AUTH)
            with self.assertRaises(ValueError):
                build_guide.build_guide(output, google_origin=GOOGLE, codex_port=80)
            with self.assertRaises(ValueError):
                build_guide.build_guide(output, google_origin=GOOGLE, codex_port=19878)
            with self.assertRaises(ValueError):
                build_guide.build_guide(output, google_origin=GOOGLE, claude_code_port=19877)

    def test_google_only_build_contains_only_enabled_workspace(self):
        with tempfile.TemporaryDirectory() as temp:
            output = Path(temp) / "guide"
            result = build_guide.build_guide(output, google_origin=GOOGLE, guide_origin=PAGES)
            self.assertEqual(result["workspaces"], ["google"])
            files = set(result["files"])
            self.assertTrue({"index.html", "404.html", "_headers", "config.js"} <= files)
            self.assertEqual(len(files), 6)
            self.assertTrue(any(name.startswith("connect.") and name.endswith(".js") for name in files))
            self.assertTrue(any(name.startswith("styles.") and name.endswith(".css") for name in files))
            html = (output / "index.html").read_text()
            self.assertIn("Connect your AI client", html)
            self.assertLess(html.index("Connect your AI client"), html.index("1. Choose your workspace"))
            self.assertIn('href="' + PAGES + '/"', html)
            self.assertIn(GOOGLE + "/mcp</code>", html)
            self.assertIn("Google workspace", html)
            self.assertNotIn('data-workspace-panel="email"', html)
            self.assertNotIn('value="email"', html)
            self.assertNotIn(EMAIL, html)
            self.assertIn("Starting your workspace", html)
            self.assertIn(GOOGLE + "/plugins/codex.zip", html)
            self.assertIn("What you approve", html)
            self.assertIn("Troubleshooting", html)
            self.assertIn("Clone and start the local app", html)
            self.assertNotIn("desktop harness", html)
            self.assertNotIn("PURSUIT_ORIGIN=", html)
            self.assertNotIn("{{", html)
            self.assertNotRegex(html, r"<script(?![^>]*\bsrc=)[^>]*>")
            self.assertNotIn("onclick=", html)
            self.assertNotIn("javascript:", html)
            data = constants(output)
            self.assertEqual([item["id"] for item in data["workspaces"]], ["google"])
            self.assertEqual(data["workspaces"][0]["endpoint"], GOOGLE + "/mcp")
            for forbidden in ("DATABASE_URL", "HOSTED_COOKIE_KEY", "SUPABASE_KEY", "STRIPE",
                              "career", "profile", "token="):
                self.assertNotIn(forbidden, json.dumps(data))
            headers = (output / "_headers").read_text()
            policy = csp(headers)
            self.assertIn("connect-src " + GOOGLE, policy)
            self.assertNotIn(EMAIL, headers)
            self.assertNotIn("unsafe-inline", policy)
            self.assertNotIn("unsafe-eval", policy)
            self.assertNotIn("connect-src *", policy)
            self.assertIn("script-src 'self'", policy)
            self.assertIn("style-src 'self'", policy)
            self.assertIn("frame-ancestors 'none'", policy)
            self.assertIn("object-src 'none'", policy)
            self.assertIn("base-uri 'none'", policy)
            self.assertIn("form-action 'none'", policy)
            self.assertIn("Referrer-Policy: no-referrer", headers)
            self.assertIn("X-Content-Type-Options: nosniff", headers)
            self.assertIn("X-Frame-Options: DENY", headers)
            script = next(name for name in files if name.startswith("connect."))
            style = next(name for name in files if name.startswith("styles."))
            self.assertIn(f"/{script}\n  Cache-Control: public, max-age=31536000, immutable", headers)
            self.assertIn(f"/{style}\n  Cache-Control: public, max-age=31536000, immutable", headers)
            for path in ("/", "/index.html", "/404.html", "/config.js"):
                self.assertRegex(headers, re.escape(path) + r"\n  Cache-Control: no-cache")
            self.assertIn(f'href="/{style}"', html)
            self.assertIn(f'src="/{script}"', html)
            self.assertIn('src="/config.js"', html)

    def test_email_workspace_has_fixed_callbacks_and_harness_only(self):
        with tempfile.TemporaryDirectory() as temp:
            output = Path(temp) / "guide"
            build_guide.build_guide(output, google_origin=GOOGLE, email_origin=EMAIL,
                                    email_auth_origin=AUTH)
            html = (output / "index.html").read_text()
            text = unescape(html)
            self.assertIn("Google workspace", text)
            self.assertIn("Email workspace", text)
            self.assertIn(EMAIL + "/mcp</code>", html)
            self.assertIn(f"PURSUIT_ORIGIN={EMAIL}", text)
            self.assertIn(f"PURSUIT_AUTH={AUTH}", text)
            self.assertIn("desktop harness", text)
            # Fixed email callback ports and matching commands.
            self.assertIn("callback_port = 19877", text)
            self.assertIn("--callback-port 19878", text)
            self.assertIn('"callback_port": 19876', text)
            self.assertIn('"redirect_uri": "http://127.0.0.1:19876/callback"', text)
            self.assertIn("codex mcp login pursuit-kit-hosted", text)
            # Harness and fixed OpenCode config belong only to the email panel.
            google_panel = text.split('data-workspace-panel="google"', 1)[1].split(
                'data-workspace-panel="email"', 1)[0]
            email_panel = text.split('data-workspace-panel="email"', 1)[1].split(
                'aria-labelledby="permissions-title"', 1)[0]
            self.assertNotIn("desktop harness", google_panel)
            self.assertNotIn("PURSUIT_ORIGIN=", google_panel)
            self.assertNotIn("--callback-port", google_panel)
            self.assertIn(GOOGLE + "/plugins/codex.zip", google_panel)
            self.assertNotIn("/plugins/", email_panel)
            self.assertIn("desktop harness", email_panel)
            self.assertIn("opencode mcp add --global pursuit-kit", google_panel)
            self.assertNotIn("opencode mcp add --global", email_panel)
            data = constants(output)
            self.assertEqual([item["id"] for item in data["workspaces"]], ["google", "email"])
            policy = csp((output / "_headers").read_text())
            self.assertIn("connect-src " + GOOGLE + " " + EMAIL, policy)
            self.assertNotIn(AUTH, policy)

    def test_email_harness_without_auth_origin_and_custom_ports(self):
        with tempfile.TemporaryDirectory() as temp:
            output = Path(temp) / "guide"
            build_guide.build_guide(output, email_origin=EMAIL, codex_port=21001,
                                    claude_code_port=21002, opencode_port=21003)
            html = (output / "index.html").read_text()
            text = unescape(html)
            self.assertIn("operator provides", text)
            self.assertNotIn("PURSUIT_AUTH=", text)
            self.assertIn("callback_port = 21001", text)
            self.assertIn("--callback-port 21002", text)
            self.assertIn('"callback_port": 21003', text)
            self.assertTrue((output / "index.html").exists())

    def test_output_cleans_stale_generated_files_and_refuses_source(self):
        with tempfile.TemporaryDirectory() as temp:
            output = Path(temp) / "guide"
            output.mkdir()
            stale = output / "connect.000000000000.js"
            stale.write_text("old")
            keep = output / "CNAME"
            keep.write_text("example")
            build_guide.build_guide(output, google_origin=GOOGLE)
            self.assertFalse(stale.exists())
            self.assertTrue(keep.exists())
            with self.assertRaises(ValueError):
                build_guide.build_guide(build_guide.ROOT, google_origin=GOOGLE)
            with self.assertRaises(ValueError):
                build_guide.build_guide(build_guide.SOURCE, google_origin=GOOGLE)
            blocked = Path(temp) / "file"
            blocked.write_text("not a directory")
            with self.assertRaises(ValueError):
                build_guide.build_guide(blocked, google_origin=GOOGLE)

    def test_build_is_deterministic(self):
        with tempfile.TemporaryDirectory() as temp:
            first = Path(temp) / "first"
            second = Path(temp) / "second"
            options = dict(google_origin=GOOGLE, email_origin=EMAIL, email_auth_origin=AUTH,
                           guide_origin=PAGES)
            build_guide.build_guide(first, **options)
            build_guide.build_guide(second, **options)
            first_files = {path.name: path.read_bytes() for path in first.iterdir()}
            second_files = {path.name: path.read_bytes() for path in second.iterdir()}
            self.assertEqual(first_files, second_files)

    def test_fixture_origin_is_only_available_with_flag(self):
        with tempfile.TemporaryDirectory() as temp:
            output = Path(temp) / "guide"
            with self.assertRaises(ValueError):
                build_guide.build_guide(output, google_origin="http://127.0.0.1:9123")
            build_guide.build_guide(output, google_origin="http://127.0.0.1:9123", test_fixture=True)
            self.assertIn("http://127.0.0.1:9123/mcp", (output / "index.html").read_text())
            self.assertIn("connect-src http://127.0.0.1:9123", (output / "_headers").read_text())

    def test_external_links_and_local_option_are_ordinary_links(self):
        with tempfile.TemporaryDirectory() as temp:
            output = Path(temp) / "guide"
            build_guide.build_guide(output, google_origin=GOOGLE, email_origin=EMAIL)
            html = (output / "index.html").read_text()
            text = unescape(html)
            self.assertIn('href="https://github.com/KshitijV97/pursuit-kit#clone-and-start"', text)
            self.assertIn('href="https://github.com/KshitijV97/pursuit-kit/blob/main/docs/desktop-onboarding.md#install"',
                          text)
            self.assertIn('href="https://developers.openai.com/codex/mcp/"', text)
            self.assertIn("aria-live=\"polite\"", text)
            self.assertIn("Copy server address", text)
            self.assertIn("Retry", text)


if __name__ == "__main__":
    unittest.main()
