**English** · [Français](0005-evaluation-set-and-simulated-model.fr.md)

# ADR 0005: Labelled evaluation set and simulated model in CI

- **Status:** Accepted
- **Date:** 2026-12-03

## Context

Client job posts ask for measured quality: at least 85% correct answers, triage under 2 s in chat. Calling a paid API on every push is too expensive, and results must never mislead a reader.

## Options considered

1. **Unit tests only.** Free, but no global measure of quality.
2. **Live evaluation on every push.** Real numbers, but costs money and needs a secret in CI.
3. **A labelled evaluation set,** run with a simulated model by default and with real models on demand; offline unit tests in CI.

## Decision

Option 3.

- `evals/cases.jsonl`: 60 labelled cases in English and French, covering every intent and every action. Each case has an expected intent, an expected action, phrases the draft must include and phrases it must not include.
- `uv run python -m evals.run` uses `FakeLLM`; `--live` uses the real models and costs API calls.
- Measures: triage accuracy, action accuracy, no-invention violations, must and must-not checks, latency p50 and p95.
- Results from `FakeLLM` are labelled **"simulated model"** everywhere. They are never presented as real model performance.
- CI runs ruff and pytest with `FakeLLM`. Tests block network access.

## Consequences

- Good: free, deterministic CI, and a guard against regressions in the rules.
- Good: the live run measures the real models on the same cases.
- Cost: simulated scores say nothing about the quality of real models.
- Cost: 60 cases is small, and some thresholds were calibrated on them. Held-out cases (anonymised real messages) should be added later.
