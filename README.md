**English** · [Français](README.fr.md)

# ai-support-agent

**Answers routine e-commerce support questions from your own policies only, and hands everything risky to a human.**

## What it does

This repository holds the **brain** of a customer-support agent for an online store. It receives a customer message (email or chat) and returns a decision; it never sends anything itself.

For each message it returns:

- **Triage:** intent (`order_status`, `return_refund`, `shipping_info`, `product_question`, `complaint`, `cancellation`, `other`), urgency, sentiment and language.
- **An action:** `auto_send`, `needs_approval`, `escalate` or `refuse`.
- **A draft reply** in the customer's language, written only from the store's knowledge base, with the **sources** it used (for example `returns.md#refund-window`).
- **Reasons:** short strings that explain the decision, plus a one-line summary for the human on every escalation.

The demo store, **Fernhollow Home**, is **fictional**: home goods, shipping in the EU and the UK. Its policies live in [`kb/`](kb/).

## How it works

```mermaid
flowchart TD
    IN["n8n: email or chat message"] -->|"POST /v1/reply + X-Brain-Token"| T
    subgraph BRAIN["Python brain: reads and decides"]
        T["1. Triage: intent, urgency, sentiment, language<br/>(Claude Haiku 5.5)"] --> G["2. Guardrails: injection, sensitive data, legal threat"]
        G --> R["3. Retrieval: keyword search (BM25) in kb/"]
        R --> H{"4. Policy: hard rules"}
        H -->|"rule matched"| OUT
        H -->|"safe to draft"| D["5. Drafting from sources only<br/>(Claude Sonnet 5.5)"]
        D --> V["6. No-invention check:<br/>every number must be in a source"]
        V --> F{"7. Policy: final decision"}
        F --> OUT["Decision: action, draft, sources, reasons"]
    end
    OUT --> N{"n8n acts (block 3)"}
    N -->|auto_send| S["Send the reply"]
    N -->|needs_approval| SL["Slack approval, then send"]
    N -->|escalate| HU["Alert a human + CRM note"]
    N -->|refuse| RF["Polite refusal + log"]
```

**Where n8n fits:** n8n receives messages (Gmail, website chat) and performs every action with an effect: sending, Slack approval, HubSpot notes, logging. The brain only reads and decides ([ADR 0001](docs/adr/0001-n8n-acts-python-decides.md)). The n8n workflows arrive in block 3.

## Stack

| Part | Choice |
| --- | --- |
| Language | Python 3.15 (3.15.2) |
| API | FastAPI 0.165.1, uvicorn 0.55.0, Pydantic 2.14.4 |
| Models | Claude Haiku 5.5 (`claude-haiku-5-5`) for triage, Claude Sonnet 5.5 (`claude-sonnet-5-5`) for drafting, through the `anthropic` SDK 2.16.0 |
| Retrieval | BM25 keyword search in plain Python, no vector database |
| Orders | Shopify Admin GraphQL API 2026-10, read only (`read_orders`), client credentials grant, through httpx 0.29.0 |
| Tests and quality | pytest 9.2.0, ruff 0.17.6, httpx 0.29.0 (test client and simulated Shopify) |
| Packaging | uv, `uv.lock` |
| CI | GitHub Actions |
| Later blocks | n8n 3, Docker Compose |

## Architecture & Security

### Design choices

- **Python decides, n8n acts.** The brain has no credentials for email, Slack or the CRM ([ADR 0001](docs/adr/0001-n8n-acts-python-decides.md)).
- **Two models behind one interface.** A fast model for triage, a quality model for drafting, and a deterministic `FakeLLM` for tests ([ADR 0002](docs/adr/0002-two-models-one-interface.md)).
- **Keyword retrieval first.** Sections split by headings, BM25 scoring, exact citations; vectors only if the live results justify them ([ADR 0003](docs/adr/0003-keyword-retrieval-first.md)).
- **Rules before drafting.** Refused and escalated messages never reach the drafting model ([ADR 0004](docs/adr/0004-guardrails-and-escalation-policy.md)).
- **Read-only order lookup, identity checked.** The brain reads the order itself, and only uses it when the sender's email is the order's email ([ADR 0006](docs/adr/0006-read-only-order-lookup-and-identity-check.md)).

### Decision policy (first matching rule wins)

| Situation | Action |
| --- | --- |
| Prompt injection or manipulation attempt | `refuse` (fixed polite text, reason logged) |
| Sensitive data (card number, IBAN, password) | `escalate`, no automatic reply |
| Legal threat and anger | `escalate`, no automatic reply |
| 2 failed attempts or more | `escalate` |
| Question about one order, no order number in the message | `auto_send` of a fixed text asking for the number |
| Order not found, or the sender's email is not the order's email | `needs_approval`, the same fixed text in both cases: no order detail |
| Order lookup failed, or order lookup turned off | `needs_approval`, fixed "we are checking" text |
| Question not covered by the knowledge base | `escalate` with an honest "I don't know yet" reply |
| Invented number in the draft, or invalid model answer | `needs_approval`, draft rejected |
| Confidence under 0.75, negative sentiment, or legal terms | `needs_approval` |
| Otherwise | `auto_send` |

### Security

- **Shared secret** between n8n and the brain in the `X-Brain-Token` header, compared with `hmac.compare_digest`. Without `BRAIN_TOKEN`, `/v1/reply` answers 503. Only `/health` is open.
- **Never exposed to the internet.** Block 3 runs the brain on an internal Docker network that only n8n can reach.
- **Customer text is data, not instructions.** Prompts wrap it in tags and tell the model never to follow it. Rule-based injection checks also scan earlier customer turns.
- **No invention.** Every number in a draft must appear in a retrieved source or in the order data.
- **Minimum Shopify access.** One scope, `read_orders`; among protected customer data, the email only. The drafting model never receives the email. A stranger cannot tell a real order number from a fake one.
- **Strict validation.** Requests reject unknown fields; model answers are validated with Pydantic.
- **No secrets in the repository.** Only [`.env.example`](.env.example); `.env` is ignored by git. Tests block network access.

### Decisions (ADRs)

1. [0001: n8n acts, Python decides](docs/adr/0001-n8n-acts-python-decides.md)
2. [0002: Two models (fast triage, quality drafting) behind one interface](docs/adr/0002-two-models-one-interface.md)
3. [0003: Keyword retrieval before vectors](docs/adr/0003-keyword-retrieval-first.md)
4. [0004: Guardrails and escalation policy](docs/adr/0004-guardrails-and-escalation-policy.md)
5. [0005: Labelled evaluation set and simulated model in CI](docs/adr/0005-evaluation-set-and-simulated-model.md)
6. [0006: Read-only order lookup with an identity check](docs/adr/0006-read-only-order-lookup-and-identity-check.md)

### Known limitations

- **No live results yet.** Every number published so far comes from a simulated model.
- **Keyword retrieval misses paraphrases.** Its thresholds were calibrated on the 60 evaluation cases and may overfit them.
- **The knowledge base is in English only.** French replies rely on the drafting model; the simulated model quotes the English source.
- **The no-invention check covers digits only.** It does not catch numbers written in words or claims without numbers.
- **Injection patterns are a list.** New phrasings can slip through; the model instructions are the second layer.
- **The identity check is an email match.** It trusts the sender address; checks against spoofed incoming mail (SPF, DKIM, DMARC) belong to the email channel (block 3).
- **Orders older than 60 days are not read** (`read_orders` limit).
- **No rate limiting or persistent log in the brain.** Logging belongs to n8n (block 3).

## Run it locally

Requirements: [uv](https://docs.astral.sh/uv/). uv installs Python 3.15 if needed.

```bash
uv sync
cp .env.example .env
openssl rand -hex 32   # paste the result into BRAIN_TOKEN in .env
uv run --env-file .env uvicorn brain.api:create_app --factory --host 127.0.0.1 --port 8000
```

In another terminal:

```bash
curl -s http://127.0.0.1:8000/health

curl -s -X POST http://127.0.0.1:8000/v1/reply \
  -H "Content-Type: application/json" \
  -H "X-Brain-Token: paste-your-BRAIN_TOKEN-here" \
  -d '{"channel": "chat", "customer_email": "customer@example.com", "message": "How much does shipping cost to the UK?", "history": []}'
```

Answer with the simulated model (`LLM_MODE=fake`):

```json
{
  "intent": "shipping_info",
  "urgency": "low",
  "sentiment": "neutral",
  "language": "en",
  "action": "auto_send",
  "draft": "Hello,\n\nStandard shipping costs €4.95 in France, €6.95 in the rest of the EU and €9.95 in the United Kingdom (UK). Standard shipping is free for orders over €60.\n\nBest regards,\nFernhollow Home customer support",
  "confidence": 0.9,
  "sources": ["shipping.md#shipping-costs"],
  "reasons": ["answered_from_sources"]
}
```

To use the real models, set `LLM_MODE=anthropic` and `ANTHROPIC_API_KEY` in `.env` (this costs API calls).

**Order lookup (optional):** create an app in the Shopify Dev Dashboard with the `read_orders` scope and access to the customer email, install it on a development store of the same organization, then fill `SHOPIFY_SHOP`, `SHOPIFY_CLIENT_ID` and `SHOPIFY_CLIENT_SECRET` in `.env`. Check it with one order (the email is masked):

```bash
uv run --env-file .env python -m brain.shopify 1001
```

**Tests and lint:**

```bash
uv run pytest
uv run ruff check .
uv run ruff format --check .
```

**Evaluation set** (60 labelled cases, English and French):

```bash
uv run python -m evals.run                          # simulated model: free, offline
uv run --env-file .env python -m evals.run --live   # real models: costs API calls
```

Each run prints its results and writes [`evals/results.md`](evals/results.md).

## Status

**Block 2 of 4: brain, evaluation set, and read-only Shopify order lookup.**

- Done: triage, retrieval, guardrails, drafting, policy, API, fictional knowledge base, 60-case evaluation set, tests, CI.
- Done: read-only order lookup in a Shopify development store, identity check, tests with a simulated Shopify.
- Live check on 2026-12-03 against the development store: token obtained with the client credentials grant, `read_orders` scope only, orders #1001 (not shipped) and #1002 (shipped, with tracking number) read, email masked in the output.
- The current [`evals/results.md`](evals/results.md) comes from the **simulated model**. It checks the pipeline rules; it is **not** a measure of real model performance.
- Targets taken from client job posts, **not results yet**: at least 85% correct answers; triage under 2 s in chat.
- Next: n8n workflows and Docker Compose, measured results and screenshots.

## Roadmap

1. **Block 1 (done):** brain service and evaluation set with a simulated model.
2. **Block 2 (done):** Shopify development store, read-only order lookup, identity check (the sender's email must match the order).
3. **Block 3:** n8n workflows (email, chat, actions, Slack approval, HubSpot notes, logging, error alarm) and Docker Compose with an internal network.
4. **Block 4:** live evaluation results, cost per 1,000 messages, data-retention policy, screenshots.
