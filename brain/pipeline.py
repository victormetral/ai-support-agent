"""The brain pipeline: triage, order lookup, guardrails, retrieval, drafting, policy."""

import logging

from brain import guardrails, policy
from brain.drafting import write_draft
from brain.llm import LLM
from brain.retrieval import KnowledgeBase
from brain.schemas import Order, ReplyRequest, ReplyResponse
from brain.shopify import OrderLookup, ShopifyError, extract_order_number
from brain.triage import run_triage

log = logging.getLogger(__name__)


def resolve_order(
    request: ReplyRequest, order_specific: bool, orders: OrderLookup | None
) -> tuple[Order | None, policy.OrderIssue | None]:
    """The order this message may use, after the identity check, or the reason there is none."""
    order = request.order
    if order is None and order_specific and orders is not None:
        number = extract_order_number(request.message)
        if number is None:
            return None, "number_needed"
        try:
            order = orders.find_order(number)
        except ShopifyError as exc:
            log.warning("order lookup failed: %s", exc)
            return None, "lookup_failed"
        if order is None:
            return None, "not_found"
    # Every order, looked up here or sent by n8n, must belong to the sender.
    if order is not None and not guardrails.same_customer(order, request.customer_email):
        return None, "identity_mismatch"
    return order, None


def answer(
    request: ReplyRequest,
    llm: LLM,
    kb: KnowledgeBase,
    threshold: float,
    orders: OrderLookup | None = None,
) -> ReplyResponse:
    """Read the message and decide what n8n should do. Nothing is sent from here."""
    triage = run_triage(llm, request.message, request.history)
    order_specific = policy.is_order_specific(triage.intent, request.message)
    order, order_issue = resolve_order(request, order_specific, orders)
    # Identity is checked: the drafting model does not need the email (data minimisation).
    order_for_draft = order.model_copy(update={"email": None}) if order else None

    # Rule-based checks on the new message and on earlier customer turns.
    customer_turns = [t.text for t in request.history if t.role == "customer"]
    passages = kb.search(request.message)
    signals = policy.Signals(
        triage=triage,
        injection=guardrails.detect_injection(request.message, *customer_turns),
        sensitive=guardrails.detect_sensitive(request.message),
        legal_threat=guardrails.detect_legal_threat(request.message),
        order_specific=order_specific,
        has_order=order is not None,
        order_issue=order_issue,
        covered=kb.covers(request.message, passages),
        failed_attempts=request.failed_attempts,
    )

    # Hard rules first: refused or escalated messages never reach the drafting model.
    decision = policy.gate(signals)
    if decision is None:
        draft = write_draft(llm, request.message, triage, passages, order_for_draft)
        invented = (
            guardrails.unsupported_numbers(draft.text, passages, order_for_draft)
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
