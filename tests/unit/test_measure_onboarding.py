"""Sanitized, one-shot onboarding timing script."""
import json
from pathlib import Path
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from scripts import measure_onboarding as measure


class Handler(BaseHTTPRequestHandler):
    responses = {}
    requests = []
    delay = 0.0

    def log_message(self, *args):
        pass

    def handle_one(self):
        type(self).requests.append({
            "method": self.command, "path": self.path,
            "authorization": self.headers.get("Authorization"),
            "content_type": self.headers.get("Content-Type"),
        })
        status, headers, body = type(self).responses.get(self.path, (404, {}, b"{}"))
        if type(self).delay:
            time.sleep(type(self).delay)
        self.send_response(status)
        for name, value in headers.items():
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(body)

    do_GET = handle_one
    do_POST = handle_one


class MeasureOnboarding(unittest.TestCase):
    def setUp(self):
        self.responses = {}
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), type("Fixture", (Handler,), {
            "responses": self.responses, "requests": []}))
        self.origin = f"http://127.0.0.1:{self.server.server_address[1]}"
        self.thread = threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True)
        self.thread.start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.output = Path(self.temp.name) / "sample.json"

    @property
    def requests(self):
        return self.server.RequestHandlerClass.requests

    def run_measure(self, *args):
        return measure.main(["--origin", self.origin, "--output", str(self.output), *args])

    def record(self):
        return json.loads(self.output.read_text())

    def test_origin_validation_is_strict(self):
        with self.assertRaises(ValueError):
            measure.validate_origin("https://staging.example.run.app")
        self.assertEqual(
            measure.validate_origin("https://staging.example.run.app", ["https://staging.example.run.app"]),
            "https://staging.example.run.app")
        for value in ("https://user:pass@staging.example.run.app", "https://staging.example.run.app/",
                      "https://staging.example.run.app/path", "https://staging.example.run.app?x=1",
                      "https://staging.example.run.app#x", "http://staging.example.run.app",
                      "ftp://127.0.0.1", "https://staging.example.run.app:8443"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                measure.validate_origin(value, [value.rstrip("/")])
        self.assertEqual(measure.validate_origin(measure.DEFAULT_ORIGIN), "http://127.0.0.1:8000")
        self.assertEqual(measure.validate_origin("http://localhost:8123"), "http://localhost:8123")

    def test_requires_scenario_and_output(self):
        with self.assertRaises(SystemExit):
            measure.parse_args([])
        with self.assertRaises(SystemExit):
            measure.parse_args(["--scenario", "readyz"])
        with self.assertRaises(SystemExit):
            measure.main(["--scenario", "readyz", "--output", str(self.output),
                          "--origin", "https://staging.example.run.app"])

    def test_readyz_success_is_one_attempt_and_sanitized(self):
        self.responses["/readyz"] = (200, {"Content-Type": "application/json; charset=utf-8",
                                            "X-Secret": "canary-header"},
                                     b'{"status":"ready"}')
        self.assertEqual(self.run_measure("--scenario", "readyz", "--release", "abc123",
                                          "--region", "local", "--start-classification", "cold-instance"), 0)
        record = self.record()
        self.assertEqual(record["scenario"], "readyz")
        self.assertEqual(record["release_id"], "abc123")
        self.assertEqual(record["region"], "local")
        self.assertEqual(record["start_classification"], "cold-instance")
        self.assertEqual(record["response_class"], "ready")
        self.assertEqual(record["logical_attempts"], 1)
        self.assertIsNotNone(record["elapsed_ms"])
        self.assertIn("discovery_ms", record)
        self.assertIn("unauthenticated_mcp_challenge_ms", record)
        self.assertEqual(len(self.requests), 1)
        self.assertNotIn("canary", self.output.read_text())

    def test_readyz_render_page_is_invalid_and_redirect_is_not_followed(self):
        self.responses["/readyz"] = (200, {"Content-Type": "text/html"}, b"<html>Render loading</html>")
        self.run_measure("--scenario", "readyz")
        self.assertEqual(self.record()["response_class"], "invalid")
        self.assertEqual(len(self.requests), 1)

        self.requests.clear()
        self.responses["/readyz"] = (302, {"Location": "/other"}, b"")
        self.responses["/other"] = (200, {"Content-Type": "application/json"}, b'{"status":"ready"}')
        self.run_measure("--scenario", "readyz")
        record = self.record()
        self.assertEqual(record["response_class"], "redirect")
        self.assertEqual(record["http_redirects"], 1)
        self.assertEqual([item["path"] for item in self.requests], ["/readyz"])

    def test_readyz_unavailable_with_retry_after_is_classified(self):
        self.responses["/readyz"] = (503, {"Content-Type": "application/json", "Retry-After": "5"},
                                     b'{"status":"unavailable"}')
        self.run_measure("--scenario", "readyz")
        self.assertEqual(self.record()["response_class"], "unavailable")
        self.assertEqual(len(self.requests), 1)

    def test_mcp_challenge_checks_401_without_auth(self):
        self.responses["/mcp"] = (401, {"WWW-Authenticate": 'Bearer resource_metadata="https://example.test/x"',
                                        "Content-Type": "application/json"}, b"{}")
        self.run_measure("--scenario", "mcp-challenge")
        record = self.record()
        self.assertEqual(record["response_class"], "challenge")
        self.assertIsNotNone(record["unauthenticated_mcp_challenge_ms"])
        self.assertEqual(len(self.requests), 1)
        self.assertEqual(self.requests[0]["method"], "POST")
        self.assertIsNone(self.requests[0]["authorization"])
        self.assertNotIn("Bearer", self.output.read_text())

    def test_discovery_requires_matching_issuer(self):
        self.responses["/.well-known/oauth-authorization-server"] = (
            200, {"Content-Type": "application/json"},
            json.dumps({"issuer": self.origin}).encode())
        self.run_measure("--scenario", "discovery")
        record = self.record()
        self.assertEqual(record["response_class"], "ok")
        self.assertIsNotNone(record["discovery_ms"])
        self.responses["/.well-known/oauth-authorization-server"] = (
            200, {"Content-Type": "application/json"}, b'{"issuer":"https://other.example"}')
        self.run_measure("--scenario", "discovery")
        self.assertEqual(self.record()["response_class"], "invalid")

    def test_guide_needs_static_marker(self):
        self.responses["/"] = (200, {"Content-Type": "text/html"},
                               b"<h1>Connect your AI client</h1>")
        self.run_measure("--scenario", "guide")
        record = self.record()
        self.assertEqual(record["response_class"], "ok")
        self.assertEqual(record["first_usable_ui_ms"], record["elapsed_ms"])
        self.responses["/"] = (200, {"Content-Type": "text/html"}, b"<h1>Other page</h1>")
        self.run_measure("--scenario", "guide")
        self.assertEqual(self.record()["response_class"], "invalid")

    def test_oauth_marks_do_not_contact_network(self):
        self.run_measure("--scenario", "oauth", "--start-classification", "warm",
                         "--mark", "first-usable-ui=120.5", "--mark", "discovery=250",
                         "--mark", "unauthenticated-mcp-challenge=400", "--mark", "consent=900",
                         "--mark", "first-open-workspace=1400", "--redirects", "3", "--user-actions", "2")
        record = self.record()
        self.assertEqual(record["response_class"], "manual")
        self.assertEqual(record["first_usable_ui_ms"], 120.5)
        self.assertEqual(record["discovery_ms"], 250.0)
        self.assertEqual(record["unauthenticated_mcp_challenge_ms"], 400.0)
        self.assertEqual(record["consent_ms"], 900.0)
        self.assertEqual(record["first_open_workspace_ms"], 1400.0)
        self.assertEqual(record["http_redirects"], 3)
        self.assertEqual(record["deliberate_user_actions"], 2)
        self.assertEqual(self.requests, [])
        with self.assertRaises(SystemExit):
            self.run_measure("--scenario", "oauth")

    def test_timeout_is_classified_without_leaking_body(self):
        self.responses["/readyz"] = (200, {"Content-Type": "application/json"},
                                     b'{"status":"ready","leak":"canary-timeout"}')
        self.server.RequestHandlerClass.delay = 0.25
        try:
            rc = measure.main(["--origin", self.origin, "--scenario", "readyz",
                               "--output", str(self.output), "--timeout", "0.05"])
        finally:
            self.server.RequestHandlerClass.delay = 0.0
        self.assertEqual(rc, 0)
        record = self.record()
        self.assertEqual(record["response_class"], "timeout")
        self.assertEqual(record["logical_attempts"], 1)
        self.assertNotIn("canary", self.output.read_text())

    def test_network_failure_is_classified_without_error_text(self):
        self.server.shutdown()
        self.server.server_close()
        measure.main(["--origin", self.origin, "--scenario", "readyz", "--output", str(self.output)])
        record = self.record()
        self.assertEqual(record["response_class"], "network_error")
        self.assertEqual(record["logical_attempts"], 1)


if __name__ == "__main__":
    unittest.main()
