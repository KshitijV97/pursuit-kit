"""Browser and HTTP checks for the generated static connection guide."""
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import socket
import tempfile
import threading
import time
import unittest
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import urlopen

from playwright.sync_api import sync_playwright

from scripts import build_guide


def parse_headers(path):
    rules = {}
    current = None
    for raw in path.read_text().splitlines():
        if not raw.strip():
            continue
        if not raw.startswith((" ", "\t")):
            current = raw.strip()
            rules.setdefault(current, {})
        elif current is not None:
            name, _, value = raw.strip().partition(":")
            rules[current][name.strip().lower()] = value.strip()
    return rules


def matched_headers(rules, path):
    headers = {}
    if "/*" in rules:
        headers.update(rules["/*"])
    if path in rules:
        headers.update(rules[path])
    return headers


class SiteServer:
    def __init__(self, directory):
        self.directory = Path(directory)
        self.requests = []
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                path = urlsplit(self.path).path
                outer.requests.append(path)
                name = "index.html" if path == "/" else path.lstrip("/")
                target = outer.directory / name
                status = 200
                if not target.is_file():
                    target = outer.directory / "404.html"
                    status = 404
                headers = matched_headers(parse_headers(outer.directory / "_headers"), path)
                content = target.read_bytes()
                content_type = {"html": "text/html; charset=utf-8", "css": "text/css; charset=utf-8",
                                "js": "text/javascript; charset=utf-8"}.get(target.suffix.lstrip("."),
                                                                           "application/octet-stream")
                self.send_response(status)
                self.send_header("Content-Type", content_type)
                self.send_header("Content-Length", str(len(content)))
                for key, value in headers.items():
                    self.send_header(key, value)
                self.end_headers()
                self.wfile.write(content)

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.daemon_threads = True
        self.origin = f"http://127.0.0.1:{self.server.server_address[1]}"
        self.thread = threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.02},
                                       daemon=True)

    def start(self):
        self.thread.start()
        return self

    def stop(self):
        self.server.shutdown()
        self.server.server_close()


class APIServer:
    def __init__(self, guide_origin):
        self.guide_origin = guide_origin
        self.requests = []
        self.sequence = []
        self.default = (200, {}, b'{"status":"ready"}')
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                parts = urlsplit(self.path)
                headers = {key.lower(): value for key, value in self.headers.items()}
                record = {"method": "GET", "path": parts.path, "query": parts.query, "headers": headers}
                outer.requests.append(record)
                response = outer.sequence.pop(0) if outer.sequence else outer.default
                if callable(response):
                    response = response(record)
                delay = 0
                if len(response) == 4:
                    status, extra, body, delay = response
                else:
                    status, extra, body = response
                if delay:
                    time.sleep(delay)
                extra = dict(extra)
                extra.setdefault("Access-Control-Allow-Origin", outer.guide_origin)
                extra.setdefault("Access-Control-Expose-Headers", "Retry-After")
                extra.setdefault("Vary", "Origin")
                extra.setdefault("Content-Type", "application/json")
                content = body if isinstance(body, bytes) else body.encode()
                try:
                    self.send_response(status)
                    for key, value in extra.items():
                        self.send_header(key, value)
                    self.send_header("Content-Length", str(len(content)))
                    self.end_headers()
                    self.wfile.write(content)
                except (BrokenPipeError, ConnectionResetError):
                    pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.daemon_threads = True
        self.origin = f"http://127.0.0.1:{self.server.server_address[1]}"
        self.host = f"127.0.0.1:{self.server.server_address[1]}"
        self.thread = threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.02},
                                       daemon=True)

    def start(self):
        self.thread.start()
        return self

    def stop(self):
        self.server.shutdown()
        self.server.server_close()

    def ready_records(self):
        return [item for item in self.requests if item["path"] == "/readyz"]


def free_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


@contextmanager
def site(with_apis=True):
    with tempfile.TemporaryDirectory() as temp:
        output = Path(temp) / "guide"
        output.mkdir()
        static = SiteServer(output).start()
        google = email = None
        try:
            if with_apis:
                google = APIServer(static.origin).start()
                email = APIServer(static.origin).start()
                google_origin, email_origin = google.origin, email.origin
            else:
                # Unreachable local fixture origins prove instructions render without a backend.
                google_origin = f"http://127.0.0.1:{free_port()}"
                email_origin = f"http://127.0.0.1:{free_port()}"
            build_guide.build_guide(output, google_origin=google_origin, email_origin=email_origin,
                                    test_fixture=True)
            yield static, google, email, output
        finally:
            for server in (google, email, static):
                if server is not None:
                    server.stop()


def fetch(url):
    try:
        with urlopen(url, timeout=5) as response:
            return response.status, {key.lower(): value for key, value in response.headers.items()}
    except HTTPError as exc:
        return exc.code, {key.lower(): value for key, value in exc.headers.items()}


class GuideHttp(unittest.TestCase):
    def test_production_headers_served_over_http(self):
        with site(with_apis=False) as (static, _google, _email, output):
            status, headers = fetch(static.origin + "/")
            self.assertEqual(status, 200)
            self.assertEqual(headers["cache-control"], "no-cache")
            policy = headers["content-security-policy"]
            self.assertIn("connect-src http://127.0.0.1:", policy)
            self.assertIn("script-src 'self'", policy)
            self.assertIn("style-src 'self'", policy)
            self.assertIn("frame-ancestors 'none'", policy)
            self.assertIn("object-src 'none'", policy)
            self.assertIn("base-uri 'none'", policy)
            self.assertIn("form-action 'none'", policy)
            self.assertNotIn("unsafe-inline", policy)
            self.assertNotIn("unsafe-eval", policy)
            self.assertNotIn("connect-src *", policy)
            self.assertEqual(headers["referrer-policy"], "no-referrer")
            self.assertEqual(headers["x-content-type-options"], "nosniff")
            self.assertEqual(headers["x-frame-options"], "DENY")

            files = {path.name for path in output.iterdir()}
            script = next(name for name in files if name.startswith("connect."))
            style = next(name for name in files if name.startswith("styles."))
            for path, cache in (("/config.js", "no-cache"), ("/index.html", "no-cache"),
                                ("/404.html", "no-cache"),
                                ("/" + script, "public, max-age=31536000, immutable"),
                                ("/" + style, "public, max-age=31536000, immutable")):
                code, asset_headers = fetch(static.origin + path)
                self.assertEqual(code, 200, path)
                self.assertEqual(asset_headers["cache-control"], cache, path)
                self.assertEqual(asset_headers["referrer-policy"], "no-referrer", path)
                self.assertIn("connect-src", asset_headers["content-security-policy"], path)
            code, missing = fetch(static.origin + "/does-not-exist")
            self.assertEqual(code, 404)
            self.assertEqual(missing["referrer-policy"], "no-referrer")
            self.assertIn("frame-ancestors 'none'", missing["content-security-policy"])

    def test_js_disabled_shows_static_instructions_without_backend(self):
        with site(with_apis=False) as (static, _google, _email, _output), sync_playwright() as playwright:
            browser = playwright.chromium.launch()
            context = browser.new_context(viewport={"width": 375, "height": 900}, java_script_enabled=False)
            page = context.new_page()
            page.goto(static.origin + "/")
            self.assertEqual(page.get_by_role("heading", level=1).inner_text(), "Connect your AI client")
            self.assertTrue(page.locator('[data-workspace-panel="google"]').is_visible())
            self.assertTrue(page.locator('[data-workspace-panel="email"]').is_visible())
            self.assertRegex(page.locator("#endpoint-google").inner_text(), r"^http://127\.0\.0\.1:\d+/mcp$")
            self.assertRegex(page.locator("#endpoint-email").inner_text(), r"^http://127\.0\.0\.1:\d+/mcp$")
            self.assertIn("opencode mcp add --global pursuit-kit", page.content())
            self.assertIn("Install the Mac harness", page.content())
            self.assertIn("What you approve", page.content())
            self.assertIn("Clone and start the local app", page.content())
            self.assertTrue(page.evaluate("document.documentElement.scrollWidth <= window.innerWidth"))
            self.assertEqual(static.requests.count("/readyz"), 0)
            browser.close()


class GuideBrowser(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.playwright = sync_playwright().start()
        cls.browser = cls.playwright.chromium.launch()

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.playwright.stop()

    def context(self, **options):
        context = self.browser.new_context(**options)
        self.addCleanup(context.close)
        return context

    def test_layout_at_three_widths_and_no_requests_before_selection(self):
        with site() as (static, google, email, _output):
            for width in (375, 768, 1440):
                with self.subTest(width=width):
                    page = self.context(viewport={"width": width, "height": 1000}).new_page()
                    before = len(google.ready_records()) + len(email.ready_records())
                    page.goto(static.origin + "/")
                    page.wait_for_timeout(250)
                    self.assertEqual(len(google.ready_records()) + len(email.ready_records()), before)
                    self.assertTrue(page.locator('[data-workspace-panel="google"]').is_visible())
                    self.assertFalse(page.locator('[data-workspace-panel="email"]').is_visible())
                    self.assertIn("Google workspace", page.locator("#guide").inner_text())
                    self.assertIn("http://127.0.0.1:", page.locator("#endpoint-google").inner_text())
                    self.assertTrue(page.locator("#connect-button").is_visible())
                    self.assertTrue(page.locator(".local-option").is_visible())
                    self.assertTrue(page.evaluate("document.documentElement.scrollWidth <= window.innerWidth"))

    def test_readiness_cases_and_retry(self):
        with site() as (static, google, email, _output):
            context = self.context(viewport={"width": 768, "height": 1000})
            page = context.new_page()
            page.set_default_timeout(6000)

            def prepare(google_response=None, google_sequence=None):
                google.default = google_response or (200, {}, b'{"status":"ready"}')
                google.sequence = list(google_sequence or [])
                google.requests.clear()
                email.requests.clear()
                page.goto(static.origin + "/")
                self.assertEqual(len(google.requests), 0)
                self.assertEqual(len(email.requests), 0)

            def wait_state(state):
                page.wait_for_selector(f'#guide[data-state="{state}"]', state="attached")

            prepare()
            page.get_by_role("button", name="Connect", exact=True).click()
            wait_state("ready")
            self.assertIn("is ready", page.locator("#readiness-status").inner_text())
            self.assertEqual(len(google.requests), 1)
            page.wait_for_timeout(400)
            self.assertEqual(len(google.requests), 1)
            request = google.requests[0]
            self.assertEqual(request["method"], "GET")
            self.assertEqual(request["path"], "/readyz")
            self.assertEqual(request["query"], "")
            self.assertEqual(request["headers"].get("origin"), static.origin)
            self.assertNotIn("authorization", request["headers"])
            self.assertNotIn("cookie", request["headers"])
            self.assertNotIn("referer", request["headers"])
            self.assertFalse(page.locator("#retry-button").is_visible())

            prepare(google_sequence=[(503, {"Retry-After": "0"}, b'{"status":"unavailable"}'),
                                     (200, {}, b'{"status":"ready"}')])
            page.get_by_role("button", name="Connect", exact=True).click()
            wait_state("ready")
            self.assertEqual(len(google.requests), 2)

            for response in (
                (200, {"Content-Type": "application/json"}, b"not json"),
                (200, {"Content-Type": "application/json"}, b'{"status":"ready","extra":true}'),
                (200, {"Content-Type": "text/html"}, b"<html>Render loading</html>"),
                (404, {}, b"{}"),
                (503, {"Retry-After": "60"}, b'{"status":"unavailable"}'),
                (302, {"Location": google.origin + "/should-not-be-requested"}, b""),
            ):
                with self.subTest(status=response[0], content=response[2][:20]):
                    prepare(google_response=response)
                    page.get_by_role("button", name="Connect", exact=True).click()
                    wait_state("unavailable")
                    self.assertEqual(len(google.requests), 1)
                    self.assertEqual(google.requests[0]["path"], "/readyz")
                    self.assertNotIn("is ready", page.locator("#readiness-message").inner_text())
                    self.assertTrue(page.locator("#retry-button").is_visible())

            prepare(google_response=(503, {"Retry-After": "0"}, b'{"status":"unavailable"}'))
            page.get_by_role("button", name="Connect", exact=True).click()
            wait_state("unavailable")
            self.assertEqual(len(google.requests), 3)

            # Manual retry after an unavailable result.
            prepare(google_response=(404, {}, b"{}"))
            page.get_by_role("button", name="Connect", exact=True).click()
            wait_state("unavailable")
            google.default = (200, {}, b'{"status":"ready"}')
            page.locator("#retry-button").click()
            wait_state("ready")
            self.assertEqual(len(google.requests), 2)
            self.assertFalse(page.locator("#retry-button").is_visible())

    def test_slow_startup_hint_cancel_switch_clipboard_and_keyboard(self):
        with site() as (static, google, email, _output):
            page = self.context(viewport={"width": 375, "height": 900}).new_page()
            page.set_default_timeout(7000)
            google.default = (200, {}, b'{"status":"ready"}', 2.6)
            page.goto(static.origin + "/")
            started = time.monotonic()
            page.get_by_role("button", name="Connect", exact=True).click()
            self.assertEqual(page.locator("#guide").get_attribute("data-state"), "checking")
            self.assertFalse(page.locator("#readiness-hint").is_visible())
            page.wait_for_selector("#readiness-hint:not([hidden])", timeout=4000)
            self.assertGreaterEqual(time.monotonic() - started, 1.8)
            self.assertEqual(page.locator("#readiness-hint").inner_text(),
                             "Starting your workspace. You can copy the setup steps now.")
            page.wait_for_selector("#guide[data-state=\"ready\"]", state="attached")
            self.assertEqual(len(google.ready_records()), 1)

            google.requests.clear()
            email.requests.clear()
            google.default = (200, {}, b'{"status":"ready"}', 1.5)
            email.default = (200, {}, b'{"status":"ready"}')
            page.goto(static.origin + "/")
            connect = page.get_by_role("button", name="Connect", exact=True)
            connect.click()
            connect.click()
            connect.click()
            page.wait_for_timeout(150)
            self.assertEqual(len(google.ready_records()), 1)
            page.locator('input[name="workspace"][value="email"]').check()
            page.wait_for_selector("#guide[data-state=\"ready\"]", state="attached")
            self.assertIn(email.host + " is ready", page.locator("#readiness-message").inner_text())
            self.assertTrue(page.locator('[data-workspace-panel="email"]').is_visible())
            self.assertFalse(page.locator('[data-workspace-panel="google"]').is_visible())
            self.assertGreaterEqual(len(email.ready_records()), 1)
            page.wait_for_timeout(1700)
            self.assertIn(email.host + " is ready", page.locator("#readiness-message").inner_text())
            self.assertNotIn(google.host, page.locator("#readiness-message").inner_text())

            # Keyboard: radio selection and Enter on Connect start the selected workspace.
            keyboard = self.context(viewport={"width": 768, "height": 900}).new_page()
            keyboard.goto(static.origin + "/")
            keyboard.keyboard.press("Tab")
            self.assertEqual(keyboard.evaluate("document.activeElement.className"), "skip-link")
            keyboard.locator('input[name="workspace"][value="google"]').focus()
            google.requests.clear()
            email.requests.clear()
            keyboard.keyboard.press("ArrowRight")
            keyboard.wait_for_selector('#guide[data-state="ready"]', state="attached")
            self.assertTrue(keyboard.locator('input[name="workspace"][value="email"]').is_checked())
            keyboard.locator("#connect-button").focus()
            keyboard.keyboard.press("Enter")
            keyboard.wait_for_selector('#guide[data-state="ready"]', state="attached")
            self.assertGreaterEqual(len(email.ready_records()), 1)

            # Clipboard denial is announced without hiding the address.
            clipboard = self.context(viewport={"width": 768, "height": 900}).new_page()
            clipboard.add_init_script(
                "Object.defineProperty(navigator, 'clipboard', { configurable: true,"
                " value: { writeText: () => Promise.reject(new Error('denied')) } });")
            clipboard.goto(static.origin + "/")
            clipboard.locator(".workspace-panel:not([hidden]) .copy-button").click()
            clipboard.wait_for_selector(".workspace-panel:not([hidden]) .copy-status:has-text('Copy failed')",
                                        state="attached")
            self.assertEqual(clipboard.locator(".workspace-panel:not([hidden]) .copy-status").inner_text(),
                             "Copy failed. Select the server address and copy it manually.")
            self.assertIn("/mcp", clipboard.locator("#endpoint-google").inner_text())

            copied = self.context(viewport={"width": 768, "height": 900}).new_page()
            copied.add_init_script(
                "Object.defineProperty(navigator, 'clipboard', { configurable: true,"
                " value: { writeText: async text => { window.__copied = text; } } });")
            copied.goto(static.origin + "/")
            endpoint = copied.locator("#endpoint-google").inner_text()
            copied.locator(".workspace-panel:not([hidden]) .copy-button").click()
            copied.wait_for_selector(".workspace-panel:not([hidden]) .copy-status:has-text('copied')",
                                     state="attached")
            self.assertEqual(copied.evaluate("window.__copied"), endpoint)

            # Switching away during a Retry-After backoff cancels the pending retry.
            google.requests.clear()
            google.default = (503, {"Retry-After": "1"}, b'{"status":"unavailable"}')
            page.locator('input[name="workspace"][value="google"]').check()
            page.wait_for_timeout(150)
            self.assertEqual(len(google.ready_records()), 1)
            page.locator('input[name="workspace"][value="email"]').check()
            page.wait_for_selector('#guide[data-state="ready"]', state="attached")
            page.wait_for_timeout(1200)
            self.assertEqual(len(google.ready_records()), 1)

    def test_reduced_motion_and_mobile_usable(self):
        context = self.context(viewport={"width": 375, "height": 900}, reduced_motion="reduce")
        with site(with_apis=False) as (static, _google, _email, _output):
            page = context.new_page()
            page.goto(static.origin + "/")
            self.assertEqual(page.locator(".panel").first.evaluate(
                "element => getComputedStyle(element).transitionDuration"), "0s")
            self.assertTrue(page.evaluate("document.documentElement.scrollWidth <= window.innerWidth"))
            page.locator("#connect-button").focus()
            self.assertEqual(page.evaluate("document.activeElement.id"), "connect-button")


if __name__ == "__main__":
    unittest.main()
