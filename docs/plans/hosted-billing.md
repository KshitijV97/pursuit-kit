# Plan: paid hosting

> **Status: test mode built, launch undecided.** Status reviewed December 30, 2026. The [paid pilot](../deployment.md#paid-pilot) works with Stripe test keys only. The public and private services are free and have no checkout.

## Proposal

One plan at a test price of **CA$15 per month**. It covers a private workspace, resume reuse, evidence review, history and exports, on the website and in connected AI clients. The local app stays free. Approved resumes stay downloadable after a subscription ends.

## Who pays for the AI

| Where the draft is written | Who pays |
| --- | --- |
| Connected AI client | The user's own AI plan |
| Hosted website with the user's key (not built) | The user's provider account |
| Pursuit Kit's own key (not built) | Us. Only consider this with proven demand, a separate price and a cap. |

Direct ChatGPT plan sharing from a paid hosted app would need [OpenAI's approval](https://developers.openai.com/siwc/token-sharing-open-source).

## Estimated economics

Canadian dollars, before tax. These are assumptions, not results.

| Per customer each month | Amount |
| --- | ---: |
| Subscription | $15.00 |
| Stripe fees (2.9% + $0.30, plus 0.7% for Billing) | −$0.84 |
| Hosting, support and refunds allowance | −$2.00 |
| **Left over** | **$12.16 (81%)** |

At $100 of fixed monthly costs, nine customers would break even, not counting marketing or founder pay. Fees change for international cards and currency conversion. Check current [Stripe payment](https://stripe.com/en-ca/payments/pricing) and [Billing](https://stripe.com/en-ca/billing/subscriptions/pricing) prices, and compare a [merchant of record](https://www.paddle.com/pricing) before selling abroad.

## How access works

```mermaid
flowchart LR
    A[Sign in] --> B[Stripe Checkout]
    B --> C[Signed webhook<br/>confirms payment]
    C --> D[Paid access]
    D --> E[Website and<br/>connected clients]
```

- Access starts only after a verified Stripe event and a paid invoice. The checkout return page only shows progress.
- Repeated events never extend access twice.
- Paid access is needed to draft, edit and approve. Approved documents and data export stay available.
- Sell on the website only. OpenAI's [plugin rules](https://developers.openai.com/plugins/plugin-guidelines#5-commerce-and-monetization) limit sales inside plugins. Check other clients' rules before listing.

## Before a real launch

- [ ] Complete the whole payment cycle in test mode with two accounts
- [ ] Show the price and cancellation terms before checkout
- [ ] Confirm that cancelling keeps access until the paid period ends
- [ ] Confirm that an expired account can't start a draft on the website or in a client
- [ ] Measure refunds, support time, first approved resume and first renewal with a small group
- [ ] Decide on the price from those results
