"""Exercise the private harness against real hosted routes using synthetic accounts."""
import asyncio
from contextlib import nullcontext
import json
from pathlib import Path
import sys
from threading import Event, Timer
import time
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch
from urllib.parse import urlencode

import httpx
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from sqlalchemy import text
from starlette.testclient import TestClient

from desktop.account import (AccountFlow, CredentialsRejected, INITIAL_CONNECT_BUDGET,
                             SetupError, Target, wait_until_ready)
from desktop.bridge import Bridge
from desktop.vault import Vault
from hosted.identity import SupabaseIdentity
from tests.hosted.test_paid_workspace import (
    FACTOR, OWNER, PROFILE, FakeIdentity, Fernet, Settings, create_app, database,
)

HOST = "https://workspace.example.test"
AUTH = "https://test-project.supabase.co"
EMAIL = "owner@example.test"


class HarnessTest(unittest.TestCase):
    def setUp(self):
        self.settings = Settings(HOST, "sqlite://", AUTH, "test", Fernet.generate_key().decode(),
                                 "", "", "", owner_id="signup", owner_email=EMAIL, recovery_email=True)
        self.sessions = database(self.settings.db_url)
        with self.sessions.begin() as db:
            db.execute(text("ATTACH DATABASE ':memory:' AS pursuit_private"))
            db.execute(text("CREATE TABLE pursuit_private.pk_registration(slot integer, owner_id text)"))
            db.execute(text("INSERT INTO pursuit_private.pk_registration VALUES (1, :id)"), {"id": OWNER})
        self.identity = FakeIdentity()
        self.app = create_app(self.settings, self.sessions, self.identity)
        self.http = TestClient(self.app, base_url=HOST, follow_redirects=False)
        self.http.__enter__()
        self.addCleanup(self.http.__exit__, None, None, None)
        self.flow = AccountFlow(self.http, Target(HOST, AUTH, "Codex", 19877))

    def mail(self, callback, recovery=False):
        original = self.http.get
        def verify(url, **kw):
            if url == AUTH + "/auth/v1/verify":
                self.assertFalse(kw["follow_redirects"])
                return httpx.Response(303, headers={"location": callback + "?code=verified"})
            return original(url, **kw)
        link = AUTH + "/auth/v1/verify?" + urlencode(dict(token="test", type="recovery" if recovery else "signup",
                                                        redirect_to=callback))
        with patch.object(self.http, "get", side_effect=verify):
            self.flow.verify_mail(link, recovery)

    def authenticate(self):
        self.flow.sign_in(EMAIL, "test-password")
        form = self.flow.factors()
        self.flow.verify(form, FACTOR, "123456")

    def test_password_length_boundaries(self):
        for size in (11, 12, 1024, 1025):
            with self.subTest(size=size):
                password = "a" * size
                if size in (12, 1024):
                    self.flow.signup(EMAIL, password)
                    continue
                with patch.object(self.flow, "form") as form, self.assertRaises(CredentialsRejected):
                    self.flow.signup(EMAIL, password)
                form.assert_not_called()
                reply = self.flow.post("/sign-up", self.flow.form("/sign-up"), email=EMAIL, password=password)
                self.assertEqual(reply.status_code, 400)
                self.assertIn('aria-describedby="password-error"', reply.text)
                self.assertIn(f'value="{EMAIL}"', reply.text)
                self.assertNotIn(password, reply.text)

    def test_password_rejection_is_safe_and_retryable(self):
        provider = SupabaseIdentity(self.settings)
        def reject(code):
            return httpx.Response(422, json={"error_code": code, "msg": "sensitive provider details"})

        with patch.object(self.identity, "call", provider.call), patch(
                "hosted.identity.httpx.request", return_value=reject("weak_password")):
            with self.assertRaisesRegex(CredentialsRejected, "too weak"):
                self.flow.signup(EMAIL, "test-password")
            reply = self.flow.post("/sign-up", self.flow.form("/sign-up"), email=EMAIL, password="test-password")
            self.assertIn("too weak", reply.text)
            self.assertNotIn("sensitive provider details", reply.text)
            self.assertNotIn("test-password", reply.text)

        self.flow.recover(EMAIL)
        from urllib.parse import parse_qs, urlsplit
        callback = parse_qs(urlsplit(self.identity.calls[-1][1]).query)["redirect_to"][0]
        self.mail(callback, True)
        self.flow.verify(self.flow.factors(), FACTOR, "123456", True)
        with patch.object(self.identity, "call", provider.call), patch(
                "hosted.identity.httpx.request", return_value=reject("same_password")):
            with self.assertRaisesRegex(CredentialsRejected, "different"):
                self.flow.reset("test-password")
        self.flow.reset("replacement-password")

    def test_signup_to_grant_and_shared_profile(self):
        self.flow.signup(EMAIL, "test-password")
        self.assertTrue(self.identity.calls[-1][1].startswith("/signup?"))
        self.mail(HOST + "/sign-up/confirmed")
        self.flow.sign_in(EMAIL, "test-password")
        with patch.object(self.identity, "factors", return_value=[]), patch.object(
                self.identity, "enroll", return_value={"id": FACTOR, "totp": {"secret": "A" * 32}}):
            form = self.flow.factors()
            self.assertEqual(form.secret, "A" * 32)
            with self.assertRaises(SetupError):
                self.flow.verify(form, FACTOR, "000000")
            self.assertEqual(self.http.get("/profile").status_code, 401)
            self.flow.verify(form, FACTOR, "123456")
        fields = {key: PROFILE.get(key, "") for key in ("name", "contact", "linkedin", "github", "portfolio", "career")}
        self.flow.save_profile(self.flow.form("/profile"), fields, True)
        first = self.flow.connect()
        self.http.cookies.clear()
        self.flow = AccountFlow(self.http, Target(HOST, AUTH, "Claude Code", 19878))
        self.authenticate()
        saved = self.flow.form("/profile").values
        self.assertEqual(saved["name"], fields["name"])
        self.assertEqual(saved["career"], fields["career"])
        self.assertEqual(saved["tools"], "yes")
        second = self.flow.connect()
        self.assertNotEqual(first["id"], second["id"])
        for grant, label in ((first, "Codex"), (second, "Claude Code")):
            reply = self.http.post("/mcp", headers={"Authorization": "Bearer " + grant["access"],
                "Accept": "application/json, text/event-stream", "MCP-Protocol-Version": "2025-11-25"},
                json={"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                      "params": {"name": "review_career", "arguments": {}}})
            result = reply.json()["result"]
            info = result.get("structuredContent") or json.loads(result["content"][0]["text"])
            self.assertEqual(info["compute"]["client"], label)
            self.assertEqual(info["compute"]["pursuit_kit_model_calls"], 0)
        vault = Vault.__new__(Vault)
        vault.service, vault.client, vault.keychain = "test", "Codex", Mock()
        vault.locked = nullcontext
        vault.keychain.get_password.return_value = json.dumps({**first, "expires": time.time() - 1})
        self.assertNotEqual(vault.access(self.http), first["access"])
        vault.keychain.get_password.return_value = vault.keychain.set_password.call_args.args[2]
        vault.disconnect(self.http)
        vault.keychain.delete_password.assert_called_once()

    def test_bridge_round_trip(self):
        self.authenticate()
        grant = self.flow.connect()
        bridge = Bridge(self.flow.target)
        transport = httpx.ASGITransport(app=self.app)
        factory = httpx.AsyncClient

        def make_http(**kwargs):
            return factory(transport=transport, **kwargs)

        with patch.object(bridge, "access", return_value=grant["access"]), patch(
                "desktop.bridge.httpx.AsyncClient", side_effect=make_http):
            response = asyncio.run(bridge.forward("open_workspace", {}))
            history = asyncio.run(bridge.forward("get_resume", {}))
        self.assertFalse(history.isError)
        listing = history.structuredContent or json.loads(history.content[0].text)
        self.assertEqual(listing["resumes"], [])
        self.assertFalse(response.isError)
        data = response.structuredContent or json.loads(response.content[0].text)
        self.assertEqual(data["workspace_url"], HOST + "/")
        self.assertNotIn(grant["access"], str(response))
        self.assertNotIn(grant["refresh"], str(response))

    def test_recovery_needs_factor(self):
        from urllib.parse import parse_qs, urlsplit
        self.flow.recover(EMAIL)
        callback = parse_qs(urlsplit(self.identity.calls[-1][1]).query)["redirect_to"][0]
        self.mail(callback, True)
        with self.assertRaises(SetupError):
            self.flow.reset("replacement-password")
        self.flow.verify(self.flow.factors(), FACTOR, "123456", True)
        self.flow.reset("replacement-password")
        self.assertEqual(self.identity.calls[-2][:2], ("PUT", "/user"))

    def test_untrusted_link_and_redirect_blocked(self):
        valid = AUTH + "/auth/v1/verify?token=test&type=signup&redirect_to=" + HOST + "/sign-up/confirmed"
        with patch.object(self.http, "get") as get:
            for link in (valid.replace(AUTH, AUTH + ".example.com"), valid.replace(HOST, "https://other.test"),
                         valid.replace("signup", "recovery"), valid.replace("https:", "http:"), valid + "&type=email"):
                with self.assertRaises(SetupError):
                    self.flow.verify_mail(link)
            get.assert_not_called()
            get.return_value = httpx.Response(302, headers={"location": "https://evil.example/?code=test"})
            with self.assertRaises(SetupError):
                self.flow.verify_mail(valid)
            get.assert_called_once()

    def test_consent_callback_must_match_state_and_client(self):
        self.authenticate()
        post = self.http.post
        def altered(path, **kwargs):
            if path == "/connect/client":
                return httpx.Response(303, headers={"location": self.flow.target.callback + "?state=bad&code=test"})
            self.assertNotEqual(path, "/token")
            return post(path, **kwargs)
        with patch.object(self.http, "post", side_effect=altered), self.assertRaises(SetupError):
            self.flow.connect()


class StdioHarness(unittest.IsolatedAsyncioTestCase):
    async def test_tools_and_privacy(self):
        for label in ("Codex", "Claude Code"):
            params = StdioServerParameters(command=sys.executable, args=[
                str(Path("harness_mcp.py").resolve()), "--origin", HOST, "--auth", AUTH, "--client", label])
            async with stdio_client(params) as (read, write), ClientSession(read, write) as session:
                await session.initialize()
                tools = {t.name: t for t in (await session.list_tools()).tools}
                self.assertEqual(len(tools), 14)
                self.assertIn("submit_resume", tools)
                for name in ("start_onboarding", "onboarding_status"):
                    self.assertFalse(tools[name].inputSchema["additionalProperties"])
                    self.assertFalse(tools[name].inputSchema["properties"])

    async def test_launcher_has_no_private_arguments(self):
        bridge = Bridge(Target(HOST, AUTH, "Codex", 19877))
        with patch("desktop.bridge.subprocess.Popen") as launch:
            launch.return_value.poll.return_value = None
            self.assertEqual(bridge.start()["status"], "pending")
            bridge.start()
            launch.assert_called_once()
            self.assertNotIn("password", str(launch.call_args))


class ConnectionWait(unittest.TestCase):
    @staticmethod
    def response(status, data=None, headers=None):
        return SimpleNamespace(status_code=status, headers=headers or {},
                               json=lambda: data)

    def test_readiness_uses_one_total_budget_and_cancellable_wait(self):
        self.assertEqual(INITIAL_CONNECT_BUDGET, 90.0)
        calls = []

        class FakeHTTP:
            def get(self, path, timeout=None):
                calls.append((path, timeout))
                if len(calls) == 1:
                    return ConnectionWait.response(503, {"status": "unavailable"},
                                                   {"retry-after": "0.02"})
                return ConnectionWait.response(200, {"status": "ready"})

        started = time.monotonic()
        self.assertEqual(wait_until_ready(FakeHTTP(), Event(), budget=0.5), "ready")
        self.assertLess(time.monotonic() - started, 0.5)
        self.assertEqual([path for path, _ in calls], ["/readyz", "/readyz"])
        self.assertTrue(all(0 < timeout <= 0.5 for _, timeout in calls))

        interval_calls = []

        class TimeoutHTTP:
            def get(self, path, timeout=None):
                interval_calls.append(timeout)
                return ConnectionWait.response(503, {"status": "unavailable"},
                                               {"retry-after": "0.02"})

        started = time.monotonic()
        self.assertEqual(wait_until_ready(TimeoutHTTP(), Event(), budget=0.08), "timeout")
        elapsed = time.monotonic() - started
        self.assertLess(elapsed, 0.5)
        self.assertGreaterEqual(len(interval_calls), 2)

        cancelled = Event()
        Timer(0.05, cancelled.set).start()
        started = time.monotonic()
        class Slow:
            def get(self, path, timeout=None):
                return ConnectionWait.response(503, {"status": "unavailable"},
                                               {"retry-after": "10"})
        self.assertEqual(wait_until_ready(Slow(), cancelled, budget=5), "cancelled")
        self.assertLess(time.monotonic() - started, 0.5)
        self.assertEqual(wait_until_ready(Slow(), Event(), budget=0.02), "timeout")

    def test_old_server_without_readyz_does_not_block_login(self):
        class Old:
            def get(self, path, timeout=None):
                return SimpleNamespace(status_code=404, headers={}, json=lambda: {})
        self.assertEqual(wait_until_ready(Old(), Event(), budget=1), "unknown")

    def test_vault_service_binds_origin_and_client(self):
        from types import ModuleType
        keyring = ModuleType("keyring")
        keyring.__path__ = []
        backends = ModuleType("keyring.backends")
        backends.__path__ = []
        macos = ModuleType("keyring.backends.macOS")
        macos.Keyring = Mock
        keyring.backends = backends
        backends.macOS = macos
        with patch.dict(sys.modules, {
                "keyring": keyring, "keyring.backends": backends,
                "keyring.backends.macOS": macos}):
            vault = Vault(Target(HOST, AUTH, "Claude Code", 19878))
        self.assertEqual(vault.service, "Pursuit Kit harness " + HOST)
        self.assertEqual(vault.client, "Claude Code")
