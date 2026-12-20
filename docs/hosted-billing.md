# Paid hosted Pursuit Kit

This proposal applies to the optional paid pilot. Private owner deployments skip Stripe and checkout.

Launch with one paid plan at a test price of **CA$15 per month**. The subscription covers a private career workspace, approved-resume reuse, evidence review, history, and Word and PDF exports. The same subscription works on the website and through supported AI clients. The local, self-hosted app and approved-document downloads remain available.

## Who pays for the model

| Workflow | What the Pursuit Kit subscription pays for | What pays for inference |
| --- | --- | --- |
| Draft in a connected AI client | Hosted workspace, evidence, validation, and exports | The client's own plan, credits, or configured API key |
| Generate from the Pursuit Kit website | The same hosted features | The user's provider key, if configured |
| Pursuit Kit pays for the model | Defer until the paid pilot shows demand | A separately priced, capped allowance if introduced |

A customer pays for Pursuit Kit's workflow even when their own AI client supplies the draft. Support one optional website provider initially. Keep BYOK opt-in and show the selected provider before running a request. A paid, remotely hosted app must use OpenAI's applicable approval path before offering direct ChatGPT plan sharing. [OpenAI plan-sharing eligibility](https://developers.openai.com/siwc/token-sharing-open-source)

## Pilot economics

Amounts are in Canadian dollars and exclude tax. Standard Canadian domestic cards cost CA$0.30 plus 2.9%. Stripe Billing adds 0.7% of billing volume. International payment methods, tax services, and currency conversion can change the result. [Stripe Payments pricing](https://stripe.com/en-ca/payments/pricing) · [Stripe Billing pricing](https://stripe.com/en-ca/billing/subscriptions/pricing)

| Per paid customer-month | Illustrative amount |
| --- | ---: |
| Subscription revenue | $15.00 |
| Stripe payment and subscription fees | $0.84 |
| Target allowance for variable hosting, support, and refunds | $2.00 |
| Contribution before fixed costs and acquisition | **$12.16 (81%)** |

At an illustrative $100 in monthly fixed costs, nine active paid customers cover the modeled monthly costs. That calculation excludes acquisition and founder compensation. Measure realized contribution, refunds, support time, first approved export, and first renewal with a paid cohort. Use observed retention and acquisition costs before committing to the price. For a broader international launch, compare the all-in cost of a merchant of record with operating sales-tax registration and remittance directly. [Paddle merchant-of-record pricing](https://www.paddle.com/pricing)

## Checkout and access

```mermaid
flowchart LR
    Site[Website sign-in] --> Workspace[One private account]
    Workspace --> Checkout[Website checkout]
    Checkout --> Confirmed[Payment confirmed by Stripe]
    Confirmed --> Access[Paid access]
    Client[Connected AI client] --> Link[Authorize existing workspace]
    Link --> Access
    Access --> Draft[Draft and review]
    Draft --> Exports[Approved PDF and Word]
```

- Use hosted Stripe Checkout for the single recurring plan and Stripe's customer portal for invoices, payment methods, and cancellation. Create sessions for a signed-in account using the server's configured price. Show the recurring amount and cancellation terms before purchase. [Checkout subscriptions](https://docs.stripe.com/payments/checkout/build-subscriptions) · [Customer portal](https://docs.stripe.com/customer-management)
- Grant or extend paid access only after a verified Stripe event and confirmation of the mapped customer's subscription and paid period. Record event IDs, reconcile provider state, and cover duplicate and out-of-order deliveries. Keep admission checks on the server. The browser's checkout return page displays activation status. [Subscription events](https://docs.stripe.com/billing/subscriptions/webhooks) · [Webhook delivery](https://docs.stripe.com/webhooks)
- Require paid access for new hosted runs, active editing, and approval. Scope the connector to the same workspace and check the same paid entitlement on each tool call. A connector token grants only its assigned access. Keep previously approved documents and account-data export accessible after expiration.
- Keep purchases on the Pursuit Kit website. A published ChatGPT or Codex plugin can link an existing paid account and report an entitlement limit. Keep subscription sales, upgrade offers, and checkout links out of that plugin. Review the other clients' publication rules before listing publicly. [OpenAI plugin commerce rules](https://developers.openai.com/plugins/plugin-guidelines#5-commerce-and-monetization)

## Smallest paid launch

1. Prove the website loop with one identity provider, isolated workspaces, one checkout plan, the payment lifecycle, and both resume formats. Use test mode before accepting real money.
2. Add one authenticated remote MCP server with tools for fetching a job's relevant evidence, submitting a cited draft, and opening the review page. Test with Claude or one preferred harness. The client drafts, and the website checks paid access, exposes evidence, and records approval.
3. Verify that two users cannot access each other's notes or documents, that payment replay cannot extend access twice, that cancellation preserves the paid period, and that an expired account cannot start a new draft through either interface.
4. Publish additional clients as their approval and availability allow. Measure customer demand and support burden before adding metered, Pursuit Kit-funded inference.

The [hosted pilot setup](run-hosted-pilot.md) covers the implementation, free-tier services, and test-mode configuration.
