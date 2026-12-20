"""Stripe test checkout and paid access based on paid invoice line items."""
from time import time

import httpx
import stripe
from sqlalchemy import select

from hosted.store import Account, StripeEvent


class BillingError(ValueError):
    pass


class StripeBilling:
    events = {"checkout.session.completed", "invoice.paid", "invoice.payment_failed",
              "customer.subscription.updated", "customer.subscription.deleted", "charge.refunded",
              "charge.dispute.created", "charge.dispute.closed"}

    def __init__(self, settings):
        self.settings = settings
        if not settings.stripe_key.startswith(("sk_test_", "rk_test_")):
            raise RuntimeError("Only Stripe test keys are supported.")

    def request(self, path, data=None, params=None, idempotency_key=None):
        headers = {"Stripe-Version": "2024-06-20"}
        if idempotency_key:
            headers["Idempotency-Key"] = idempotency_key
        try:
            response = httpx.request("POST" if data is not None else "GET",
                                     "https://api.stripe.com/v1/" + path, data=data, params=params,
                                     auth=(self.settings.stripe_key, ""), headers=headers, timeout=10)
        except httpx.RequestError as exc:
            raise BillingError("Stripe is temporarily unavailable. Please try again.") from exc
        if response.is_error:
            raise BillingError("Stripe could not complete this request. Check the test configuration.")
        result = response.json()
        if result.get("livemode") is True:
            raise BillingError("Only Stripe test-mode objects are accepted.")
        return result

    def checkout(self, sessions, user_id):
        with sessions.begin() as session:
            account = session.get(Account, user_id, with_for_update=True)
            if not account.stripe_customer:
                customer = self.request("customers", {"metadata[pursuit_account]": user_id},
                                        idempotency_key="pursuit-customer-" + user_id)
                account.stripe_customer = customer["id"]
            customer = account.stripe_customer
            if account.stripe_checkout:
                previous = self.request("checkout/sessions/" + account.stripe_checkout)
                if previous["status"] == "open":
                    return previous["url"]
            subscriptions = self.subscriptions(customer)
            if any(item["status"] in ("active", "past_due", "unpaid", "trialing", "incomplete")
                   for item in subscriptions):
                return self.portal_url(customer)
            price = self.request("prices/" + self.settings.stripe_price)
            if (price.get("livemode") is not False or price.get("active") is not True or price["currency"] != "cad"
                    or price.get("unit_amount") != 1500 or price.get("recurring", {}).get("interval") != "month"
                    or price["recurring"].get("interval_count") != 1):
                raise BillingError("Configure an active CA$15 monthly Stripe test price.")
            checkout = self.request("checkout/sessions", {
                "mode": "subscription", "customer": customer, "client_reference_id": user_id,
                "line_items[0][price]": self.settings.stripe_price, "line_items[0][quantity]": "1",
                "success_url": self.settings.origin + "/?billing=processing",
                "cancel_url": self.settings.origin + "/", "payment_method_types[0]": "card",
            }, idempotency_key=f"pursuit-checkout-{user_id}-{account.stripe_checkout or 'first'}")
            account.stripe_checkout = checkout["id"]
            return checkout["url"]

    def portal_url(self, customer):
        return self.request("billing_portal/sessions", {
            "customer": customer, "return_url": self.settings.origin + "/",
        })["url"]

    def subscriptions(self, customer):
        return self.request("subscriptions", params={"customer": customer, "status": "all", "limit": 20})["data"]

    def paid_through(self, customer):
        paid_until = 0
        for subscription in self.subscriptions(customer):
            if subscription["status"] not in ("active", "past_due"):
                continue
            invoices = self.request("invoices", params={
                "customer": customer, "subscription": subscription["id"], "status": "paid", "limit": 10,
            })["data"]
            for invoice in invoices:
                if invoice.get("livemode") is not False or invoice["amount_paid"] < 1500:
                    continue
                charge_id = invoice.get("charge")
                if not isinstance(charge_id, str):
                    continue
                charge = self.request("charges/" + charge_id)
                if charge.get("refunded") or charge.get("amount_refunded") or charge.get("disputed"):
                    continue
                for line in invoice["lines"]["data"]:
                    if (line.get("price") or {}).get("id") == self.settings.stripe_price and not line.get("proration"):
                        paid_until = max(paid_until, line["period"]["end"])
                if paid_until > time():
                    break
        return paid_until

    def record(self, sessions, raw, signature):
        try:
            event = stripe.Webhook.construct_event(raw, signature, self.settings.stripe_webhook).to_dict()
        except (stripe.SignatureVerificationError, ValueError) as exc:
            raise BillingError("The Stripe webhook signature could not be verified.") from exc
        if event.get("livemode") is not False or event["type"] not in self.events:
            return
        item = event["data"]["object"]
        customer = item.get("customer")
        if event["type"].startswith("charge.dispute.") and not customer:
            charge_id = item.get("charge")
            if isinstance(charge_id, str):
                customer = self.request("charges/" + charge_id).get("customer")
        if not isinstance(customer, str):
            return
        with sessions.begin() as session:
            account = session.scalar(select(Account).where(Account.stripe_customer == customer).with_for_update())
            if account and session.get(StripeEvent, event["id"]) is None:
                account.paid_until = self.paid_through(customer)
                session.add(StripeEvent(id=event["id"]))
