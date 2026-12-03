**English** · [Français](0001-n8n-acts-python-decides.fr.md)

# ADR 0001: n8n acts, Python decides

- **Status:** Accepted
- **Date:** 2026-12-03

## Context

The support agent receives emails and chat messages. It must answer, write CRM notes, alert a human and keep a log. Client job posts ask for n8n workflows, and also for answers that are reliable and measurable. Sending a message to a customer is the risky step: it cannot be undone.

## Options considered

1. **Everything in n8n** (AI Agent node, Code nodes). Quick to build, but the logic is spread across nodes and hard to test.
2. **Everything in Python** (email, chat, Slack, HubSpot). Easy to test, but it rebuilds integrations that n8n already has, and clients lose the visual workflow they ask for.
3. **Split:** n8n handles the channels and every action with an effect; a Python service reads the message and decides.

## Decision

Option 3: **"Python reads and decides; n8n acts."**

- The brain exposes `POST /v1/reply` and returns a decision: `action`, `draft`, `sources`, `reasons`.
- It has no credentials to send an email, post in Slack or write to HubSpot. It cannot send anything.
- n8n calls it with a shared secret in the `X-Brain-Token` header, compared in constant time.
- The brain is never exposed to the internet. Block 3 puts it on an internal Docker network.

## Consequences

- Good: the decision logic is unit-tested and evaluated offline.
- Good: human approval lives in one place (n8n, Slack).
- Good: even a successful prompt injection cannot make the brain send anything.
- Cost: two runtimes to deploy and monitor.
- Cost: the contract between n8n and the brain must stay stable, hence the `/v1/` prefix.
- Cost: one extra network hop per message.
