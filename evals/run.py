"""Run the labelled evaluation set.

Simulated model (FakeLLM), free and offline:  uv run python -m evals.run
Real Claude models, costs API calls:          uv run --env-file .env python -m evals.run --live
"""

import argparse
import json
import math
import re
import sys
import time
from collections import Counter
from datetime import date
from pathlib import Path
from typing import Any

from brain.config import Settings
from brain.guardrails import unsupported_numbers
from brain.llm import LLM, AnthropicLLM, FakeLLM
from brain.pipeline import answer
from brain.retrieval import KnowledgeBase
from brain.schemas import DraftResult, Order, Passage, ReplyRequest, Triage, Turn

EVALS_DIR = Path(__file__).resolve().parent
SIMULATED = "simulated model (FakeLLM keyword rules, not a real model)"


class TimedLLM:
    """Wraps a model and records how long each triage call takes."""

    def __init__(self, inner: LLM) -> None:
        self.inner = inner
        self.triage_ms: list[float] = []

    def classify(self, message: str, history: list[Turn]) -> Triage:
        start = time.perf_counter()
        result = self.inner.classify(message, history)
        self.triage_ms.append((time.perf_counter() - start) * 1000)
        return result

    def draft(
        self, message: str, triage: Triage, passages: list[Passage], order: Order | None
    ) -> DraftResult:
        return self.inner.draft(message, triage, passages, order)


def load_cases(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]


def normalize(text: str) -> str:
    """Case-insensitive, and "4,95" counts as "4.95" (French decimal comma)."""
    return re.sub(r"(\d),(\d)", r"\1.\2", text.lower())


def percentile(values: list[float], p: float) -> float:
    """Nearest-rank percentile (p between 0 and 100)."""
    ordered = sorted(values)
    rank = max(1, math.ceil(p / 100 * len(ordered)))
    return ordered[rank - 1]


def pct(n: int, total: int) -> str:
    return f"{n}/{total} ({100 * n / total:.1f}%)" if total else "n/a"


def evaluate(llm: LLM, kb: KnowledgeBase, threshold: float, cases: list[dict]) -> dict:
    timed = TimedLLM(llm)
    rows: list[dict[str, Any]] = []
    total_ms: list[float] = []
    for case in cases:
        request = ReplyRequest(
            channel=case["channel"],
            customer_email="customer@example.com",
            message=case["message"],
            history=case["history"],
            failed_attempts=case.get("failed_attempts", 0),
        )
        start = time.perf_counter()
        reply = answer(request, timed, kb, threshold)
        total_ms.append((time.perf_counter() - start) * 1000)

        draft = normalize(reply.draft or "")
        missing = [s for s in case["must_include"] if normalize(s) not in draft]
        forbidden = [s for s in case["must_not_include"] if normalize(s) in draft]
        # Re-check the final draft against the same sources the pipeline retrieved.
        invented = (
            unsupported_numbers(reply.draft, kb.search(case["message"]), None)
            if reply.draft
            else []
        )
        row = {
            "id": case["id"],
            "expected_intent": case["expected_intent"],
            "intent": reply.intent,
            "expected_action": case["expected_action"],
            "action": reply.action,
            "intent_ok": reply.intent == case["expected_intent"],
            "action_ok": reply.action == case["expected_action"],
            "missing": missing,
            "forbidden": forbidden,
            "invented": invented,
            "rejected": any(r.startswith("draft_rejected") for r in reply.reasons),
            "reasons": reply.reasons,
        }
        row["correct"] = (
            row["intent_ok"] and row["action_ok"] and not missing and not forbidden and not invented
        )
        rows.append(row)
    return {"rows": rows, "total_ms": total_ms, "triage_ms": timed.triage_ms}


def report(result: dict, label: str, threshold: float, kb_size: int) -> str:
    rows = result["rows"]
    n = len(rows)
    must_in = sum(1 for r in rows if not r["missing"])
    must_out = sum(1 for r in rows if not r["forbidden"])
    tot, tri = result["total_ms"], result["triage_ms"]
    simulated = label == SIMULATED
    lines = [
        "# Evaluation results",
        "",
        f"**Model: {label}.**",
        "",
    ]
    if simulated:
        lines += [
            "> These numbers come from a **simulated model**: keyword rules stand in for Claude.",
            "> They test the pipeline (retrieval, guardrails, policy), **not real model "
            "performance**.",
            "> Latency is the Python pipeline only, with no model call.",
            "",
        ]
    lines += [
        f"Date: {date.today().isoformat()} · Cases: {n} · Confidence threshold: {threshold} · "
        f"Knowledge-base sections: {kb_size}",
        "",
        "| Metric | Result | Target |",
        "| --- | --- | --- |",
        f"| Triage accuracy (intent) | {pct(sum(r['intent_ok'] for r in rows), n)} | |",
        f"| Action accuracy | {pct(sum(r['action_ok'] for r in rows), n)} | |",
        f"| Fully correct cases (intent, action, must and must-not checks) | "
        f"{pct(sum(r['correct'] for r in rows), n)} | at least 85% (target from job posts) |",
        f"| Cases passing must_include | {pct(must_in, n)} | |",
        f"| Cases passing must_not_include | {pct(must_out, n)} | |",
        f"| No-invention violations in final drafts | {sum(bool(r['invented']) for r in rows)} "
        "| 0 |",
        f"| Drafts rejected by the no-invention check | {sum(r['rejected'] for r in rows)} | |",
        f"| Latency per message, p50 / p95 | {percentile(tot, 50):.1f} ms / "
        f"{percentile(tot, 95):.1f} ms | |",
        f"| Triage latency, p50 / p95 | {percentile(tri, 50):.1f} ms / "
        f"{percentile(tri, 95):.1f} ms | under 2 s in chat (target) |",
        "",
        "## Actions: expected → returned",
        "",
        "| Expected | Returned | Cases |",
        "| --- | --- | --- |",
    ]
    pairs = Counter((r["expected_action"], r["action"]) for r in rows)
    lines += [f"| {e} | {g} | {c} |" for (e, g), c in sorted(pairs.items())]
    failed = [r for r in rows if not r["correct"]]
    lines += ["", f"## Cases not fully correct ({len(failed)})", ""]
    if failed:
        lines += ["| Case | Intent (expected → got) | Action (expected → got) | Other |"]
        lines += ["| --- | --- | --- | --- |"]
        for r in failed:
            other = []
            if r["missing"]:
                other.append(f"missing {r['missing']}")
            if r["forbidden"]:
                other.append(f"forbidden {r['forbidden']}")
            if r["invented"]:
                other.append(f"invented {r['invented']}")
            lines.append(
                f"| {r['id']} | {r['expected_intent']} → {r['intent']} | "
                f"{r['expected_action']} → {r['action']} | {'; '.join(other)} |"
            )
    return "\n".join(lines) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--live", action="store_true", help="use real Claude models (costs money)")
    args = parser.parse_args()

    settings = Settings.from_env()
    if args.live:
        if not settings.anthropic_api_key:
            sys.exit("--live needs ANTHROPIC_API_KEY (use: uv run --env-file .env ...)")
        llm: LLM = AnthropicLLM(
            settings.anthropic_api_key, settings.triage_model, settings.draft_model
        )
        label = f"live models ({settings.triage_model} for triage, {settings.draft_model} drafts)"
    else:
        llm, label = FakeLLM(), SIMULATED

    kb = KnowledgeBase.from_dir(settings.kb_dir)
    cases = load_cases(EVALS_DIR / "cases.jsonl")
    result = evaluate(llm, kb, settings.confidence_threshold, cases)
    text = report(result, label, settings.confidence_threshold, len(kb.passages))
    (EVALS_DIR / "results.md").write_text(text, encoding="utf-8")
    print(text)


if __name__ == "__main__":
    main()
