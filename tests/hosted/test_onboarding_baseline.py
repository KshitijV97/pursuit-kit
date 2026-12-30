"""Freeze the existing signed-out/signed-in onboarding contracts by deployment mode."""
from dataclasses import replace
import re
import unittest
from urllib.parse import parse_qs, urlsplit

from cryptography.fernet import Fernet
from starlette.testclient import TestClient

from desktop.account import AccountFlow, Target
from hosted.store import Account, Grant, OAuthClient, database
from hosted.config import Settings
from hosted.web import create_app
from tests.fixtures import PROFILE
from tests.hosted.test_paid_workspace import FACTOR, ORIGIN, OWNER, OTHER, FakeIdentity
from tests.hosted.test_public_google import GoogleIdentity


def csrf(html):
    return re.search(r'name="csrf" type="hidden" value="([^"]+)"', html).group(1)


class BaselineMixin:
    def make_client(self, settings, identity):
        self.sessions = database(settings.db_url)
        app = create_app(settings, self.sessions, identity)
        client = TestClient(app, base_url=settings.origin, follow_redirects=False)
        client.__enter__()
        self.addCleanup(client.__exit__, None, None, None)
        return client

    def register(self, client, redirect):
        response = client.post("/register", json={
            "client_name": "Synthetic", "redirect_uris": [redirect],
            "grant_types": ["authorization_code", "refresh_token"], "response_types": ["code"],
            "scope": "resume offline_access", "token_endpoint_auth_method": "none"})
        self.assertEqual(response.status_code, 201, response.text)
        return response.json()["client_id"]

    def authorize(self, client, redirect):
        client_id = self.register(client, redirect)
        verifier = "v" * 48
        from hashlib import sha256
        import base64
        challenge = base64.urlsafe_b64encode(sha256(verifier.encode()).digest()).decode().rstrip("=")
        response = client.get("/authorize", params={
            "client_id": client_id, "redirect_uri": redirect, "response_type": "code",
            "scope": "resume offline_access", "code_challenge": challenge,
            "code_challenge_method": "S256", "resource": ORIGIN + "/mcp", "state": "test-state"})
        self.assertEqual(response.status_code, 302, response.text)
        location = urlsplit(response.headers["location"])
        return client_id, verifier, location.path + "?" + location.query

    def consent_allow(self, client, consent, *, manage=True):
        html = client.get(consent).text
        handle = parse_qs(urlsplit(consent).query)["request"][0]
        data = {"request": handle, "allow": "yes", "manage": "yes" if manage else ""}
        response = client.post("/connect/client", data={"csrf": csrf(html), **data})
        self.assertEqual(response.status_code, 303, response.text)
        return response.headers["location"]


class PublicEmailBaseline(BaselineMixin, unittest.TestCase):
    def setUp(self):
        self.settings = Settings(
            ORIGIN, "sqlite://", "https://example.supabase.co", "test",
            Fernet.generate_key().decode(), "", "", "", public_signup=True)
        self.identity = FakeIdentity()
        self.client = self.make_client(self.settings, self.identity)

    def test_signed_out_sequence_and_denial(self):
        _, _, consent = self.authorize(self.client, self.settings.codex_redirect)
        self.assertTrue(consent.startswith("/connect/client?"))
        signed_out = self.client.get(consent)
        self.assertEqual(signed_out.status_code, 303)
        location = signed_out.headers["location"]
        self.assertTrue(location.startswith("/sign-in?connect="))
        sign_in = self.client.get(location)
        self.assertEqual(sign_in.status_code, 200)
        self.assertIn("Connect Codex", sign_in.text)
        self.assertIn('action="/sign-in"', sign_in.text)
        result = self.client.post("/sign-in", data={
            "csrf": csrf(sign_in.text), "email": "owner@example.test", "password": "test-password"})
        self.assertEqual(result.status_code, 303)
        self.assertEqual(result.headers["location"], "/authenticator")
        verified = self.client.post("/authenticator", data={
            "csrf": csrf(self.client.get("/authenticator").text), "factor": FACTOR, "code": "123456"})
        self.assertEqual(verified.status_code, 303)
        self.assertEqual(verified.headers["location"], consent)
        page = self.client.get(consent)
        self.assertEqual(page.status_code, 200)
        self.assertIn("Allow Codex", page.text)
        self.assertNotIn("Start your career profile", page.text)
        handle = parse_qs(urlsplit(consent).query)["request"][0]
        denied = self.client.post("/connect/client", data={"csrf": csrf(page.text), "request": handle})
        self.assertEqual(denied.status_code, 303)
        self.assertIn("error=access_denied", denied.headers["location"])
        with self.sessions() as db:
            self.assertEqual(db.get(Account, OWNER).profile, {})
            self.assertEqual(db.query(Grant).count(), 0)

    def test_stored_grant_permissions_and_profile_defaults(self):
        self.client.post("/sign-in", data={
            "csrf": csrf(self.client.get("/sign-in").text), "email": "owner@example.test", "password": "test-password"})
        verified = self.client.post("/authenticator", data={
            "csrf": csrf(self.client.get("/authenticator").text), "factor": FACTOR, "code": "123456"})
        self.assertEqual(verified.status_code, 303)
        profile_page = self.client.get("/profile").text
        self.assertNotIn("checked", profile_page.split("career-access")[1].split("Why allow")[0])
        saved = self.client.post("/profile", data={
            "csrf": csrf(profile_page), "name": "Owner", "contact": "", "linkedin": "", "portfolio": "",
            "github": "", "career": "", "version": re.search(r'name="version" value="([^"]+)"', profile_page).group(1)})
        self.assertEqual(saved.status_code, 303)
        client_id, verifier, consent = self.authorize(self.client, self.settings.claude_redirect)
        location = self.consent_allow(self.client, consent, manage=False)
        self.assertTrue(location.startswith(self.settings.claude_redirect + "?"))
        code = parse_qs(urlsplit(location).query)["code"][0]
        with self.sessions() as db:
            self.assertFalse(db.get(Account, OWNER).profile["allowCareerTools"])
        exchange = {"grant_type": "authorization_code", "client_id": client_id, "code": code,
                    "redirect_uri": self.settings.claude_redirect, "code_verifier": verifier}
        token = self.client.post("/token", data=exchange)
        self.assertEqual(token.status_code, 200, token.text)
        self.assertEqual(self.client.post("/token", data=exchange).status_code, 400)
        with self.sessions() as db:
            row = db.query(Grant).one()
            self.assertEqual(row.owner, OWNER)
            self.assertTrue(row.access.startswith("manage.") is False)
            self.assertFalse(token.json()["access_token"].startswith("manage."))
            self.assertTrue(token.json()["refresh_token"].startswith("offline."))
            client_row = db.get(OAuthClient, row.client_id)
            self.assertEqual(client_row.configuration["redirect_uris"], [self.settings.claude_redirect])


class PublicGoogleBaseline(BaselineMixin, unittest.TestCase):
    def setUp(self):
        self.settings = replace(
            Settings(ORIGIN, "sqlite://", "https://example.supabase.co", "test",
                     Fernet.generate_key().decode(), "", "", ""),
            public_google=True, gemini_redirect="https://oauth-redirect.googleusercontent.com/r/example")
        self.identity = GoogleIdentity()
        self.client = self.make_client(self.settings, self.identity)

    def google(self, subject):
        response = self.client.get("/auth/google")
        params = parse_qs(urlsplit(response.headers["location"]).query)
        self.assertEqual(params["redirect_to"], [ORIGIN + "/auth/google/callback"])
        return self.client.get("/auth/google/callback?code=" + subject)

    def test_signed_out_sequence_and_first_consent_profile(self):
        _, _, consent = self.authorize(self.client, self.settings.codex_redirect)
        signed_out = self.client.get(consent)
        self.assertEqual(signed_out.status_code, 303)
        self.assertTrue(signed_out.headers["location"].startswith("/sign-in?connect="))
        sign_in = self.client.get(signed_out.headers["location"])
        self.assertIn("Continue with Google", sign_in.text)
        callback = self.google(OWNER)
        self.assertEqual(callback.status_code, 303)
        self.assertEqual(callback.headers["location"], consent)
        page = self.client.get(consent)
        self.assertIn("Start your career profile", page.text)
        self.assertIn("Allow Codex", page.text)
        handle = parse_qs(urlsplit(consent).query)["request"][0]
        data = {"csrf": csrf(page.text), "request": handle, "allow": "yes", "manage": "yes",
                "name": PROFILE["name"], "tools": "yes"}
        response = self.client.post("/connect/client", data=data)
        self.assertEqual(response.status_code, 303)
        self.assertTrue(response.headers["location"].startswith(self.settings.codex_redirect + "?"))
        with self.sessions() as db:
            account = db.get(Account, OWNER)
            self.assertEqual(account.profile["name"], PROFILE["name"])
            self.assertTrue(account.profile["allowCareerTools"])


class PrivateBaseline(BaselineMixin, unittest.TestCase):
    def setUp(self):
        self.settings = replace(
            Settings(ORIGIN, "sqlite://", "https://example.supabase.co", "test",
                     Fernet.generate_key().decode(), "", "", ""),
            owner_id=OWNER, owner_email="owner@example.test")
        self.identity = FakeIdentity()
        self.client = self.make_client(self.settings, self.identity)

    def test_signed_out_and_signed_in_sequence(self):
        _, _, consent = self.authorize(self.client, self.settings.codex_redirect)
        signed_out = self.client.get(consent)
        self.assertEqual(signed_out.status_code, 303)
        self.assertEqual(signed_out.headers["location"], "/sign-in?connect=" + parse_qs(urlsplit(consent).query)["request"][0])
        sign_in = self.client.get(signed_out.headers["location"])
        self.assertIn("Use the email reserved for your private workspace.", sign_in.text)
        post = self.client.post("/sign-in", data={
            "csrf": csrf(sign_in.text), "email": "owner@example.test", "password": "test-password"})
        self.assertEqual(post.headers["location"], "/authenticator")
        verified = self.client.post("/authenticator", data={
            "csrf": csrf(self.client.get("/authenticator").text), "factor": FACTOR, "code": "123456"})
        self.assertEqual(verified.headers["location"], consent)
        page = self.client.get(consent)
        self.assertIn("Allow Codex", page.text)
        self.assertNotIn("Start your career profile", page.text)
        location = self.consent_allow(self.client, consent)
        self.assertTrue(location.startswith(self.settings.codex_redirect + "?"))


class MountedBaseline(BaselineMixin, unittest.TestCase):
    def setUp(self):
        self.settings = replace(
            Settings(ORIGIN, "sqlite://", "https://example.supabase.co", "test",
                     Fernet.generate_key().decode(), "", "", ""),
            public_signup=True)
        self.client = self.make_client(self.settings, FakeIdentity())

    def test_mounted_discovery_and_mcp_challenge_routes(self):
        server = self.client.get("/.well-known/oauth-authorization-server")
        self.assertEqual(server.status_code, 200)
        self.assertEqual(server.json()["issuer"].rstrip("/"), ORIGIN)
        self.assertEqual(server.json()["authorization_endpoint"], ORIGIN + "/authorize")
        self.assertEqual(server.json()["token_endpoint"], ORIGIN + "/token")
        self.assertEqual(server.json()["registration_endpoint"], ORIGIN + "/register")
        for path in ("/.well-known/oauth-protected-resource", "/.well-known/oauth-protected-resource/mcp"):
            response = self.client.get(path)
            self.assertEqual(response.status_code, 200, path)
            self.assertEqual(response.json()["resource"], ORIGIN + "/mcp")
            self.assertEqual([item.rstrip("/") for item in response.json()["authorization_servers"]], [ORIGIN])
        challenge = self.client.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
        self.assertEqual(challenge.status_code, 401)
        self.assertIn("resource_metadata", challenge.headers.get("www-authenticate", ""))

    def test_desktop_account_flow_uses_original_paths(self):
        flow = AccountFlow(self.client, Target("https://workspace.example.test", "https://example.supabase.co",
                                               "Codex", 19877))
        self.assertEqual(flow.form("/sign-up").action, "/sign-up")
        self.assertEqual(flow.form("/sign-in").action, "/sign-in")


if __name__ == "__main__":
    unittest.main()
