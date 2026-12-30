import base64
from dataclasses import replace
from io import BytesIO
import json
import os
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit
from zipfile import ZipFile

from starlette.testclient import TestClient

from hosted.config import Settings
from hosted.store import Account, database
from hosted.web import create_app
from tests.fixtures import JOB, PROFILE, sourced
from tests.hosted.test_paid_workspace import HostedClientMixin, ORIGIN, OTHER, OWNER


class GoogleIdentity:
    verified = True
    provider = "google"
    method = "oauth"

    def claims(self, token, require_mfa=True):
        assert not require_mfa
        return {"sub": token, "email": token + "@example.test",
                "app_metadata": {"provider": self.provider}, "amr": [{"method": self.method}]}

    def call(self, method, path, data=None, token=None):
        if path == "/token?grant_type=pkce":
            assert data["code_verifier"]
            return {"access_token": data["auth_code"]}
        if path == "/user":
            email = token + "@example.test"
            return {"id": token, "email": email, "email_confirmed_at": "2026-01-01",
                    "identities": [{"provider": "google", "identity_data": {
                        "email": email, "email_verified": self.verified}}]}
        assert path == "/logout?scope=local"


class PublicGoogle(HostedClientMixin, unittest.TestCase):
    def setUp(self):
        self.settings = Settings(ORIGIN, "sqlite://", "https://example.supabase.co", "test",
                                 base64.b64encode(b"\xfb\xff" + os.urandom(30)).decode(), "", "", "", public_google=True,
                                 gemini_redirect="https://oauth-redirect.googleusercontent.com/r/example")
        self.sessions = database("sqlite://")
        self.identity = GoogleIdentity()
        app = create_app(self.settings, self.sessions, self.identity)
        self.client = TestClient(app, base_url=ORIGIN, follow_redirects=False)
        self.client.__enter__()
        self.addCleanup(self.client.__exit__, None, None, None)

    def google(self, subject):
        response = self.client.get("/auth/google")
        params = parse_qs(urlsplit(response.headers["location"]).query)
        self.assertEqual(params["provider"], ["google"])
        self.assertEqual(params["code_challenge_method"], ["s256"])
        self.assertEqual(params["redirect_to"], [ORIGIN + "/auth/google/callback"])
        return self.client.get("/auth/google/callback?code=" + subject)

    def connect(self, redirect, name, first=False, tools=True):
        verifier = "d" * 48
        client_id, consent = self.authorization(verifier, redirect)
        page = self.client.get(consent)
        if first:
            self.assertIn("Continue with Google", self.client.get(page.headers["location"]).text)
            self.assertEqual(self.google(OWNER).headers["location"], consent)
            page = self.client.get(consent)
        self.assertIn("Allow " + name, page.text)
        self.assertIn(redirect, page.text)
        self.assertIn(urlsplit(redirect).netloc, page.headers["content-security-policy"])
        self.assertEqual("Start your career profile" in page.text, first)
        data = {"request": parse_qs(urlsplit(consent).query)["request"][0], "manage": "yes", "allow": "yes"}
        if first:
            data.update(name=PROFILE["name"], tools="yes" if tools else "")
        result = self.form("/connect/client", data, page.text)
        location = result.headers["location"]
        self.assertEqual(location.split("?")[0], redirect)
        code = parse_qs(urlsplit(location).query)["code"][0]
        grant = self.client.post("/token", data={"grant_type": "authorization_code", "client_id": client_id,
            "code": code, "redirect_uri": redirect, "code_verifier": verifier}).json()
        token = self.client.post("/token", data={"grant_type": "refresh_token", "client_id": client_id,
            "refresh_token": grant["refresh_token"]}).json()["access_token"]
        return token, client_id

    def call(self, token, name, **args):
        result = self.rpc(token, "tools/call", {"name": name, "arguments": args}).json()["result"]
        self.assertFalse(result.get("isError"), result)
        return result.get("structuredContent") or json.loads(result["content"][0]["text"])

    def test_google_only_and_isolated_accounts(self):
        self.assertIn("Continue with Google", self.client.get("/sign-up").text)
        self.assertEqual(self.client.post("/sign-in").status_code, 404)
        for path in ("/authenticator", "/reset-password", "/activate", "/billing/checkout"):
            self.assertEqual(self.client.get(path).status_code, 404)
        self.assertEqual(self.client.get("/auth/google/callback?code=" + OWNER).status_code, 400)
        for attr, value in (("provider", "email"), ("method", "password"), ("verified", False)):
            with patch.object(self.identity, attr, value):
                self.assertEqual(self.google(OWNER).status_code, 400)
                self.assertEqual(self.client.get("/profile").status_code, 401)
        with self.sessions() as db:
            self.assertIsNone(db.get(Account, OWNER))
        self.assertEqual(self.google(OWNER).headers["location"], "/")
        self.form("/profile", PROFILE)
        self.assertIn(PROFILE["name"], self.client.get("/profile").text)
        self.form("/sign-out", {}, self.client.get("/").text)
        self.assertEqual(self.client.get("/profile").status_code, 401)
        self.assertEqual(self.google(OTHER).headers["location"], "/")
        self.assertNotIn(PROFILE["name"], self.client.get("/profile").text)
        self.assertNotIn("Stripe", self.client.get("/?skip=1").text)

    def test_authorize_all_clients_and_revoke_download(self):
        clients = [(self.settings.codex_callback(ORIGIN, 51111), "Codex"),
                   ("http://localhost:51002/callback", "Claude Code"),
                   ("http://127.0.0.1:53287/callback", "OpenCode"),
                   ("https://antigravity.google/oauth-callback", "Antigravity"),
                   ("https://antigravity.google.com/oauth/callback", "Antigravity Remote"),
                   (self.settings.chatgpt_redirect, "ChatGPT"), (self.settings.claude_redirect, "Claude"),
                   (self.settings.gemini_redirect, "Gemini")]
        for index, (url, name) in enumerate(clients):
            token, client_id = self.connect(url, name, first=index == 0)
            self.assertEqual(self.call(token, "review_career")["compute"]["client"], name)
        with self.sessions() as db:
            profile = db.get(Account, OWNER).profile
            self.assertEqual(profile["name"], PROFILE["name"])
        view = self.call(token, "review_career")
        fact = "Built a scheduler for 3 services using Python."
        staged = self.call(token, "import_career", revision=view["revision"], kind="Resume", label="CV",
                           content=fact, heading="Engineer at Example")
        self.call(token, "resolve_career", revision=staged["revision"], id=staged["pending"][0]["id"], value=fact)
        token, client_id = self.connect(clients[0][0], "Codex")
        evidence = self.call(token, "prepare_resume", job_description=JOB)["evidence"]
        self.assertEqual(evidence[0]["evidence"], fact)
        draft = self.call(token, "submit_resume", job_description=JOB, role_label="Platform",
                          bullets=[sourced(evidence[0], "Built a Python scheduler for 3 services.")])
        key = {"run_id": draft["run_id"]}
        approved = self.call(token, "approve_resume", **key, revision=0, confirm=True)
        link = self.call(token, "export_resume", **key, revision=approved["revision"], format="pdf")["download_url"]
        self.assertEqual(self.client.get(link).status_code, 200)
        self.google(OTHER)
        self.assertEqual(self.client.get("/runs/" + key["run_id"]).status_code, 404)
        self.form("/profile", {"name": "Other"})
        other, _ = self.connect(self.settings.claude_redirect, "Claude")
        self.assertEqual(self.call(other, "get_resume")["resumes"], [])
        self.google(OWNER)
        self.form("/connect/disconnect", {"client": client_id}, self.client.get("/").text)
        self.assertEqual(self.client.get(link).status_code, 404)
        self.assertEqual(self.rpc(token, "tools/list", {}).status_code, 401)
        self.assertEqual(self.rpc(other, "tools/list", {}).status_code, 200)

    def test_codex_needs_posting_text_and_reviewed_imports(self):
        token, _ = self.connect(self.settings.codex_redirect, "Codex", first=True)
        view = self.call(token, "review_career")
        fact = "Built Python services for distributed workflow orchestration."
        staged = self.call(token, "import_career", revision=view["revision"], kind="Resume",
                           label="Test", heading="Engineer at Example", content=fact)
        link = "https://example.test/careers/software-engineer?ref=kubernetes"
        posting = f"{link}\n{JOB}"

        def check_error(tool, job, expected, **extra):
            data = {"name": tool, "arguments": {"job_description": job, **extra}}
            result = self.rpc(token, "tools/call", data).json()["result"]
            self.assertTrue(result["isError"])
            self.assertIn(expected, result["content"][0]["text"])

        check_error("prepare_resume", posting, "review_career")
        self.call(token, "resolve_career", revision=staged["revision"], id=staged["pending"][0]["id"], value=fact)
        check_error("prepare_resume", link, "posting text")
        check_error("prepare_resume", f"[Apply]({link})", "posting text")
        prepared = self.call(token, "prepare_resume", job_description=posting)
        self.assertEqual(prepared, self.call(token, "prepare_resume", job_description=JOB))
        bullet = sourced(prepared["evidence"][0], fact)
        check_error("submit_resume", link, "posting text", role_label="Test", bullets=[bullet])
        self.assertEqual(self.call(token, "get_resume")["resumes"], [])
        draft = self.call(token, "submit_resume", job_description=posting, role_label="Test", bullets=[bullet])
        self.assertEqual(draft["preview"][0]["evidence_id"], bullet["id"])
        self.assertFalse(draft["approved"])

    def test_consent_and_redirect_restrictions(self):
        for url in ("http://localhost:52345/callback?next=x", "http://127.0.0.1:51234/callback/wrong",
                    "http://localhost.example.org:52345/callback", "http://127.0.0.1:80/callback",
                    "https://antigravity.google/oauth-callback/extra", "https://example.test/oauth-callback"):
            self.assertIsNone(self.settings.client_for(url))
        self.google(OWNER)
        _, consent = self.authorization("d" * 48, self.settings.codex_redirect)
        data = {"request": parse_qs(urlsplit(consent).query)["request"][0], "name": "Ignored", "tools": "yes"}
        result = self.form("/connect/client", data, self.client.get(consent).text)
        self.assertIn("access_denied", result.headers["location"])
        with self.sessions() as db:
            self.assertEqual(db.get(Account, OWNER).profile, {})
        self.client.cookies.clear()
        token, _ = self.connect(self.settings.codex_redirect, "Codex", first=True, tools=False)
        self.assertTrue(self.rpc(token, "tools/call", {"name": "review_career", "arguments": {}}).json()["result"]["isError"])

    def test_privacy_before_login(self):
        for path in ("/", "/sign-in", "/connect"):
            self.assertIn('href="/privacy"', self.client.get(path).text)
        with patch.dict(os.environ, {"PUBLIC_SUPPORT_EMAIL": "support@example.test"}):
            page = self.client.get("/privacy")
            self.assertEqual(page.status_code, 200)
            self.assertIn("mailto:support@example.test", page.text)
            self.assertIn("Supabase Auth", page.text)
            self.assertNotIn("{support}", page.text)

    def test_public_configuration_and_packages(self):
        env = {"PUBLIC_URL": ORIGIN, "DATABASE_URL": "sqlite://", "SUPABASE_URL": self.settings.supabase_url,
               "HOSTED_COOKIE_KEY": self.settings.cookie_key, "SUPABASE_PUBLISHABLE_KEY": "test", "PURSUIT_PUBLIC_GOOGLE": "true"}
        with patch.dict(os.environ, env, clear=True):
            self.assertTrue(Settings.from_env().public_google)
        for change in ({"stripe_key": "sk_test_x"}, {"owner_id": OWNER}, {"recovery_email": True}):
            with self.assertRaises(RuntimeError):
                replace(self.settings, **change)
        discovery = "/.well-known/oauth-protected-resource"
        self.assertEqual(self.client.get(discovery).json()["resource"], ORIGIN + "/mcp")
        self.assertEqual(self.client.get(discovery).json(), self.client.get(discovery + "/mcp").json())
        self.assertIn(ORIGIN + "/mcp", self.client.get("/connect").text)
        for client, filename in (("codex", "mcp.json"), ("claude-code", ".mcp.json"), ("antigravity", "mcp_config.json")):
            with ZipFile(BytesIO(self.client.get("/plugins/" + client + ".zip").content)) as archive:
                server = json.loads(archive.read(filename))["mcpServers"]["pursuit-kit"]
                self.assertEqual(server.get("url") or server.get("serverUrl"), ORIGIN + "/mcp")
                self.assertNotIn("command", server)
        self.assertEqual(self.client.get("/plugins/unknown.zip").status_code, 404)

    def test_browser_connects_from_the_client(self):
        from playwright.sync_api import sync_playwright

        callback = self.settings.codex_callback(ORIGIN, 51557)
        _, consent = self.authorization("d" * 48, callback)

        # Playwright intercepts only the first request in a redirect chain. Follow the
        # intermediate redirects in the test client, replacing just the provider.
        def serve(route):
            request = route.request
            response = self.client.request(request.method, request.url,
                                           headers=request.all_headers(),
                                           content=request.post_data_buffer)
            while response.is_redirect:
                target = response.headers["location"]
                if target.startswith(callback + "?"):
                    route.fulfill(status=200, body=target, content_type="text/plain")
                    return
                if target.startswith(self.settings.supabase_url + "/auth/v1/authorize?"):
                    target = "/auth/google/callback?code=" + OWNER
                self.assertTrue(target.startswith("/"))
                response = self.client.get(target)
            headers = dict(response.headers)
            headers.pop("set-cookie", None)
            route.fulfill(status=response.status_code, headers=headers, body=response.content)

        with sync_playwright() as playwright:
            browser = playwright.chromium.launch()
            page = browser.new_page(viewport={"width": 375, "height": 750})
            page.set_default_timeout(5000)
            page.route("**/*", serve)
            page.goto(ORIGIN + "/connect")
            self.assertEqual(page.get_by_label("Server URL").input_value(), ORIGIN + "/mcp")
            self.assertTrue(page.evaluate("document.documentElement.scrollWidth <= innerWidth"))
            page.goto(ORIGIN + consent)
            page.get_by_text("Continue with Google").click()
            page.get_by_label("Resume name").fill("Alex Test")
            page.get_by_label("Let connected apps").check()
            self.assertTrue(page.evaluate("document.documentElement.scrollWidth <= innerWidth"))
            page.get_by_role("button", name="Allow Codex").click()
            target = page.locator("body").inner_text()
            self.assertTrue(target.startswith(callback + "?"), target)
            self.assertEqual(parse_qs(urlsplit(target).query)["state"], ["test-state"])
            browser.close()

    def test_inline_connect_login_both_flag_states_and_first_profile(self):
        for inline in (False, True):
            with self.subTest(inline=inline):
                settings = replace(self.settings, inline_connect_login=inline)
                sessions = database("sqlite://")
                identity = GoogleIdentity()
                app = create_app(settings, sessions, identity)
                with TestClient(app, base_url=ORIGIN, follow_redirects=False) as client:
                    with patch.object(self, "client", client), patch.object(self, "settings", settings):
                        _, consent = self.authorization("d" * 48, settings.codex_redirect)
                        signed_out = client.get(consent)
                        if inline:
                            self.assertEqual(signed_out.status_code, 200)
                            self.assertIn("Connect Codex", signed_out.text)
                            self.assertIn("Continue with Google", signed_out.text)
                            self.assertIn('href="/auth/google"', signed_out.text)
                            page = signed_out
                        else:
                            self.assertEqual(signed_out.status_code, 303)
                            self.assertIn("/sign-in?connect=", signed_out.headers["location"])
                            page = client.get(signed_out.headers["location"])
                            self.assertEqual(page.status_code, 200)
                        self.assertIn("Continue with Google", page.text)
                        auth = client.get("/auth/google")
                        self.assertEqual(auth.status_code, 303)
                        params = parse_qs(urlsplit(auth.headers["location"]).query)
                        self.assertEqual(params["redirect_to"], [ORIGIN + "/auth/google/callback"])
                        callback = client.get("/auth/google/callback?code=" + OWNER)
                        self.assertEqual(callback.status_code, 303)
                        self.assertEqual(callback.headers["location"], consent)
                        screen = client.get(consent)
                        self.assertIn("Start your career profile", screen.text)
                        self.assertIn(settings.codex_redirect, screen.text)
                        self.assertIn("Allow Codex", screen.text)
                        handle = parse_qs(urlsplit(consent).query)["request"][0]
                        allowed = self.form("/connect/client", {
                            "request": handle, "allow": "yes", "manage": "yes",
                            "name": PROFILE["name"], "tools": "yes"}, screen.text)
                        self.assertEqual(allowed.status_code, 303)
                        self.assertTrue(allowed.headers["location"].startswith(
                            settings.codex_redirect + "?"))
                        with sessions() as db:
                            account = db.get(Account, OWNER)
                            self.assertEqual(account.profile["name"], PROFILE["name"])
                            self.assertTrue(account.profile["allowCareerTools"])
