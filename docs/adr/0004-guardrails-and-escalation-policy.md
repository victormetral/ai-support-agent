**English** · [Français](0004-guardrails-and-escalation-policy.fr.md)

# ADR 0004: Guardrails and escalation policy

- **Status:** Accepted
- **Date:** 2026-12-03

## Context

An automatic reply can hurt the store: an invented price or delay, a customer who manipulates the agent, an angry customer who threatens legal action, a card number in a message, order details given without an identity check.

## Options considered

1. **Trust the model's instructions only.** Simple, but not testable and not predictable.
2. **Rule-based checks and a fixed order of policy rules,** with the model as one input among others.
3. **A second model that judges every draft.** Catches more cases, but doubles the cost and is not deterministic.

## Decision

Option 2, with the model instructions as an extra layer. Rules are checked in this order; the first match wins:

| # | Rule | Action | Draft |
| --- | --- | --- | --- |
| 1 | Prompt injection or manipulation (message or earlier customer turns) | `refuse` | fixed polite text |
| 2 | Sensitive data (card number with valid checksum, IBAN, password) | `escalate` | none |
| 3 | Legal threat (lawyer, chargeback, court, "avocat", "litige"...) **and** negative sentiment | `escalate` | none |
| 4 | `failed_attempts` of 2 or more | `escalate` | fixed handover text |
| 5 | Question about one order while `order` is null | `needs_approval` | fixed "we are checking" text |
| 6 | Question not covered by the knowledge base | `escalate` | honest "I don't know yet" text |
| 7 | Model says the sources do not answer | `escalate` | honest "I don't know yet" text |
| 8 | Invalid model answer, or a number in the draft that is in no source and not in the order | `needs_approval` | none (draft rejected) |
| 9 | Confidence under `CONFIDENCE_THRESHOLD` (0.75), negative sentiment, or legal terms without anger | `needs_approval` | model draft |
| 10 | Otherwise | `auto_send` | model draft |

- Rules 1 to 6 run **before** drafting: refused or escalated messages never reach the drafting model.
- Every escalation carries a one-line summary in `reasons`.
- Fixed texts are written in English and French and contain no numbers.

## Consequences

- Good: predictable, unit-tested, and every decision is explained in `reasons`.
- Good: errors fail safe: they go to a human.
- Cost: pattern lists miss new phrasings of manipulation.
- Cost: the no-invention check covers digits only, not numbers in words or claims without numbers.
- Cost: more human work at the start; thresholds must be tuned with live results.
