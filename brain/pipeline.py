"""The full brain pipeline: triage -> guardrails -> retrieval -> drafting -> policy."""

from brain import guardrails, policy
from brain.drafting import write_draft
from brain.llm import LLM
from brain.retrieval import KnowledgeBase
from brain.schemas import ReplyRequest, ReplyResponse
from brain.triage import run_triage


def answer(request: ReplyRequest, llm: LLM, kb: KnowledgeBase, threshold: float) -> ReplyResponse:
    """Read the message and decide what n8n should do. Nothing is sent from here."""
    triage = run_triage(llm, request.message, request.history)

    # Rule-based checks on the new message and on earlier customer turns.
    customer_turns = [t.text for t in request.history if t.role == "customer"]
    passages = kb.search(request.message)
    signals = policy.Signals(
        triage=triage,
        injection=guardrails.detect_injection(request.message, *customer_turns),
        sensitive=guardrails.detect_sensitive(request.message),
        legal_threat=guardrails.detect_legal_threat(request.message),
        order_specific=policy.is_order_specific(triage.intent, request.message),
        has_order=request.order is not None,
        covered=kb.covers(request.message, passages),
        failed_attempts=request.failed_attempts,
    )

    # Hard rules first: refused or escalated messages never reach the drafting model.
    decision = policy.gate(signals)
    if decision is None:
        draft = write_draft(llm, request.message, triage, passages, request.order)
        invented = (
            guardrails.unsupported_numbers(draft.text, passages, request.order)
            if draft.text
            else []
        )
        decision = policy.finalize(signals, draft, invented, threshold)

    return ReplyResponse(
        intent=triage.intent,
        urgency=triage.urgency,
        sentiment=triage.sentiment,
        language=triage.language,
        action=decision.action,
        draft=decision.draft,
        confidence=decision.confidence,
        sources=decision.sources,
        reasons=decision.reasons,
    )
