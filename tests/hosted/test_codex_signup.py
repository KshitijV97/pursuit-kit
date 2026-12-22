"""Hosted OAuth signup with a synthetic identity provider and the Codex callback."""
import base64
from hashlib import sha256
import re
from unittest import TestCase
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from sqlalchemy import text
from starlette.testclient import TestClient

from hosted.identity import IdentityError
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

    def test_other_browser_and_explicit_sign_in(self):
        self.client.cookies.clear()
        self.assertEqual(self.client.get(self.callback).headers["location"], "/sign-in")
        self.assertEqual(len(self.identity.calls), 1)
        self.form("/sign-in", self.credentials, self.client.get(self.login).text)
        response = self.form("/authenticator", {"factor": FACTOR, "code": "123456"})
        self.assertEqual(response.headers["location"], self.consent)
        denied = self.form("/connect/client", {"request": self.handle}, self.client.get(self.consent).text)
        self.assertIn("error=access_denied", denied.headers["location"])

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
