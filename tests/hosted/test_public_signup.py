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
from hosted.identity import AuthRequestError, IdentityError, SupabaseIdentity
from hosted.store import Account, Authorization, Grant, database
from hosted.web import create_app
from tests.fixtures import PROFILE
from tests.hosted.test_paid_workspace import FACTOR, FakeIdentity, HostedClientMixin, ORIGIN, OWNER
from urllib.parse import parse_qs, urlsplit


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

    def fresh_app(self, inline=False):
        settings = replace(self.settings, inline_connect_login=inline)
        sessions = database(settings.db_url)
        identity = FakeIdentity()
        client = TestClient(create_app(settings, sessions, identity), base_url=ORIGIN,
                            follow_redirects=False)
        client.__enter__()
        self.addCleanup(client.__exit__, None, None, None)
        return settings, sessions, identity, client

    def authorize_for(self, client, settings, verifier="v" * 48):
        with patch.object(self, "client", client, create=True), patch.object(self, "settings", settings):
            client_id, consent = self.authorization(verifier, settings.codex_redirect)
        return client_id, consent, parse_qs(urlsplit(consent).query)["request"][0]

    def test_inline_connect_login_both_flag_states(self):
        for inline in (False, True):
            with self.subTest(inline=inline):
                settings, sessions, identity, client = self.fresh_app(inline)
                client_id, consent, handle = self.authorize_for(client, settings)
                first = client.get(consent)
                if inline:
                    self.assertEqual(first.status_code, 200)
                    self.assertIn("Connect Codex", first.text)
                    self.assertIn('action="/sign-in"', first.text)
                    self.assertIn('action="/sign-up"', first.text)
                    csrf_values = set(re.findall(r'name="csrf" type="hidden" value="([^"]+)"', first.text))
                    self.assertEqual(len(csrf_values), 1)
                    self.assertIn(f"/sign-up?connect={handle}", first.text)
                else:
                    self.assertEqual(first.status_code, 303)
                    self.assertIn("/sign-in?connect=", first.headers["location"])
                    first = client.get(first.headers["location"])
                    self.assertEqual(first.status_code, 200)
                    self.assertNotIn('action="/sign-up"', first.text)
                with patch.object(identity, "sign_in",
                                  side_effect=AuthRequestError("password_sign_in", 400, "invalid_credentials")):
                    failed = self.form("/sign-in", {"email": "owner@example.test", "password": "bad"},
                                       first.text, client)
                self.assertEqual(failed.status_code, 400)
                self.assertIn('action="/sign-in"', failed.text)
                self.assertIn(f"/sign-up?connect={handle}", failed.text)
                signed = self.form("/sign-in", {"email": "owner@example.test",
                                                "password": "test-password"}, failed.text, client)
                self.assertEqual(signed.status_code, 303)
                self.assertEqual(signed.headers["location"], "/authenticator")
                verified = self.form("/authenticator", {"factor": FACTOR, "code": "123456"},
                                     client.get("/authenticator").text, client)
                self.assertEqual(verified.headers["location"], consent)
                screen = client.get(consent)
                self.assertIn("Allow Codex", screen.text)
                allowed = self.form("/connect/client", {"request": handle, "allow": "yes",
                                                        "manage": "yes"}, screen.text, client)
                code = parse_qs(urlsplit(allowed.headers["location"]).query)["code"][0]
                grant = client.post("/token", data={
                    "grant_type": "authorization_code", "client_id": client_id, "code": code,
                    "redirect_uri": settings.codex_redirect, "code_verifier": "v" * 48})
                self.assertEqual(grant.status_code, 200, grant.text)
                anon = TestClient(client.app, base_url=ORIGIN)
                self.addCleanup(anon.close)
                reply = anon.post("/mcp", headers={
                    "Authorization": "Bearer " + grant.json()["access_token"],
                    "Accept": "application/json, text/event-stream",
                    "MCP-Protocol-Version": "2025-11-25"},
                    json={"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}})
                self.assertEqual(reply.status_code, 200)

    def test_inline_public_signup_preserves_handle_and_does_not_echo_secrets(self):
        settings, sessions, identity, client = self.fresh_app(True)
        client_id, consent, handle = self.authorize_for(client, settings)
        page = client.get(consent)
        self.assertIn('action="/sign-up"', page.text)
        self.assertIn('action="/sign-in"', page.text)
        waiting = self.form("/sign-up", {"email": "first+new@example.test",
                                         "password": "test-password"}, page.text, client)
        self.assertEqual(waiting.status_code, 200)
        self.assertIn("Confirm your email", waiting.text)
        self.assertIn(f"/sign-in?connect={handle}", waiting.text)
        confirmation = client.get("/sign-up/confirmed?code=fresh")
        self.assertEqual(confirmation.status_code, 303)
        self.assertEqual(confirmation.headers["location"], "/authenticator")
        verifier = identity.calls[-1][2]["code_verifier"]
        authenticator = client.get("/authenticator")
        verified = self.form("/authenticator", {"factor": FACTOR, "code": "123456"},
                             authenticator.text, client)
        self.assertEqual(verified.headers["location"], consent)
        for private in (verifier, "code=fresh", "owner-password", "fresh"):
            self.assertNotIn(private, waiting.text + authenticator.text)
        screen = client.get(consent)
        self.assertIn("Start your career profile", screen.text)
        self.assertIn(settings.codex_redirect, screen.text)
        self.assertIn("Allow Codex", screen.text)
        result = self.form("/connect/client", {"request": handle, "allow": "yes", "manage": "yes",
                                               "name": "Alpha Test", "contact": "alpha@example.test",
                                               "tools": "yes"}, screen.text, client)
        self.assertEqual(result.status_code, 303)
        with sessions() as db:
            profile = db.get(Account, OWNER).profile
            self.assertEqual(profile["name"], "Alpha Test")
            self.assertEqual(profile["contact"], "alpha@example.test")
            self.assertTrue(profile["allowCareerTools"])

    def test_public_email_first_consent_profile_and_no_overwrite(self):
        settings, sessions, identity, client = self.fresh_app(True)
        self.login(client=client)
        _, consent, handle = self.authorize_for(client, settings)
        screen = client.get(consent)
        self.assertIn("Start your career profile", screen.text)
        self.assertIn(settings.codex_redirect, screen.text)
        denied = self.form("/connect/client", {"request": handle, "name": "Should Not Save",
                                               "tools": "yes"}, screen.text, client)
        self.assertIn("error=access_denied", denied.headers["location"])
        with sessions() as db:
            self.assertEqual(db.get(Account, OWNER).profile, {})
            self.assertEqual(db.query(Grant).count(), 0)
        _, consent2, handle2 = self.authorize_for(client, settings)
        screen2 = client.get(consent2)
        allowed = self.form("/connect/client", {"request": handle2, "allow": "yes",
                                                "name": "No Tools"}, screen2.text, client)
        self.assertEqual(allowed.status_code, 303)
        with sessions() as db:
            profile = db.get(Account, OWNER).profile
            self.assertEqual(profile["name"], "No Tools")
            self.assertFalse(profile["allowCareerTools"])

        settings, sessions, identity, client = self.fresh_app(True)
        self.login(client=client)
        _, consent, handle = self.authorize_for(client, settings)
        screen = client.get(consent)
        self.assertIn("Start your career profile", screen.text)
        saved = self.form("/profile", {**PROFILE, "tools": "yes"}, client=client)
        self.assertEqual(saved.status_code, 303)
        self.assertNotIn("Start your career profile", client.get(consent).text)
        conflict = self.form("/connect/client", {"request": handle, "allow": "yes", "manage": "yes",
                                                 "name": "Override", "tools": "yes"}, screen.text, client)
        self.assertEqual(conflict.status_code, 400)
        with sessions() as db:
            self.assertEqual(db.get(Account, OWNER).profile["name"], PROFILE["name"])
            self.assertEqual(db.query(Grant).count(), 0)
        resolved = self.form("/connect/client", {"request": handle, "allow": "yes",
                                                 "manage": "yes"}, screen.text, client)
        self.assertEqual(resolved.status_code, 303)
        with sessions() as db:
            self.assertEqual(db.get(Account, OWNER).profile["name"], PROFILE["name"])
            self.assertTrue(db.get(Account, OWNER).profile["allowCareerTools"])


    def test_recovery_preserves_valid_pending_handle_and_drops_expired(self):
        for expire_before_finish, expected in ((False, True), (True, False)):
            with self.subTest(expire=expire_before_finish):
                settings = replace(self.settings, recovery_email=True, inline_connect_login=True)
                sessions = database(settings.db_url)
                identity = FakeIdentity()
                client = TestClient(create_app(settings, sessions, identity), base_url=ORIGIN,
                                    follow_redirects=False)
                client.__enter__()
                self.addCleanup(client.__exit__, None, None, None)
                with patch.object(self, "client", client, create=True), \
                        patch.object(self, "settings", settings):
                    _, consent, handle = self.authorize_for(client, settings)
                    page = client.get(consent)
                    self.assertIn(f"/reset-password?connect={handle}", page.text)
                    reset = client.get(f"/reset-password?connect={handle}")
                    self.assertEqual(reset.status_code, 200)
                    self.assertIn(f"/sign-in?connect={handle}", reset.text)
                    requested = self.form("/reset-password", {"email": "owner@example.test"},
                                          reset.text, client)
                    self.assertEqual(requested.status_code, 200)
                    recovery_call = next(call for call in reversed(identity.calls)
                                         if call[1].startswith("/recover?"))
                    callback = parse_qs(urlsplit(recovery_call[1]).query)["redirect_to"][0]
                    callback_path = urlsplit(callback).path
                    self.assertEqual(callback_path, "/reset-password/callback")
                    challenge = client.get(callback_path + "?code=fresh")
                    self.assertEqual(challenge.status_code, 303)
                    self.assertEqual(challenge.headers["location"], "/authenticator")
                    verified = self.form("/authenticator", {"factor": FACTOR, "code": "123456"},
                                         client.get("/authenticator").text, client)
                    self.assertEqual(verified.headers["location"], "/reset-password/finish")
                    finish = client.get("/reset-password/finish")
                    self.assertEqual(finish.status_code, 200)
                    if expire_before_finish:
                        with sessions.begin() as db:
                            db.query(Authorization).update({"expires": 0})
                    changed = self.form("/reset-password/finish",
                                        {"password": "replacement-password"}, finish.text, client)
                    self.assertEqual(changed.status_code, 303)
                    if expected:
                        self.assertEqual(changed.headers["location"], f"/sign-in?connect={handle}")
                    else:
                        self.assertEqual(changed.headers["location"], "/sign-in")

    def test_email_link_other_browser_expired_pending_and_replay(self):
        settings, sessions, identity, client = self.fresh_app(True)
        client_id, consent, handle = self.authorize_for(client, settings)
        page = client.get(consent)
        waiting = self.form("/sign-up", {"email": "first+other@example.test",
                                         "password": "test-password"}, page.text, client)
        self.assertEqual(waiting.status_code, 200)
        other = TestClient(client.app, base_url=ORIGIN, follow_redirects=False)
        self.addCleanup(other.close)
        confirmation = other.get("/sign-up/confirmed?code=fresh")
        self.assertEqual(confirmation.status_code, 303)
        self.assertEqual(confirmation.headers["location"], "/sign-in")
        self.assertIn(f"/sign-in?connect={handle}", waiting.text)
        login_page = client.get(f"/sign-in?connect={handle}")
        self.assertEqual(login_page.status_code, 200)
        signed = self.form("/sign-in", {"email": "first+other@example.test",
                                        "password": "test-password"}, login_page.text, client)
        self.assertEqual(signed.status_code, 303)
        with sessions.begin() as db:
            db.query(Authorization).update({"expires": 0})
        expired = self.form("/authenticator", {"factor": FACTOR, "code": "123456"},
                            client.get("/authenticator").text, client)
        self.assertEqual(expired.status_code, 200)
        self.assertIn("Connection expired", expired.text)
        self.assertIn("fresh authorization", expired.text)
        self.assertIn("Open your workspace", expired.text)
        self.assertNotIn("location", expired.headers)
        self.assertNotIn("code=fresh", expired.text)

        client_id, fresh, handle = self.authorize_for(client, settings, "x" * 48)
        screen = client.get(fresh)
        self.assertIn("Allow Codex", screen.text)
        allowed = self.form("/connect/client", {"request": handle, "allow": "yes"}, screen.text, client)
        code = parse_qs(urlsplit(allowed.headers["location"]).query)["code"][0]
        exchange = {"grant_type": "authorization_code", "client_id": client_id, "code": code,
                    "redirect_uri": settings.codex_redirect, "code_verifier": "x" * 48}
        mismatch = client.post("/token", data={**exchange, "code_verifier": "z" * 48})
        self.assertEqual(mismatch.status_code, 400)
        grant = client.post("/token", data=exchange)
        self.assertEqual(grant.status_code, 200, grant.text)
        self.assertEqual(client.post("/token", data=exchange).status_code, 400)
        self.assertEqual(client.get("/profile").status_code, 200)

    def test_abandoned_flow_keeps_only_the_latest_handle(self):
        settings, sessions, identity, client = self.fresh_app(True)
        _, first_consent, first_handle = self.authorize_for(client, settings, "a" * 48)
        self.assertEqual(client.get(first_consent).status_code, 200)
        _, second_consent, second_handle = self.authorize_for(client, settings, "b" * 48)
        page = client.get(second_consent)
        self.assertNotIn(first_handle, page.text)
        signed = self.form("/sign-in", {"email": "owner@example.test", "password": "test-password"},
                           page.text, client)
        self.assertEqual(signed.status_code, 303)
        verified = self.form("/authenticator", {"factor": FACTOR, "code": "123456"},
                             client.get("/authenticator").text, client)
        self.assertEqual(verified.headers["location"], second_consent)

    def test_public_signup_desktop_flow_inline_flag(self):
        host = "https://workspace.example.test"
        settings = replace(self.settings, origin=host, inline_connect_login=True)
        sessions = database(settings.db_url)
        identity = FakeIdentity()
        client = TestClient(create_app(settings, sessions, identity), base_url=host,
                            follow_redirects=False)
        client.__enter__()
        self.addCleanup(client.__exit__, None, None, None)
        flow = AccountFlow(client, Target(host, settings.supabase_url, "Codex", 19877))
        flow.signup("desktop+inline@example.test", "test-password")
        self.assertEqual(client.get("/sign-up/confirmed?code=fresh").headers["location"], "/sign-in")
        flow.sign_in("desktop+inline@example.test", "test-password")
        flow.verify(flow.factors(), FACTOR, "123456")
        profile = flow.form("/profile")
        flow.save_profile(profile, dict(name="Desktop", contact="", linkedin="", github="", portfolio="",
                                        career="# Work experience\n## Engineer\n- Built Python services."), True)
        grant = flow.connect()
        self.assertTrue(grant["access"].startswith("manage."))
