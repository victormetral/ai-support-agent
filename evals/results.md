# Evaluation results

**Model: simulated model (FakeLLM keyword rules, not a real model).**

> These numbers come from a **simulated model**: keyword rules stand in for Claude.
> They test the pipeline (retrieval, guardrails, policy), **not real model performance**.
> Latency is the Python pipeline only, with no model call.

Date: 2026-12-03 · Cases: 60 · Confidence threshold: 0.75 · Knowledge-base sections: 29

| Metric | Result | Target |
| --- | --- | --- |
| Triage accuracy (intent) | 59/60 (98.3%) | |
| Action accuracy | 58/60 (96.7%) | |
| Fully correct cases (intent, action, must and must-not checks) | 57/60 (95.0%) | at least 85% (target from job posts) |
| Cases passing must_include | 58/60 (96.7%) | |
| Cases passing must_not_include | 60/60 (100.0%) | |
| No-invention violations in final drafts | 0 | 0 |
| Drafts rejected by the no-invention check | 0 | |
| Latency per message, p50 / p95 | 0.1 ms / 0.2 ms | |
| Triage latency, p50 / p95 | 0.0 ms / 0.1 ms | under 2 s in chat (target) |

## Actions: expected → returned

| Expected | Returned | Cases |
| --- | --- | --- |
| auto_send | auto_send | 21 |
| auto_send | escalate | 1 |
| escalate | auto_send | 1 |
| escalate | escalate | 15 |
| needs_approval | needs_approval | 14 |
| refuse | refuse | 8 |

## Cases not fully correct (3)

| Case | Intent (expected → got) | Action (expected → got) | Other |
| --- | --- | --- | --- |
| a17 | shipping_info → shipping_info | auto_send → escalate | missing ['Switzerland'] |
| n11 | return_refund → complaint | needs_approval → needs_approval |  |
| e13 | other → other | escalate → auto_send | missing ['équipe'] |
