**English** · [Français](0006-read-only-order-lookup-and-identity-check.fr.md)

# ADR 0006: Read-only order lookup with an identity check

- **Status:** Accepted
- **Date:** 2026-12-03
- **Refines:** rule 5 of [ADR 0004](0004-guardrails-and-escalation-policy.md)

## Context

"Where is my order?" is one of the most common support questions. Answering it needs the order, but the order holds personal data. Anyone can write to a support inbox and quote an order number they found or guessed.

Since 1 January 2026, Shopify no longer lets anyone create new legacy custom apps (the ones made in the store admin): new apps are created in the Dev Dashboard. An app installed on a store of the same organization gets an Admin API token with the client credentials grant (no merchant session, valid 24 hours).

## Options considered

1. **n8n reads the order and sends it to the brain.** n8n then holds a Shopify credential and every workflow must repeat the identity check.
2. **The brain reads the order itself, read only, and checks identity in one place.**
3. **Ask the customer to log in to their account.** Strongest check, but impossible in email and too heavy for chat.

## Decision

Option 2.

- **One scope:** `read_orders`. The client has no method that writes.
- **Minimum personal data:** among protected customer data, only the **email** is requested, because the identity check needs it. No name, address or phone.
- **Identity check:** the sender's email must equal the order's email (case-insensitive). An order without an email never matches. Orders sent by n8n are checked too.
- **The drafting model never sees the email:** it is removed once identity is checked.
- **Same reply for "not found" and "not yours":** a stranger cannot tell a real order number from a fake one. The internal reason differs (`order_not_found`, `order_identity_mismatch`) and a human checks.
- **No number in the message:** a fixed text asks for it (`auto_send`, it reveals nothing).
- **Fail closed:** any Shopify error (network, refused token, protected data not granted) sends the message to a human (`order_lookup_failed`).
- **Exact match:** the search is fuzzy, so only the order named exactly `#<number>` is used.
- **Token cache:** one token request per 24 hours, renewed 5 minutes before expiry.
- **Strict shop name:** `SHOPIFY_SHOP` must be a plain subdomain, so requests can only go to `*.myshopify.com`.

## Consequences

- Good: one place to audit; n8n holds no Shopify credential.
- Good: no order data reaches a sender who does not own the order.
- Good: the model receives only what a reply needs.
- Cost: a customer who writes from another address gets no automatic answer, by design.
- Cost: `read_orders` covers the last 60 days of orders; older orders need `read_all_orders`.
- Limit: email matching does not prove the sender controls the mailbox if the email channel itself is spoofed; SPF, DKIM and DMARC checks on incoming mail belong to the email channel (block 3).

## Sources

- [Shopify changelog, Legacy custom apps can't be created after January 1, 2026](https://changelog.shopify.com/posts/legacy-custom-apps-can-t-be-created-after-january-1-2026)
- [Shopify, Authenticate an app for stores in your organization](https://shopify.dev/docs/apps/build/dev-dashboard/get-api-access-tokens)
- [Shopify, Protected customer data](https://shopify.dev/apps/store/data-protection/protected-customer-data)
- [Shopify, orders query (Admin GraphQL API 2026-10)](https://shopify.dev/docs/api/admin-graphql/2026-10/queries/orders)
