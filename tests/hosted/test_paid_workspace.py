import base64
import json
import re
import time
import unittest
from hashlib import sha256
from urllib.parse import parse_qs, urlsplit
from unittest.mock import patch

import stripe
from cryptography.fernet import Fernet
from starlette.testclient import TestClient

from hosted.billing import StripeBilling
from hosted.config import Settings
from hosted.identity import IdentityError, SupabaseIdentity
from hosted.store import Account, Run, database
from hosted.web import create_app
from tests.fixtures import JOB, OUTPUT, PROFILE

OWNER = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"
OTHER = "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb"
FACTOR = "cccccccc-cccc-cccc-cccc-cccccccccccc"
ORIGIN = "http://localhost"


class FakeIdentity:
    def __init__(self):
        self.calls = []

    def sign_in(self, email, password):
        if password != "test-password":
            raise IdentityError("Sign-in failed.")
        return ("other" if email.startswith("other") else "owner") + "-password"

    def claims(self, token, require_mfa=True):
        if require_mfa and not token.endswith("-verified"):
            raise IdentityError("MFA required.")
        return {"sub": OTHER if token.startswith("other") else OWNER, "email": "owner@example.test"}

    def factors(self, token):
        return [{"id": FACTOR, "factor_type": "totp", "status": "verified"}]

    def enroll(self, token):
        return {"id": FACTOR, "totp": {"secret": "DEMO-KEY", "qr_code": '<svg xmlns="http://www.w3.org/2000/svg"></svg>'}}

    def verify(self, token, factor, code):
        if factor != FACTOR or code != "123456":
            raise IdentityError("Invalid authenticator code.")
        return token.split("-")[0] + "-verified"

    def call(self, method, path, data=None, token=None):
        self.calls.append((method, path, data, token))
        if "grant_type=pkce" in path:
            return {"access_token": "owner-recovery"}
        return {}


class HostedClientMixin:
    def form(self, path, data, page=None, client=None):
        client = client or self.client
        html = page if page is not None else client.get(path).text
        csrf = re.search(r'name="csrf" type="hidden" value="([^"]+)"', html).group(1)
        return client.post(path, data={**data, "csrf": csrf})

    def login(self, email="owner@example.test", client=None):
        client = client or self.client
        r = self.form("/sign-in", {"email": email, "password": "test-password"}, client=client)
        self.assertEqual(r.headers["location"], "/authenticator")
        self.assertEqual(client.get("/profile").status_code, 401)
        r = self.form("/authenticator", {"factor": FACTOR, "code": "123456"}, client=client)
        self.assertEqual(r.status_code, 303, r.text)
        self.assertEqual(client.get("/profile").status_code, 200)

    def rpc(self, bearer, method, params):
        return self.client.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": method, "params": params},
            headers={"Authorization": f"Bearer {bearer}", "Accept": "application/json, text/event-stream",
                     "MCP-Protocol-Version": "2025-11-25"})

    def authorization(self, verifier, redirect=None):
        redirect = redirect or self.settings.claude_redirect
        configuration = {"redirect_uris": [redirect], "token_endpoint_auth_method": "none",
                         "grant_types": ["authorization_code", "refresh_token"], "response_types": ["code"]}
        failure = self.client.post("/register", json={**configuration, "redirect_uris": ["https://example.test"]})
        self.assertEqual(failure.status_code, 400)
        registered = self.client.post("/register", json=configuration)
        self.assertEqual(registered.status_code, 201, registered.text)
        client_id = registered.json()["client_id"]
        challenge = base64.urlsafe_b64encode(sha256(verifier.encode()).digest()).decode().rstrip("=")
        response = self.client.get("/authorize", params={"client_id": client_id,
            "redirect_uri": redirect, "response_type": "code", "scope": "resume offline_access" if redirect in (self.settings.chatgpt_redirect, self.settings.codex_redirect) else "resume",
            "code_challenge": challenge, "code_challenge_method": "S256", "resource": ORIGIN + "/mcp", "state": "test-state"})
        self.assertEqual(response.status_code, 302, response.text)
        return client_id, urlsplit(response.headers["location"]).path + "?" + urlsplit(response.headers["location"]).query


class HostedAcceptance(HostedClientMixin, unittest.TestCase):
    def setUp(self):
        self.settings = Settings(ORIGIN, "sqlite://", "https://example.supabase.co", "test",
                                 Fernet.generate_key().decode(), "sk_test_example", "price_example",
                                 "whsec_example", recovery_email=True,
                                 gemini_redirect="https://oauth-redirect.googleusercontent.com/r/example")
        self.sessions = database(self.settings.db_url)
        self.identity = FakeIdentity()
        self.billing = StripeBilling(self.settings)
        self.app = create_app(self.settings, self.sessions, self.identity, self.billing)
        self.client = TestClient(self.app, base_url=ORIGIN, follow_redirects=False)
        self.client.__enter__()
        self.addCleanup(self.client.__exit__, None, None, None)

    def send_event(self, identifier="evt_test", live=False, customer="cus_test"):
        raw = json.dumps({"id": identifier, "type": "invoice.paid", "object": "event", "livemode": live,
                          "data": {"object": {"customer": customer}}})
        stamp = int(time.time())
        signature = stripe.WebhookSignature._compute_signature(f"{stamp}.{raw}", self.settings.stripe_webhook)
        return self.client.post("/billing/webhook", content=raw, headers={"Stripe-Signature": f"t={stamp},v1={signature}"})

    def test_tls_trust_is_limited_to_supabase_poolers(self):
        import ssl
        from hosted.store import postgres_tls
        config = postgres_tls("postgresql+psycopg://test@aws-2-us-east-1.pooler.supabase.com:5432/postgres")
        self.assertEqual(config["sslmode"], "verify-full")
        self.assertTrue(ssl.create_default_context(cafile=config["sslrootcert"]).get_ca_certs())
        self.assertEqual(postgres_tls("postgresql://pooler.supabase.com.example.org/data"),
                         {"sslmode": "verify-full", "sslrootcert": "system"})

    def test_private_owner_needs_mfa_but_no_billing(self):
        from dataclasses import replace
        settings = replace(self.settings, owner_id=OWNER, owner_email="owner@example.test", stripe_key="", stripe_price="", stripe_webhook="")
        app = create_app(settings, self.sessions, self.identity)
        with TestClient(app, base_url=ORIGIN, follow_redirects=False) as client:
            self.login(client=client)
            home = client.get("/").text
            self.assertIn("MCP connector URL", home)
            self.assertNotIn("Stripe", home)
            self.assertEqual(client.post("/billing/checkout").status_code, 404)
            self.assertEqual(client.post("/billing/webhook").status_code, 404)
        with TestClient(create_app(settings, self.sessions, self.identity), base_url=ORIGIN, follow_redirects=False) as client:
            response = self.form("/sign-in", {"email": "other@example.test", "password": "test-password"}, client=client)
            self.assertEqual(response.status_code, 403)

    def test_browser_activation(self):
        from dataclasses import replace
        from playwright.sync_api import sync_playwright

        settings = replace(self.settings, owner_id=OWNER, owner_email="owner@example.test")
        app = create_app(settings, self.sessions, self.identity)
        with TestClient(app, base_url=ORIGIN) as client, sync_playwright() as playwright:
            browser = playwright.chromium.launch()
            page = browser.new_page()

            def serve(route):
                # Preserve Chromium's actual form headers, including Origin.
                request = route.request
                response = client.request(request.method, request.url, headers=request.all_headers(),
                                          content=request.post_data_buffer)
                route.fulfill(status=response.status_code, headers=dict(response.headers), body=response.content)

            page.route("**/*", serve)
            page.goto(ORIGIN + "/activate")
            page.get_by_label("Email").fill(settings.owner_email)
            with page.expect_response(ORIGIN + "/activate") as result:
                page.get_by_text("Send setup link").click()
            self.assertEqual(result.value.status, 200, page.locator("main").inner_text())
            self.assertTrue(self.identity.calls[-1][1].startswith("/recover?"))
            browser.close()

    def test_permission_help_does_not_change_consent(self):
        from playwright.sync_api import sync_playwright

        self.login()
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch()
            page = browser.new_page(has_touch=True)
            page.set_default_timeout(5000)

            def serve(route):
                request = route.request
                response = self.client.request(request.method, request.url, content=request.post_data_buffer)
                headers = dict(response.headers)
                headers.pop("set-cookie", None)
                route.fulfill(status=response.status_code, headers=headers, body=response.content)

            page.route("**/*", serve)
            page.goto(ORIGIN + "/profile#details")
            checkbox = page.get_by_label("Allow connected apps")
            tip = page.locator("#access-help")
            self.assertFalse(tip.is_visible())
            page.locator(".career-access label").hover()
            self.assertTrue(tip.is_visible())
            self.assertIn("still receive selected evidence", tip.inner_text())
            page.keyboard.press("Escape")
            self.assertFalse(tip.is_visible())
            checkbox.focus()
            self.assertTrue(tip.is_visible())
            page.keyboard.press("Escape")
            page.set_viewport_size({"width": 375, "height": 700})
            page.get_by_role("button", name="Why allow this?").tap()
            self.assertTrue(tip.is_visible())
            bounds = tip.bounding_box()
            self.assertGreaterEqual(bounds["x"], 0)
            self.assertLessEqual(bounds["x"] + bounds["width"], 375)
            self.assertFalse(checkbox.is_checked())
            self.assertEqual(urlsplit(page.url).path, "/profile")
            browser.close()

    def test_recovery_rejects_foreign_and_null_origins(self):
        html = self.client.get("/reset-password").text
        csrf = re.search(r'name="csrf" type="hidden" value="([^"]+)"', html).group(1)
        for origin in ("null", "https://other.example.test"):
            response = self.client.post("/reset-password", headers={"Origin": origin},
                                        data={"email": "owner@example.test", "csrf": csrf})
            self.assertEqual(response.status_code, 403)
        self.assertFalse(self.identity.calls)

    def test_unconfirmed_owner_cannot_enroll(self):
        from dataclasses import replace
        identity = SupabaseIdentity(replace(self.settings, owner_id=OWNER, owner_email="owner@example.test"))
        user = {"email": "owner@example.test", "id": OWNER}
        with patch.object(identity, "call", return_value=user):
            with self.assertRaises(IdentityError):
                identity.factors("token")
            user["email_confirmed_at"] = "2026-01-01"
            self.assertEqual(identity.factors("token"), [])
            user["id"] = OTHER
            with self.assertRaises(IdentityError):
                identity.factors("token")

    def test_invited_signup_requires_confirmed_pinned_identity(self):
        from dataclasses import replace
        from sqlalchemy import text
        settings = replace(self.settings, owner_id="signup", owner_email="owner@example.test")
        with self.sessions.begin() as db:
            db.execute(text("ATTACH DATABASE ':memory:' AS pursuit_private"))
            db.execute(text("CREATE TABLE pursuit_private.pk_registration(slot integer, owner_id text)"))
        app = create_app(settings, self.sessions, self.identity)
        with TestClient(app, base_url=ORIGIN, follow_redirects=False) as client:
            self.assertEqual(client.get("/activate").headers["location"], "/sign-up")
            data = {"email": "other@example.test", "password": "example-new-password"}
            self.form("/sign-up", data, client=client)
            self.assertFalse(self.identity.calls)
            data["email"] = settings.owner_email
            self.form("/sign-up", data, client=client)
            _, path, body, _ = self.identity.calls[-1]
            self.assertTrue(path.startswith("/signup?"))
            self.assertEqual(parse_qs(urlsplit(path).query)["redirect_to"], [ORIGIN + "/sign-up/confirmed"])
            self.assertEqual(body["code_challenge_method"], "s256")
            client.cookies.clear()
            self.assertEqual(client.get("/sign-up/confirmed?code=test").headers["location"], "/sign-in")
            self.assertEqual(client.get("/profile").status_code, 401)
            data["password"] = "test-password"
            self.assertEqual(self.form("/sign-in", data, client=client).status_code, 403)
            with self.sessions.begin() as db:
                db.execute(text("INSERT INTO pursuit_private.pk_registration VALUES (1, :id)"), {"id": OWNER})
            self.login(client=client)
            self.assertIn("Welcome to Pursuit Kit", client.get("/").text)
            self.assertIn("Private workspace", client.get("/?skip=1").text)

    def test_owner_recovery_from_another_browser(self):
        from dataclasses import replace
        settings = replace(self.settings, owner_id=OWNER, owner_email="owner@example.test")
        app = create_app(settings, self.sessions, self.identity)
        with TestClient(app, base_url=ORIGIN, follow_redirects=False) as client:
            self.form("/activate", {"email": settings.owner_email}, client=client)
            _, path, params, _ = self.identity.calls[-1]
            callback = parse_qs(urlsplit(path).query)["redirect_to"][0]
            client.cookies.clear()  # Gmail opened the link outside the requesting browser.
            result = client.get(callback + "?code=fresh")
            self.assertEqual(result.status_code, 303, result.text)
            self.assertEqual(result.headers["location"], "/authenticator")
            verifier = self.identity.calls[-1][2]["code_verifier"]
            self.assertNotIn(verifier, callback)
            self.assertNotIn(settings.owner_email, callback)
            challenge = base64.urlsafe_b64encode(sha256(verifier.encode()).digest()).decode().rstrip("=")
            self.assertEqual(challenge, params["code_challenge"])
            self.assertEqual(client.get("/reset-password/finish").status_code, 403)
            self.assertEqual(client.get("/profile").status_code, 401)
            calls = len(self.identity.calls)
            for invalid in (callback + "broken?code=x", callback + "?error=expired"):
                self.assertEqual(client.get(invalid).status_code, 400)
            self.assertEqual(len(self.identity.calls), calls)
            with patch("time.time", return_value=time.time() + 3700):
                self.assertEqual(client.get(callback + "?code=x").status_code, 400)
            with patch.object(self.identity, "call", side_effect=IdentityError("expired")):
                self.assertIn("Request a new link", client.get(callback + "?code=used").text)

    def test_private_google_and_activation(self):
        from dataclasses import replace
        settings = replace(self.settings, owner_id=OWNER, owner_email="owner@example.test", google_login=True)
        app = create_app(settings, self.sessions, self.identity)
        with TestClient(app, base_url=ORIGIN, follow_redirects=False) as client:
            self.assertIn("Continue with Google", client.get("/sign-in").text)
            url = urlsplit(client.get("/auth/google").headers["location"])
            query = parse_qs(url.query)
            self.assertEqual(url.hostname, "example.supabase.co")
            self.assertEqual(query["redirect_to"], [ORIGIN + "/auth/google/callback"])
            self.assertEqual(query["provider"], ["google"])
            self.assertEqual(client.get("/reset-password/callback?code=x").status_code, 400)
            self.assertEqual(client.get("/auth/google/callback?code=x").headers["location"], "/authenticator")
            verifier = self.identity.calls[-1][2]["code_verifier"]
            challenge = base64.urlsafe_b64encode(sha256(verifier.encode()).digest()).decode().rstrip("=")
            self.assertEqual(query["code_challenge"], [challenge])
            self.assertEqual(client.get("/profile").status_code, 401)
            self.form("/authenticator", {"factor": FACTOR, "code": "123456"}, client=client)
            self.assertIn("Welcome to Pursuit Kit", client.get("/").text)
            self.assertEqual(client.get("/reset-password/finish").status_code, 403)
            self.form("/profile", {"name": "Test"}, client=client)
            self.assertNotIn("Welcome to Pursuit Kit", client.get("/").text)
            client.get("/auth/google")
            with patch.object(self.identity, "claims", return_value={"sub": OWNER, "email": "other@example.test"}):
                self.assertEqual(client.get("/auth/google/callback?code=x").status_code, 403)
            calls = len(self.identity.calls)
            self.form("/activate", {"email": "wrong@example.test"}, client=client)
            self.assertEqual(len(self.identity.calls), calls)
            self.form("/activate", {"email": "Owner@example.test"}, client=client)
            self.assertTrue(self.identity.calls[-1][1].startswith("/recover?"))
            self.assertEqual(client.get("/auth/google/callback?code=x").status_code, 400)
            callback = parse_qs(urlsplit(self.identity.calls[-1][1]).query)["redirect_to"][0]
            client.get(callback + "?code=x")
            with patch.object(self.identity, "factors", return_value=[]):
                setup = self.form("/authenticator", {"enroll": "yes"}, client=client)
                self.assertIn("DEMO-KEY", setup.text)
                r = self.form("/authenticator", {"factor": FACTOR, "code": "123456"}, setup.text, client)
                self.assertEqual(r.headers["location"], "/reset-password/finish")
                self.assertEqual(client.get("/profile").status_code, 401)

    def test_coding_client_callback_pins(self):
        from dataclasses import replace
        callbacks = self.settings.callbacks
        self.assertEqual(callbacks["http://127.0.0.1:19877/callback/2uFH-LY2Q5Uq"], "Codex")
        self.assertEqual(callbacks["http://localhost:19878/callback"], "Claude Code")
        self.assertNotIn(self.settings.codex_redirect, replace(self.settings, origin="https://other.test").callbacks)
        for overrides in ({"codex_callback_port": 80}, {"claude_code_callback_port": 65536},
                          {"codex_callback_port": 19878}, {"claude_code_callback_port": 19876}):
            with self.assertRaises(RuntimeError):
                _ = replace(self.settings, **overrides).callbacks
        for redirect in ("http://127.0.0.1:19877/callback", "http://localhost:19878/callback?next=other",
                         "http://localhost.example.org:19878/callback", "http://127.0.0.1:19878/callback",
                         "http://localhost:19879/callback", self.settings.codex_redirect + "x"):
            result = self.client.post("/register", json={"redirect_uris": [redirect],
                "grant_types": ["authorization_code", "refresh_token"], "token_endpoint_auth_method": "none"})
            self.assertEqual(result.status_code, 400, redirect)

    def test_private_coding_clients_share_workspace(self):
        from dataclasses import replace
        from sqlalchemy import text
        settings = replace(self.settings, owner_id="signup", owner_email="owner@example.test")
        with self.sessions.begin() as db:
            db.execute(text("ATTACH DATABASE ':memory:' AS pursuit_private"))
            db.execute(text("CREATE TABLE pursuit_private.pk_registration(slot integer, owner_id text)"))
            db.execute(text("INSERT INTO pursuit_private.pk_registration VALUES (1, :id)"), {"id": OWNER})
        with TestClient(create_app(settings, self.sessions, self.identity), base_url=ORIGIN,
                        follow_redirects=False) as private, patch.object(self, "client", private):
            self.check_shared_workspace(private_mode=True)

    def test_all_callbacks_use_same_workspace_and_revoke_independently(self):
        self.check_shared_workspace(private_mode=False)

    def check_shared_workspace(self, private_mode):
        self.login()
        self.form("/profile", {**PROFILE, "tools": "yes"})
        if not private_mode:
            with self.sessions.begin() as db:
                db.get(Account, OWNER).paid_until = int(time.time()) + 600
        metadata = self.client.get("/.well-known/oauth-authorization-server").json()
        self.assertEqual(metadata["registration_endpoint"], ORIGIN + "/register")
        self.assertIn("S256", metadata["code_challenge_methods_supported"])
        for url in ("https://chatgpt.com/connector/oauth/unregistered", "http://127.0.0.1:19876/other",
                    "https://oauth-redirect.googleusercontent.com/r/other", "https://claude.ai.example.org/callback"):
            self.assertEqual(self.client.post("/register", json={"redirect_uris": [url],
                             "grant_types": ["authorization_code", "refresh_token"]}).status_code, 400)

        clients = {}
        for redirect, name in self.settings.callbacks.items():
            verifier = "c" * 48
            client_id, consent = self.authorization(verifier, redirect)
            html = self.client.get(consent).text
            self.assertIn("Allow " + name, html)
            handle = parse_qs(urlsplit(consent).query)["request"][0]
            response = self.form("/connect/client", {"request": handle, "allow": "yes"}, html)
            self.assertTrue(response.headers["location"].startswith(redirect + "?"))
            code = parse_qs(urlsplit(response.headers["location"]).query)["code"][0]
            grant = self.client.post("/token", data={"grant_type": "authorization_code", "client_id": client_id,
                "code": code, "redirect_uri": redirect, "code_verifier": verifier}).json()
            token = grant["access_token"]
            if name in ("Codex", "Claude Code"):
                refresh = {"grant_type": "refresh_token", "client_id": client_id, "refresh_token": grant["refresh_token"]}
                rotated = self.client.post("/token", data=refresh)
                self.assertEqual(rotated.status_code, 200)
                self.assertEqual(self.client.post("/token", data=refresh).status_code, 400)
                self.assertEqual(self.rpc(token, "tools/list", {}).status_code, 401)
                token = rotated.json()["access_token"]
                self.assertEqual(len(self.rpc(token, "tools/list", {}).json()["result"]["tools"]), 12)
            clients[name] = (client_id, token)

        def call(name, tool, **args):
            response = self.rpc(clients[name][1], "tools/call", {"name": tool, "arguments": args}).json()["result"]
            self.assertFalse(response.get("isError"), response)
            result = response.get("structuredContent") or json.loads(response["content"][0]["text"])
            self.assertEqual(result["compute"]["client"], name)
            self.assertEqual(result["compute"]["pursuit_kit_model_calls"], 0)
            return result

        with patch("app.generate_go", side_effect=AssertionError("Unexpected model call")):
            view = call("Claude", "review_career")
            view = call("ChatGPT", "import_career", revision=view["revision"], kind="Resume", label="CV",
                        group=view["groups"][0]["id"], content="Scheduled builds across four backend services.")
            primary = next(f for f in view["editable"] if "scheduler" in f["selected"])
            view = call("Gemini", "compare_career", revision=view["revision"], primary_id=primary["id"],
                        related_id=view["pending"][0]["id"])
            self.assertTrue(view["pending"][0]["paired"])
            self.assertNotIn("scheduler", view["preview"])
            view = call("OpenCode", "resolve_career", revision=view["revision"], id=primary["id"],
                        value=primary["selected"])
            self.assertFalse(view["pending"])
            updated = call("Codex", "import_career", revision=view["revision"], kind="Note", label="CLI test",
                           group=view["groups"][0]["id"], content="Maintained deployment pipelines.")
            other_view = call("Claude Code", "review_career")
            self.assertEqual(updated["revision"], other_view["revision"])
            self.assertIn("Maintained deployment pipelines.", str(other_view["pending"]))
            for name in clients:
                prepared = call(name, "prepare_resume", job_description=JOB)
                self.assertEqual(prepared["evidence"][0]["id"], OUTPUT["bullets"][0]["id"])
                result = call(name, "submit_resume", job_description=JOB, role_label="Test", bullets=OUTPUT["bullets"])
                self.assertFalse(result["approved"])
                self.assertEqual(result["preview"][0]["text"], OUTPUT["bullets"][0]["text"])
                self.assertNotIn(PROFILE["contact"], str(result))
                with self.sessions() as db:
                    self.assertEqual(db.get(Run, result["review_url"].rsplit("/", 1)[1]).document["compute"]["client"], name)
        self.assertEqual(self.form("/connect/disconnect", {"client": clients["Gemini"][0]},
                                   self.client.get("/").text).status_code, 303)
        self.assertEqual(self.rpc(clients["Gemini"][1], "tools/list", {}).status_code, 401)
        self.assertTrue(call("Claude", "review_career")["resolved"])
        self.assertEqual(self.form("/connect/disconnect", {"client": clients["Codex"][0]},
                                   self.client.get("/").text).status_code, 303)
        self.assertEqual(self.rpc(clients["Codex"][1], "tools/list", {}).status_code, 401)
        self.assertTrue(call("Claude Code", "review_career")["resolved"])

    def test_pdf_pagination_and_escaped_text(self):
        from io import BytesIO
        from pypdf import PdfReader
        from hosted.exports import render_pdf

        entries = [{"source": {"heading": "Engineering & Operations"}, "section": "Experience",
                    "text": f"Entry {i} with <tags> & metrics for a developer platform."} for i in range(90)]
        pages = PdfReader(BytesIO(render_pdf({"contact": PROFILE, "bullets": entries}))).pages
        self.assertGreater(len(pages), 1)
        content = "\n".join(page.extract_text() for page in pages)
        self.assertEqual(content.count("<tags> & metrics"), len(entries))
        self.assertIn("Entry 89", content)
        self.assertIn("Engineering & Operations", content)

    def codex_tools(self, profile):
        self.login()
        with self.sessions.begin() as db:
            account = db.get(Account, OWNER)
            account.paid_until = int(time.time()) + 600
            account.profile = profile
        verifier = "v" * 48
        client_id, consent = self.authorization(verifier, self.settings.codex_redirect)
        html = self.client.get(consent).text
        self.assertIn('name="manage" value="yes"', html)
        self.assertIn("approve drafts", html)
        handle = parse_qs(urlsplit(consent).query)["request"][0]
        response = self.form("/connect/client", {"request": handle, "allow": "yes", "manage": "yes"}, html)
        code = parse_qs(urlsplit(response.headers["location"]).query)["code"][0]
        grant = self.client.post("/token", data={"grant_type": "authorization_code", "client_id": client_id,
            "code": code, "redirect_uri": self.settings.codex_redirect, "code_verifier": verifier}).json()
        token = self.client.post("/token", data={"grant_type": "refresh_token", "client_id": client_id,
            "refresh_token": grant["refresh_token"]}).json()["access_token"]

        def call(name, error=False, **args):
            result = self.rpc(token, "tools/call", {"name": name, "arguments": args}).json()["result"]
            self.assertEqual(bool(result.get("isError")), error, result)
            if not error:
                return result.get("structuredContent") or json.loads(result["content"][0]["text"])

        return call, token, client_id

    def test_resume_contact_and_evidence_edits(self):
        notes = (PROFILE["career"] + "\n# Projects\n## Sample app\n- Built a Python scheduler for the team."
                 "\n- Added OAuth login for the team's web app.\n## Other app\n- Built a different service.\n## Omitted app\n- Go CLI"
                 "\n# Skills\n- Java and Spring Boot for web applications.\n- Python and pytest for testing."
                 "\n- Go and gRPC for internal services.\n- LinkedIn Learning: Cloud basics."
                 "\n- [verify] Redis and Kafka.")
        call, _, _ = self.codex_tools({**PROFILE, "career": notes})
        prep = call("prepare_resume", job_description=JOB)
        source = next(r for r in prep["evidence"] if "Python scheduler" in r["evidence"])
        draft = call("submit_resume", job_description=JOB, role_label="Sample",
                     bullets=[{"id": source["id"], "section": "Projects", "text": source["evidence"],
                               "source_excerpt": source["evidence"]}])
        key = {"run_id": draft["run_id"]}
        self.assertNotIn("sources", call("get_resume", **key))
        call("get_resume", **key, include_sources=True, error=True)
        call("update_resume", **key, revision=0, additions=[{"text": "Go", "evidence_id": "unknown"}], error=True)
        with self.sessions.begin() as db:
            account = db.get(Account, OWNER)
            account.profile = {**account.profile, "allowCareerTools": True}
        view = call("get_resume", **key, include_sources=True)
        self.assertNotIn("LinkedIn Learning", str(view["sources"]))
        self.assertNotIn("Redis", str(view["sources"]))
        self.assertNotIn("Omitted app", str(view["sources"]))
        project = next(b for b in view["bullets"] if b["heading"] == "Sample app")
        def citation(prefix):
            return next(r["evidence_id"] for r in view["sources"] if r["evidence"].startswith(prefix))
        used = {b["evidence_id"] for b in view["bullets"]}
        unused, = [r for r in view["sources"] if r["section"] == "Skills" and r["evidence_id"] not in used]
        add = {"text": unused["evidence"].split(" for ")[0], "evidence_id": unused["evidence_id"]}
        edit = {"index": project["index"], "text": "Added OAuth login for the web app.",
                "evidence_id": citation("Added OAuth")}
        call("update_resume", **key, revision=0, error=True,
             edits=[{**edit, "evidence_id": citation("Built a different"), "text": "Built a different service."}])
        header = {"contact": "555-0100 · new@example.test", "portfolio": "https://example.test/new"}
        for invalid in ({"github": "javascript:alert(1)"}, {"name": "  "}, {"contact": "x\ny"}):
            call("update_resume", **key, revision=0, contact=invalid, error=True)
        for invalid in ([add, add], [{**add, "text": "Go and 900 services"}],
                        [{**add, "evidence_id": "fake"}], [{**add, "text": "React"}]):
            call("update_resume", **key, revision=0, contact=header, additions=invalid, error=True)
        call("update_resume", **key, revision=0, edits=[{**add, "index": project["index"]}], error=True)
        self.assertEqual(call("get_resume", **key)["contact"]["contact"], PROFILE["contact"])
        saved = call("update_resume", **key, revision=0, contact=header, additions=[add], edits=[edit])
        self.assertEqual(saved["revision"], 1)
        self.assertFalse(saved["approved"])
        self.assertEqual(saved["contact"]["contact"], header["contact"])
        self.assertEqual(saved["contact"]["github"], PROFILE["github"])
        self.assertEqual(next(b for b in saved["bullets"] if b["index"] == edit["index"])["evidence_id"],
                         edit["evidence_id"])
        self.assertIn(add["text"], [b["text"] for b in saved["bullets"] if b["section"] == "Skills"])
        with self.sessions() as db:
            self.assertEqual(db.get(Account, OWNER).profile["contact"], PROFILE["contact"])
        call("update_resume", **key, revision=0, contact=header, error=True)
        approved = call("approve_resume", **key, revision=1, confirm=True)
        self.assertTrue(approved["approved"])
        call("update_resume", **key, revision=2, contact=header, error=True)

    def test_account_resume_baseline(self):
        call, _, _ = self.codex_tools({**PROFILE, "career": PROFILE["career"] + "\n# Skills\n- Python testing."})
        args = dict(job_description=JOB, role_label="Engineering", bullets=OUTPUT["bullets"])
        first = call("submit_resume", **args)
        key = dict(run_id=first["run_id"])
        call("set_resume_baseline", **key, revision=0, confirm=True, error=True)
        original = call("get_resume", **key)
        skill = next(b for b in original["bullets"] if b["section"] == "Skills")
        call("update_resume", **key, revision=0, contact={"contact": "new@example.test"},
             edits=[dict(index=skill["index"], text="Python")])
        call("approve_resume", **key, revision=1, confirm=True)
        ref = dict(**key, revision=2)
        call("set_resume_baseline", **ref, confirm=False, error=True)
        call("set_resume_baseline", **key, revision=1, confirm=True, error=True)
        call("set_resume_baseline", run_id="another", revision=2, confirm=True, error=True)
        call("set_resume_baseline", **ref, confirm=True)
        self.assertTrue(call("get_resume", **key)["is_baseline"])
        self.assertIn("Skills", call("prepare_resume", job_description=JOB)["local_sections"])
        second = call("submit_resume", **args)
        self.assertNotIn("new@example.test", str(second))
        view = call("get_resume", run_id=second["run_id"])
        self.assertEqual(view["contact"]["contact"], "new@example.test")
        self.assertEqual(view["derived_from"], ref)
        self.assertEqual([b["text"] for b in view["bullets"] if b["section"] == "Skills"], ["Python"])
        self.assertEqual(view["layout"]["pdf_pages"], 1)
        call("approve_resume", run_id=second["run_id"], revision=0, confirm=True)
        self.assertEqual(call("get_resume")["baseline"], ref)
        new = dict(run_id=second["run_id"], revision=1)
        call("set_resume_baseline", **new, confirm=True)
        call("set_resume_baseline", **ref, confirm=True, clear=True, error=True)
        with self.sessions.begin() as db:
            account = db.get(Account, OWNER)
            account.profile = {**account.profile, "career": PROFILE["career"]}
        call("submit_resume", **args, error=True)
        call("set_resume_baseline", **new, confirm=True, clear=True)
        self.assertIsNone(call("get_resume")["baseline"])
        self.assertEqual(call("get_resume", **key)["revision"], 2)
        self.assertFalse(call("prepare_resume", job_description=JOB)["uses_baseline"])

    def test_layout_does_not_pad_or_truncate(self):
        from hosted.layout import measure
        bullet = {"section": "Experience", "source": {"heading": "Engineer"}, "text": "Built services. " * 16}
        run = {"contact": PROFILE, "bullets": [bullet]}
        self.assertEqual(measure(run)["pdf_pages"], 1)
        overflow = measure({**run, "bullets": [bullet] * 60})
        self.assertTrue(overflow["compact"])
        self.assertGreater(overflow["pdf_pages"], 2)
        self.assertTrue(overflow["warning"])

    def test_cited_outline_and_balanced_exports(self):
        from io import BytesIO
        from docx import Document
        from pypdf import PdfReader
        from app import resume_word
        from hosted.exports import render_pdf

        notes = "# Work experience"
        for team in ("Billing", "Operations", "Analytics"):
            notes += f"\n## Engineer at {team}"
            for task in ("batch processing", "reporting", "monitoring", "recovery"):
                notes += (f"\n- Built Python services for {task} in {team} and added integration tests "
                          "to detect schema changes before releasing updates to customers.")
        notes += "\n# Projects\n## Prototype (design stage)\n- Planned a Python service."
        for tool in ("Scheduler", "Importer", "Dashboard", "Profiler"):
            notes += (f"\n## {tool}\n- Repository: https://github.com/example/{tool}"
                      f"\n- Built {tool} in Python to process data from independent services and detect invalid "
                      "records before publishing daily reports for the support team."
                      f"\n- Added integration tests to {tool} to reproduce failures in scheduled jobs and "
                      "check that retrying an interrupted import preserves existing records.")
        notes += ("\n# Skills\n- Python and automated testing.\n# Education\n## Example University"
                  "\n- Bachelor of Engineering.\n# Hackathons\n## Game\n- Built a game.")
        call, _, _ = self.codex_tools({**PROFILE, "career": notes})
        prep = call("prepare_resume", job_description=JOB)
        self.assertEqual(len(prep["project_shortlist"]), 4)
        self.assertNotIn("Prototype", str(prep["project_shortlist"]))
        ids = {i for p in prep["project_shortlist"] for i in p["evidence_ids"]}
        body = [dict(section=r["section"], id=r["id"], source_excerpt=r["evidence"], text=r["evidence"])
                for r in prep["evidence"] if r["section"] in ("Experience", "Skills") or r["id"] in ids]
        summary = dict(next(b for b in body if b["section"] == "Experience"), section="Summary",
                       text="Engineer building Python services and integration tests.")
        args = dict(job_description=JOB, role_label="Platform")
        for bad in ([dict(summary, id="unknown")], [dict(summary, text="Built 999 services.")], [summary]*3):
            call("submit_resume", **args, bullets=bad + body, error=True)
        draft = call("submit_resume", **args, bullets=[summary] + body)
        self.assertEqual(draft["flagged"], 0)
        self.assertTrue(draft["layout"]["room_for_more_evidence"])
        self.assertEqual(draft["layout"]["pdf_pages"], 2)
        self.assertEqual(draft["layout"]["break_before"], "Projects")
        self.assertNotIn("Hackathons", str(draft["preview"]))
        key = dict(run_id=draft["run_id"])
        revised = call("update_resume", **key, revision=0, edits=[dict(index=0, text="Python services engineer.")])
        self.assertEqual(revised["bullets"][0]["section"], "Summary")
        call("approve_resume", **key, revision=1, confirm=True)
        with self.sessions() as db:
            run = db.get(Run, key["run_id"]).document
        pdf = PdfReader(BytesIO(render_pdf(run)))
        self.assertEqual(len(pdf.pages), revised["layout"]["pdf_pages"])
        self.assertIn("Python services engineer.", pdf.pages[0].extract_text())
        self.assertTrue(pdf.pages[1].extract_text().strip().startswith("Page 2\nProjects"))
        self.assertIn("GitHub", pdf.pages[1].extract_text())
        word = Document(BytesIO(resume_word(run)))
        breaks = [p.text for p in word.paragraphs if p.paragraph_format.page_break_before]
        self.assertEqual(breaks, ["Projects"])
        call("set_resume_baseline", **key, revision=2, confirm=True)
        child = call("submit_resume", **args, bullets=[summary] + body)
        self.assertEqual(child["layout"]["break_before"], "Projects")
        self.assertEqual(child["layout"]["pdf_pages"], 2)

    def test_codex_resume_lifecycle(self):
        from io import BytesIO
        from docx import Document
        from pypdf import PdfReader

        call, token, client_id = self.codex_tools({**PROFILE, "career": PROFILE["career"] + "\n# Skills\n- Testing with Python and pytest."})
        draft = call("submit_resume", job_description=JOB, role_label="Platform", bullets=OUTPUT["bullets"])
        key = {"run_id": draft["run_id"]}
        self.assertEqual(call("get_resume")["resumes"][0]["run_id"], key["run_id"])
        current = call("get_resume", **key)
        self.assertEqual(current["contact"]["name"], PROFILE["name"])
        self.assertEqual(current["revision"], 0)
        first, second = current["bullets"]
        experience = next(b for b in (first, second) if b["section"] == "Experience")
        skill = next(b for b in (first, second) if b["section"] == "Skills")
        self.assertIn("scheduler", experience["evidence"])
        call("export_resume", **key, revision=0, error=True)
        call("approve_resume", **key, revision=0, confirm=False, error=True)
        for edits in ([{"index": 5, "removed": True}], [{"index": 0, "removed": True}] * 2,
                      [{"index": experience["index"], "text": "Built 12345 services."}]):
            call("update_resume", **key, revision=0, edits=edits, error=True)
        hide = {"index": skill["index"], "removed": True}
        call("update_resume", **key, revision=0, edits=[hide])
        wording = "Built a scheduler for 3 services using Python."
        edit = {"index": experience["index"], "text": wording}
        call("update_resume", **key, revision=0, edits=[edit], error=True)
        revised = call("update_resume", **key, revision=1, edits=[edit])
        self.assertTrue(next(b for b in revised["bullets"] if b["section"] == "Skills")["removed"])
        call("approve_resume", **key, revision=1, confirm=True, error=True)
        with self.sessions.begin() as db:
            db.get(Account, OWNER).profile = {"career": ""}
        call("approve_resume", **key, revision=2, confirm=True, error=True)
        with self.sessions.begin() as db:
            db.get(Account, OWNER).profile = PROFILE
        approved = call("approve_resume", **key, revision=2, confirm=True)
        self.assertTrue(approved["approved"])
        self.assertEqual(approved["revision"], 3)
        call("update_resume", **key, revision=3, edits=[edit], error=True)
        call("export_resume", **key, revision=2, error=True)
        call("export_resume", **key, revision=3, format="html", error=True)
        anonymous = TestClient(self.app, base_url=ORIGIN)
        self.addCleanup(anonymous.close)
        for fmt in ("pdf", "docx"):
            export = call("export_resume", **key, revision=3, format=fmt)
            url = export["download_url"]
            self.assertNotIn(token, url)
            response = anonymous.get(url)
            self.assertEqual(response.status_code, 200)
            self.assertIn("no-store", response.headers["cache-control"])
            self.assertIn("resume." + fmt, response.headers["content-disposition"])
            body = BytesIO(response.content)
            if fmt == "pdf":
                content = PdfReader(body).pages[0].extract_text()
            else:
                content = "\n".join(p.text for p in Document(body).paragraphs)
            self.assertIn(wording, content)
            self.assertNotIn("pytest", content)
            self.assertIn(PROFILE["name"], content)
            self.assertEqual(anonymous.get(url[:-8] + "AAAAAAAA").status_code, 404)
            with patch("hosted.exports.time", return_value=time.time() + 301):
                self.assertEqual(anonymous.get(url).status_code, 404)
        with self.sessions.begin() as db:
            db.add(Account(id=OTHER))
            db.get(Run, key["run_id"]).owner = OTHER
        self.assertFalse(call("get_resume")["resumes"])
        call("get_resume", **key, error=True)
        call("export_resume", **key, revision=3, error=True)
        self.assertEqual(anonymous.get(url).status_code, 404)
        with self.sessions.begin() as db:
            db.get(Run, key["run_id"]).owner = OWNER
        self.assertEqual(anonymous.get(url).status_code, 200)
        flagged = call("submit_resume", job_description=JOB, role_label="Flagged",
                       bullets=[{**OUTPUT["bullets"][0], "text": "Built a scheduler for 888 services."}])
        self.assertGreater(flagged["flagged"], 0)
        flagged_key = {"run_id": flagged["run_id"]}
        call("approve_resume", **flagged_key, revision=0, confirm=True, error=True)
        clean = call("update_resume", **flagged_key, revision=0, discard_flagged=True)
        self.assertFalse(clean["issues"])
        self.assertFalse(clean["approved"])
        self.form("/connect/disconnect", {"client": client_id}, self.client.get("/").text)
        self.assertEqual(anonymous.get(url).status_code, 404)
        self.assertEqual(self.rpc(token, "tools/list", {}).status_code, 401)

    def test_paid_claude_draft_exports_for_same_totp_account(self):
        self.login()
        self.assertEqual(self.form("/profile", PROFILE).status_code, 303)
        self.assertEqual(self.client.get("/mcp").status_code, 401)
        verifier = "a" * 48
        client_id, consent = self.authorization(verifier)
        handle = parse_qs(urlsplit(consent).query)["request"][0]
        csrf_page = self.client.get("/profile").text
        self.assertEqual(self.form("/connect/claude", {"request": handle, "allow": "yes"}, csrf_page).status_code, 400)
        checkout_page = self.client.get("/").text
        original_request = self.billing.request
        answers = {"customers": {"id": "cus_test"}, "subscriptions": {"data": []},
                   "prices/price_example": {"livemode": False, "currency": "cad", "unit_amount": 1500,
                                             "active": True, "recurring": {"interval": "month", "interval_count": 1}},
                   "checkout/sessions": {"id": "cs_test_123", "url": "https://checkout.stripe.com/test"}}
        with patch.object(self.billing, "request", side_effect=lambda path, *a, **kw: answers[path]):
            self.assertEqual(self.form("/billing/checkout", {}, checkout_page).headers["location"],
                             "https://checkout.stripe.com/test")
        self.assertEqual(self.client.get("/?billing=processing").text.count("Paid test access is active"), 0)
        self.assertEqual(self.client.post("/billing/webhook", content="{}", headers={"Stripe-Signature": "bad"}).status_code, 400)
        with patch.object(self.billing, "paid_through", return_value=int(time.time()) + 300) as reconcile:
            self.assertEqual(self.send_event(live=True).status_code, 204)
            self.assertEqual(self.send_event(customer="cus_unmapped").status_code, 204)
            self.assertEqual(self.send_event().status_code, 204)
            self.assertEqual(self.send_event().status_code, 204)
            reconcile.assert_called_once_with("cus_test")
        self.assertEqual(self.billing.request, original_request)
        r = self.form("/connect/claude", {"request": handle, "allow": "yes"}, self.client.get(consent).text)
        self.assertEqual(r.status_code, 303, r.text)
        callback = parse_qs(urlsplit(r.headers["location"]).query)
        self.assertEqual(callback["state"], ["test-state"])
        grant = {"grant_type": "authorization_code", "client_id": client_id, "code": callback["code"][0],
                 "redirect_uri": self.settings.claude_redirect, "code_verifier": verifier}
        self.assertEqual(self.client.post("/token", data={**grant, "code_verifier": "z" * 48}).status_code, 400)
        r = self.client.post("/token", data=grant)
        self.assertEqual(r.status_code, 200, r.text)
        bearer = r.json()["access_token"]
        refresh = r.json()["refresh_token"]
        self.assertEqual(self.client.post("/token", data=grant).status_code, 400)
        self.assertEqual(self.rpc("owner-verified", "tools/list", {}).status_code, 401)
        listed = self.rpc(bearer, "tools/list", {}).json()["result"]["tools"]
        self.assertEqual({tool["name"] for tool in listed}, {"review_career", "import_career", "resolve_career", "compare_career",
                                                            "prepare_resume", "submit_resume", "open_workspace",
                                                            "get_resume", "update_resume", "approve_resume", "export_resume", "set_resume_baseline"})

        def invoke(name, **args):
            result = self.rpc(bearer, "tools/call", {"name": name, "arguments": args}).json()["result"]
            if not result.get("isError") and "structuredContent" not in result:
                result["structuredContent"] = json.loads(result["content"][0]["text"])
            return result

        self.assertTrue(invoke("get_resume")["isError"])  # Original draft-only consent
        self.assertTrue(invoke("set_resume_baseline", run_id="draft", revision=1, confirm=True)["isError"])
        self.assertTrue(invoke("review_career")["isError"])
        html = self.client.get("/profile").text
        version = re.search(r'name="version" value="([^"]+)"', html).group(1)
        self.assertEqual(self.form("/profile", {**PROFILE, "tools": "yes", "version": version}).status_code, 303)
        view = invoke("review_career")["structuredContent"]
        self.assertNotIn(PROFILE["contact"], str(view))
        view = invoke("import_career", revision=view["revision"], kind="LinkedIn", label="Export",
                      group=view["groups"][0]["id"], content="Maintained CI workflows.")["structuredContent"]
        item = view["pending"][0]
        result = invoke("resolve_career", revision=view["revision"], id=item["id"], value="Maintained CI workflows.")
        self.assertIn("Maintained CI workflows.", result["structuredContent"]["preview"])
        self.assertTrue(invoke("resolve_career", revision=view["revision"], id=item["id"], skip=True)["isError"])
        view = self.form("/career", {"action": "review"}, html).json()
        self.assertEqual(len(view["resolved"]), 1)
        call = {"name": "submit_resume",
                "arguments": {"job_description": JOB, "role_label": "Stripe role", "bullets": OUTPUT["bullets"]}}
        result = self.rpc(bearer, "tools/call", call).json()["result"]
        self.assertFalse(result.get("isError"), result)
        output = result.get("structuredContent") or json.loads(result["content"][0]["text"])
        review_url = output["review_url"]
        review = urlsplit(review_url).path
        run_id = review.rsplit("/", 1)[-1]
        self.assertEqual(self.client.get("/docx/" + run_id).status_code, 409)
        self.assertIn("Stripe role", self.client.get("/").text)
        self.assertEqual(self.form(review, {"action": "approve", "revision": "0"}).status_code, 303)
        self.assertTrue(self.client.get("/docx/" + run_id).content.startswith(b"PK"))
        self.assertIn("Built a Python scheduler for 3 services.", self.client.get("/print/" + run_id).text)
        other = TestClient(self.app, base_url=ORIGIN, follow_redirects=False)
        # A different signed-in user cannot read the owner’s draft or either export.
        self.login("other@example.test", other)
        for path in (review, "/docx/" + run_id, "/print/" + run_id):
            self.assertEqual(other.get(path).status_code, 404)
        rotated = self.client.post("/token", data={"grant_type": "refresh_token", "client_id": client_id, "refresh_token": refresh})
        self.assertEqual(rotated.status_code, 200, rotated.text)
        new_bearer = rotated.json()["access_token"]
        self.assertEqual(self.rpc(bearer, "tools/list", {}).status_code, 401)
        with self.sessions.begin() as db:
            db.get(Account, OWNER).paid_until = 0
        self.assertTrue(self.rpc(new_bearer, "tools/call", call).json()["result"]["isError"])
        self.assertEqual(self.client.get("/docx/" + run_id).status_code, 200)
        self.assertEqual(self.form("/connect/disconnect", {}, self.client.get("/profile").text).status_code, 303)
        self.assertEqual(self.rpc(new_bearer, "tools/list", {}).status_code, 401)

    def test_first_login_can_enroll_but_only_verification_opens_workspace(self):
        with patch.object(self.identity, "factors", return_value=[]):
            response = self.form("/sign-in", {"email": "owner@example.test", "password": "test-password"})
            self.assertEqual(response.headers["location"], "/authenticator")
            response = self.form("/authenticator", {"enroll": "yes"})
            self.assertIn("authenticator setup QR code", response.text)
            self.assertEqual(self.client.get("/profile").status_code, 401)
            response = self.form("/authenticator", {"factor": FACTOR, "code": "123456"}, page=response.text)
            self.assertEqual(response.status_code, 303)
            self.assertEqual(self.client.get("/profile").status_code, 200)

    def test_password_reset_is_bound_to_same_browser_and_existing_totp(self):
        response = self.form("/reset-password", {"email": "owner@example.test"})
        self.assertIn("If a reset link can be sent", response.text)
        self.assertTrue(self.identity.calls[-1][1].startswith("/recover?"))
        self.assertEqual(self.client.get("/reset-password/finish").status_code, 403)
        response = self.client.get("/reset-password/callback?code=test-code")
        self.assertEqual(response.headers["location"], "/authenticator")
        self.assertEqual(self.client.get("/profile").status_code, 401)
        response = self.form("/authenticator", {"factor": FACTOR, "code": "123456"})
        self.assertEqual(response.headers["location"], "/reset-password/finish")
        self.assertEqual(self.client.get("/profile").status_code, 401)
        response = self.form("/reset-password/finish", {"password": "a-long-password"})
        self.assertEqual(response.headers["location"], "/sign-in")
        self.assertEqual(self.identity.calls[-2][:2], ("PUT", "/user"))

    def test_paid_period_uses_matching_test_price_and_excludes_refunds(self):
        end = int(time.time()) + 10000
        subscription = {"id": "sub_1", "status": "active"}
        invoice = {"livemode": False, "amount_paid": 1500, "charge": "ch_1",
                   "lines": {"data": [{"price": {"id": self.settings.stripe_price}, "period": {"end": end}}]}}
        responses = {"subscriptions": {"data": [subscription]},
                     "invoices": {"data": [invoice]}, "charges/ch_1": {"refunded": False}}
        with patch.object(self.billing, "request", side_effect=lambda path, **kw: responses[path]):
            self.assertEqual(self.billing.paid_through("cus_test"), end)
            responses["charges/ch_1"]["refunded"] = True
            self.assertEqual(self.billing.paid_through("cus_test"), 0)
