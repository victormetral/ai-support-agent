**English** · [Français](0002-two-models-one-interface.fr.md)

# ADR 0002: Two models (fast triage, quality drafting) behind one interface

- **Status:** Accepted
- **Date:** 2026-12-03

## Context

Triage runs on every message and must be fast (target: under 2 s in chat) and cheap. Drafting needs quality and must stick to the sources; it runs on fewer messages, because refused and escalated messages never reach it. Tests and CI must never call a paid API.

## Options considered

1. **One quality model for everything.** Simple, but slow and expensive for a classification task.
2. **One fast model for everything.** Cheap, but weaker replies.
3. **A fast model for triage and a quality model for drafting, behind one small interface,** with an offline fake for tests.

## Decision

Option 3.

- Triage: **Claude Haiku 5.5** (`claude-haiku-5-5`), effort `low`. Anthropic describes it as its fastest current model, for classification and routing.
- Drafting: **Claude Sonnet 5.5** (`claude-sonnet-5-5`), effort `medium`.
- Model IDs come from the environment (`TRIAGE_MODEL`, `DRAFT_MODEL`): changing a model needs no code change.
- `brain/llm.py` defines an `LLM` protocol (`typing.Protocol`) with two methods: `classify` and `draft`.
- `AnthropicLLM` uses the official `anthropic` SDK (Messages API). It asks for strict JSON and validates it with Pydantic. An invalid answer becomes confidence 0, so a human takes over.
- `FakeLLM` follows deterministic keyword rules. It is the default (`LLM_MODE=fake`) and is used by tests, CI and the default evaluation run.

## Consequences

- Good: cost and latency follow the work. Price per million input tokens: from $0.10 for Haiku 5.5, $2 for Sonnet 5.5 ([Anthropic models overview](https://platform.claude.com/docs/en/models/overview), checked 2026-12-03).
- Good: the whole pipeline runs offline and for free.
- Cost: two prompts to maintain.
- Cost: `FakeLLM` is not a model. Its scores say nothing about real model quality (see [ADR 0005](0005-evaluation-set-and-simulated-model.md)).
