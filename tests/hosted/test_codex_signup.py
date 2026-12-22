"""Hosted OAuth signup with a synthetic identity provider and the Codex callback."""
import base64
from hashlib import sha256
import re
from unittest import TestCase
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

import httpx
from sqlalchemy import text
from starlette.testclient import TestClient

from hosted.identity import IdentityError, SupabaseIdentity
from hosted.store import Authorization
from tests.hosted.test_paid_workspace import (
    FACTOR, ORIGIN, OTHER, OWNER, FakeIdentity, Fernet, HostedClientMixin, Settings, create_app, database,
)


class CodexSignup(HostedClientMixin, TestCase):
    def setUp(self):
        self.settings = Settings(ORIGIN, "sqlite://", "https://example.supabase.co", "test",
                                 Fernet.generate_key().decode(), "", "", "", owner_id="signup",
                                 owner_email="owner@example.test")
        self.sessions = database(self.settings.db_url)
        with self.sessions.begin() as db:
            db.execute(text("ATTACH DATABASE ':memory:' AS pursuit_private"))
            db.execute(text("CREATE TABLE pursuit_private.pk_registration(slot integer, owner_id text)"))
            db.execute(text("INSERT INTO pursuit_private.pk_registration VALUES (1, :id)"), {"id": OWNER})
        self.identity = FakeIdentity()
        self.client = TestClient(create_app(self.settings, self.sessions, self.identity),
                                 base_url=ORIGIN, follow_redirects=False)
        self.client.__enter__()
        self.addCleanup(self.client.__exit__, None, None, None)
        self.verifier = "v" * 48
        self.client_id, self.consent = self.authorization(self.verifier, self.settings.codex_redirect)
        self.handle = parse_qs(urlsplit(self.consent).query)["request"][0]
        self.login = self.client.get(self.consent).headers["location"]
        html = self.client.get(self.login).text
        self.assertIn("Connect Codex", html)
        signup = re.search(r'href="(/sign-up[^"]*)"', html).group(1)
        form = self.client.get(signup).text
        self.credentials = {"email": self.settings.owner_email, "password": "test-password"}
        invalid = self.form("/sign-up", {**self.credentials, "password": "short"}, form)
        self.assertEqual(invalid.status_code, 400)
        self.assertFalse(self.identity.calls)
        self.waiting = self.form("/sign-up", self.credentials, invalid.text)
        self.assertEqual(self.waiting.status_code, 200)
        self.assertIn(self.login, self.waiting.text)
        _, path, body, _ = self.identity.calls[-1]
        self.assertEqual(parse_qs(urlsplit(path).query)["redirect_to"], [ORIGIN + "/sign-up/confirmed"])
        self.challenge = body["code_challenge"]
        self.callback = "/sign-up/confirmed?code=fresh"

    def test_signup_to_codex_workspace(self):
        self.assertEqual(self.client.get(self.callback).headers["location"], "/authenticator")
        _, path, data, _ = self.identity.calls[-1]
        self.assertEqual(path, "/token?grant_type=pkce")
        self.assertEqual(data["auth_code"], "fresh")
        verifier = data["code_verifier"]
        self.assertNotIn(verifier, self.waiting.text)
        self.assertEqual(base64.urlsafe_b64encode(sha256(verifier.encode()).digest()).decode().rstrip("="),
                         self.challenge)
        self.assertEqual(self.client.get("/profile").status_code, 401)
        with patch.object(self.identity, "factors", return_value=[]):
            setup = self.form("/authenticator", {"enroll": "yes"})
            self.assertIn("Set up an authenticator", setup.text)
            challenge = {"factor": FACTOR, "code": "123456"}
            verified = self.form("/authenticator", challenge, setup.text)
        self.assertEqual(verified.headers["location"], self.consent)
        screen = self.client.get(self.consent)
        self.assertIn("Allow Codex", screen.text)
        consent = {"request": self.handle, "allow": "yes"}
        redirect = self.form("/connect/client", consent, screen.text).headers["location"]
        self.assertEqual(redirect.split("?")[0], self.settings.codex_redirect)
        query = parse_qs(urlsplit(redirect).query)
        self.assertEqual(query["state"], ["test-state"])
        self.assertEqual(self.form("/connect/client", consent, screen.text).status_code, 400)
        exchange = {"grant_type": "authorization_code", "client_id": self.client_id,
                    "code": query["code"][0], "redirect_uri": self.settings.codex_redirect,
                    "code_verifier": self.verifier}
        grant = self.client.post("/token", data=exchange).json()
        self.assertEqual(self.client.post("/token", data=exchange).status_code, 400)
        result = self.rpc(grant["access_token"], "tools/call", {"name": "open_workspace", "arguments": {}})
        self.assertIn("Codex", result.text)
        self.assertNotIn("owner-recovery", result.text)

    def test_sign_in_diagnostics_and_retry_keep_the_codex_request(self):
        provider = SupabaseIdentity(self.settings)
        page = self.client.get(self.login).text
        for status, code, expected in [
            (400, "invalid_credentials", "email or password"),
            (400, "email_not_confirmed", "Confirm your email"),
            (429, "over_request_rate_limit", "Too many"),
            (500, "unexpected_failure", "service"),
            (401, "sensitive-unknown-code", "service"),
            (403, "user_banned", "email or password"),
            (400, "user_not_found", "email or password"),
        ]:
            with self.subTest(code=code), patch.object(self.identity, "sign_in", provider.sign_in), patch(
                "hosted.identity.httpx.request", return_value=httpx.Response(
                    status, json={"error_code": code, "msg": "private provider response"})
            ), self.assertLogs("hosted.identity", level="WARNING") as logs:
                reply = self.form("/sign-in", self.credentials, page)
                page = reply.text
                self.assertIn(expected, page)
                self.assertIn('action="/sign-in"', page)
                log = logs.output[0]
                self.assertIn("operation=password_sign_in", log)
                self.assertIn(f"status={status}", log)
                self.assertIn("code=" + (code if status != 401 else "unknown"), log)
                self.assertIn(f"password_sign_in / {status} / ", page)
                if code in {"user_banned", "user_not_found"}:
                    self.assertNotIn(code, page)
                self.assertIn(re.search(r"ref=([a-f0-9]+)", log).group(1), page)
                for private in ("private provider response", "sensitive-unknown-code", self.credentials["password"]):
                    self.assertNotIn(private, page + log)
                self.assertNotIn(self.settings.owner_email, log)
                self.assertNotIn(self.handle, log)
        self.assertEqual(self.form("/sign-in", self.credentials, page).status_code, 303)
        result = self.form("/authenticator", {"factor": FACTOR, "code": "123456"})
        self.assertEqual(result.headers["location"], self.consent)

    def test_other_browser_and_explicit_sign_in(self):
        self.client.cookies.clear()
        self.assertEqual(self.client.get(self.callback).headers["location"], "/sign-in")
        self.assertEqual(len(self.identity.calls), 1)
        self.form("/sign-in", self.credentials, self.client.get(self.login).text)
        response = self.form("/authenticator", {"factor": FACTOR, "code": "123456"})
        self.assertEqual(response.headers["location"], self.consent)
        denied = self.form("/connect/client", {"request": self.handle}, self.client.get(self.consent).text)
        self.assertIn("error=access_denied", denied.headers["location"])

    def test_factor_lookup_failure_is_distinct_from_failed_password(self):
        response = self.form("/sign-in", self.credentials, self.client.get(self.login).text)
        self.assertEqual(response.headers["location"], "/authenticator")
        with patch.object(self.identity, "factors", SupabaseIdentity(self.settings).factors), patch(
                "hosted.identity.httpx.request", return_value=httpx.Response(401, json={"code": "bad_jwt"})
        ), self.assertLogs("hosted.identity", level="WARNING") as logs:
            reply = self.client.get("/authenticator")
        self.assertIn("authenticator details", reply.text)
        self.assertIn("factor_lookup / 401 / bad_jwt", reply.text)
        self.assertIn("operation=factor_lookup status=401 code=bad_jwt", logs.output[0])
        self.assertNotIn("owner-password", logs.output[0] + reply.text)
        self.assertEqual(self.client.get("/profile").status_code, 401)

    def test_unstructured_sign_in_errors_never_echo_raw_data(self):
        for response in [httpx.Response(502, text="sensitive gateway error"),
                         httpx.ConnectTimeout("sensitive network error")]:
            with patch.object(self.identity, "sign_in", SupabaseIdentity(self.settings).sign_in), patch(
                    "hosted.identity.httpx.request", side_effect=[response]
            ), self.assertLogs("hosted.identity", level="WARNING") as logs:
                result = self.form("/sign-in", self.credentials, self.client.get(self.login).text)
            self.assertIn('action="/sign-in"', result.text)
            self.assertNotIn("sensitive", logs.output[0] + result.text)

    def test_invalid_link_wrong_owner_and_expiry(self):
        with patch.object(self.identity, "call", side_effect=IdentityError("invalid")):
            self.assertEqual(self.client.get(self.callback).status_code, 400)
        with patch.object(self.identity, "claims", return_value={"sub": OTHER, "email": self.settings.owner_email}):
            self.assertEqual(self.client.get(self.callback).status_code, 403)
        self.assertEqual(self.client.get("/authenticator").status_code, 401)
        with self.sessions.begin() as db:
            db.query(Authorization).update({"expires": 0})
        self.assertEqual(self.client.get(self.callback).status_code, 400)
        self.assertEqual(self.client.get(self.login).status_code, 400)
        self.assertEqual(self.client.get("/sign-up?connect=https://example.test").status_code, 400)

    def test_expired_request_after_confirmation_requires_new_consent(self):
        self.client.get(self.callback)
        with self.sessions.begin() as db:
            db.query(Authorization).update({"expires": 0})
        response = self.form("/authenticator", {"factor": FACTOR, "code": "123456"})
        self.assertIn("Connection expired", response.text)
        self.assertNotIn("location", response.headers)
        self.assertEqual(self.client.get(self.consent).status_code, 400)
        _, fresh = self.authorization(self.verifier, self.settings.codex_redirect)
        self.assertIn("Allow Codex", self.client.get(fresh).text)
