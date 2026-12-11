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
from hosted.identity import IdentityError
from hosted.store import Account, database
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
        return {"sub": OTHER if token.startswith("other") else OWNER}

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


class HostedAcceptance(unittest.TestCase):
    def setUp(self):
        self.settings = Settings(ORIGIN, "sqlite://", "https://example.supabase.co", "test",
                                 Fernet.generate_key().decode(), "sk_test_example", "price_example",
                                 "whsec_example", recovery_email=True)
        self.sessions = database(self.settings.db_url)
        self.identity = FakeIdentity()
        self.billing = StripeBilling(self.settings)
        self.app = create_app(self.settings, self.sessions, self.identity, self.billing)
        self.client = TestClient(self.app, base_url=ORIGIN, follow_redirects=False)
        self.client.__enter__()
        self.addCleanup(self.client.__exit__, None, None, None)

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

    def authorization(self, verifier):
        configuration = {"redirect_uris": [self.settings.claude_redirect], "token_endpoint_auth_method": "none",
                         "grant_types": ["authorization_code", "refresh_token"], "response_types": ["code"]}
        failure = self.client.post("/register", json={**configuration, "redirect_uris": ["https://example.test"]})
        self.assertEqual(failure.status_code, 400)
        registered = self.client.post("/register", json=configuration)
        self.assertEqual(registered.status_code, 201, registered.text)
        client_id = registered.json()["client_id"]
        challenge = base64.urlsafe_b64encode(sha256(verifier.encode()).digest()).decode().rstrip("=")
        response = self.client.get("/authorize", params={"client_id": client_id,
            "redirect_uri": self.settings.claude_redirect, "response_type": "code", "scope": "resume",
            "code_challenge": challenge, "code_challenge_method": "S256", "resource": ORIGIN + "/mcp", "state": "test-state"})
        self.assertEqual(response.status_code, 302, response.text)
        return client_id, urlsplit(response.headers["location"]).path + "?" + urlsplit(response.headers["location"]).query

    def send_event(self, identifier="evt_test", live=False, customer="cus_test"):
        raw = json.dumps({"id": identifier, "type": "invoice.paid", "object": "event", "livemode": live,
                          "data": {"object": {"customer": customer}}})
        stamp = int(time.time())
        signature = stripe.WebhookSignature._compute_signature(f"{stamp}.{raw}", self.settings.stripe_webhook)
        return self.client.post("/billing/webhook", content=raw, headers={"Stripe-Signature": f"t={stamp},v1={signature}"})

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
        self.assertEqual(len(listed), 3)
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
