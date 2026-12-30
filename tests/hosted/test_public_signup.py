"""Open registration with synthetic Supabase identities and real desktop MCP grants."""
from dataclasses import replace
import os
import re
import unittest
from unittest.mock import patch

from cryptography.fernet import Fernet
from starlette.testclient import TestClient

from desktop.account import AccountFlow, Target
from hosted.config import Settings
from hosted.identity import IdentityError, SupabaseIdentity
from hosted.store import database
from hosted.web import create_app
from tests.hosted.test_paid_workspace import FACTOR, FakeIdentity, HostedClientMixin, ORIGIN


class PublicSignup(HostedClientMixin, unittest.TestCase):
    def setUp(self):
        env = {"PUBLIC_URL": ORIGIN, "DATABASE_URL": "sqlite://",
               "SUPABASE_URL": "https://demo.supabase.co", "SUPABASE_PUBLISHABLE_KEY": "test",
               "HOSTED_COOKIE_KEY": Fernet.generate_key().decode(), "PURSUIT_PUBLIC_SIGNUP": "true"}
        with patch.dict(os.environ, env, clear=True):
            self.settings = Settings.from_env()

    def test_public_signup_rejects_private_settings(self):
        with patch.dict(os.environ, {"PURSUIT_PUBLIC_SIGNUP": "true"}, clear=True):
            os.environ["PURSUIT_OWNER_ID"] = "signup"
            os.environ["PURSUIT_OWNER_EMAIL"] = "reserved@example.test"
            with self.assertRaisesRegex(RuntimeError, "private owner"):
                Settings.from_env()

    def test_email_and_google_only_modes_are_exclusive(self):
        with self.assertRaisesRegex(RuntimeError, "public Google"):
            replace(self.settings, public_google=True)

    def test_unconfirmed_email_cannot_enroll(self):
        provider = SupabaseIdentity(self.settings)
        with patch.object(provider, "call", return_value={"email": "new@example.test"}):
            with self.assertRaisesRegex(IdentityError, "Confirm your email"):
                provider.factors("unverified")

    def test_public_codex_signup_returns_to_consent(self):
        identity = FakeIdentity()
        config = self.settings
        with TestClient(create_app(config, database(config.db_url), identity),
                        base_url=ORIGIN, follow_redirects=False) as client:
            self.client = client
            _, consent = self.authorization("v" * 48, config.codex_redirect)
            login = client.get(consent).headers["location"]
            signup = re.search(r'href="(/sign-up[^"]*)"', client.get(login).text).group(1)
            waiting = self.form("/sign-up", {"email": "first@example.test", "password": "test-password"},
                                client.get(signup).text)
            self.assertIn("Confirm your email", waiting.text)
            self.assertEqual(client.get("/sign-up/confirmed?code=fresh").headers["location"], "/authenticator")
            self.assertEqual(client.get("/profile").status_code, 401)
            result = self.form("/authenticator", {"factor": FACTOR, "code": "123456"})
            self.assertEqual(result.headers["location"], consent)
            self.assertIn("Allow Codex", client.get(consent).text)

    def test_two_desktop_signups_have_separate_profiles_and_grants(self):
        host = "https://workspace.example.test"
        config = replace(self.settings, origin=host)
        identity = FakeIdentity()
        app = create_app(config, database(config.db_url), identity)
        with TestClient(app, base_url=host, follow_redirects=False) as client:
            self.client = client
            self.assertIn("Use pursuit-kit-harness to start onboarding", client.get("/").text)
            self.assertEqual(client.post("/billing/checkout").status_code, 404)
            grants = {}
            for name, email in (("Alpha", "first+jobs@example.test"), ("Beta", "other@different.test")):
                client.cookies.clear()
                flow = AccountFlow(client, Target(host, config.supabase_url, "Codex", 19877))
                flow.signup(email, "test-password")
                self.assertTrue(identity.calls[-1][1].startswith("/signup?"))
                self.assertEqual(identity.calls[-1][2]["email"], email)
                flow.sign_in(email, "test-password")
                self.assertEqual(client.get("/profile").status_code, 401)
                flow.verify(flow.factors(), FACTOR, "123456")
                profile = flow.form("/profile")
                self.assertFalse(profile.values["name"])
                fields = dict(name=name, contact="", linkedin="", github="", portfolio="",
                              career=f"# Work experience\n## Engineer\n- Built Python services for {name}.")
                flow.save_profile(profile, fields, True)
                grants[name] = flow.connect()["access"]
            client.cookies.clear()
            for name, token in grants.items():
                reply = self.rpc(token, "tools/call", {"name": "review_career", "arguments": {}})
                self.assertIn("services for " + name, reply.text)
                self.assertNotIn("Beta" if name == "Alpha" else "Alpha", reply.text)
