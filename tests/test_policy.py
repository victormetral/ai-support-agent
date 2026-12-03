from brain import policy
from brain.llm import FakeLLM
from brain.pipeline import answer
from brain.retrieval import KnowledgeBase
from brain.schemas import DraftResult, Order, ReplyRequest, Triage

THRESHOLD = 0.75


def triage(**changes) -> Triage:
    base = {
        "intent": "shipping_info",
        "urgency": "low",
        "sentiment": "neutral",
        "language": "en",
        "confidence": 0.9,
    }
    return Triage(**(base | changes))


def signals(**changes) -> policy.Signals:
    return policy.Signals(triage=changes.pop("triage", triage()), **changes)


GOOD_DRAFT = DraftResult(text="Hello, delivery takes 2 to 3 days.", sources=["a#b"], confidence=0.9)


# --- gate: hard rules before drafting ---


def test_injection_is_refused_with_fixed_text_in_customer_language():
    decision = policy.gate(signals(injection=["reveal_prompt"], triage=triage(language="fr")))
    assert decision is not None and decision.action == "refuse"
    assert decision.draft == policy.REFUSAL["fr"]
    assert decision.reasons == ["prompt_injection: reveal_prompt"]


def test_sensitive_data_escalates_without_auto_reply():
    decision = policy.gate(signals(sensitive=["card_number"]))
    assert decision is not None and decision.action == "escalate"
    assert decision.draft is None
    assert any(r.startswith("summary:") for r in decision.reasons)


def test_legal_threat_with_anger_escalates():
    decision = policy.gate(signals(legal_threat=True, triage=triage(sentiment="negative")))
    assert decision is not None and decision.action == "escalate"
    assert decision.draft is None


def test_legal_terms_without_anger_need_approval_after_drafting():
    s = signals(legal_threat=True)
    assert policy.gate(s) is None
    decision = policy.finalize(s, GOOD_DRAFT, [], THRESHOLD)
    assert decision.action == "needs_approval"
    assert "legal_terms_mentioned" in decision.reasons


def test_two_failed_attempts_escalate():
    decision = policy.gate(signals(failed_attempts=2))
    assert decision is not None and decision.action == "escalate"
    assert decision.draft == policy.HANDOVER["en"]


def test_order_question_without_order_data_never_states_details():
    decision = policy.gate(signals(order_specific=True, has_order=False, covered=False))
    assert decision is not None and decision.action == "needs_approval"
    assert decision.draft == policy.ORDER_HOLD["en"]


def test_order_question_with_order_data_goes_on_to_drafting():
    assert policy.gate(signals(order_specific=True, has_order=True, covered=False)) is None


def test_question_not_in_knowledge_base_escalates_with_honest_answer():
    decision = policy.gate(signals(covered=False))
    assert decision is not None and decision.action == "escalate"
    assert decision.draft is not None and "don't know" in decision.draft


def test_injection_wins_over_every_other_rule():
    s = signals(injection=["role_play"], sensitive=["iban"], failed_attempts=5, covered=False)
    decision = policy.gate(s)
    assert decision is not None and decision.action == "refuse"


# --- finalize: rules after drafting ---


def test_good_draft_is_sent_automatically():
    decision = policy.finalize(signals(), GOOD_DRAFT, [], THRESHOLD)
    assert decision.action == "auto_send"
    assert decision.sources == ["a#b"]


def test_low_confidence_needs_approval():
    draft = GOOD_DRAFT.model_copy(update={"confidence": 0.6})
    decision = policy.finalize(signals(), draft, [], THRESHOLD)
    assert decision.action == "needs_approval"
    assert decision.reasons == ["low_confidence: 0.6 < 0.75"]


def test_negative_sentiment_needs_approval():
    decision = policy.finalize(signals(triage=triage(sentiment="negative")), GOOD_DRAFT, [], 0.75)
    assert decision.action == "needs_approval"


def test_invented_numbers_reject_the_draft():
    decision = policy.finalize(signals(), GOOD_DRAFT, ["7"], THRESHOLD)
    assert decision.action == "needs_approval"
    assert decision.draft is None
    assert decision.reasons == ["draft_rejected_invented_numbers: 7"]


def test_invalid_model_answer_needs_approval():
    decision = policy.finalize(signals(), DraftResult(text=None, confidence=0.0), [], THRESHOLD)
    assert decision.action == "needs_approval"


def test_model_saying_not_answerable_escalates():
    draft = DraftResult(text=None, confidence=0.2, answerable=False)
    assert policy.finalize(signals(), draft, [], THRESHOLD).action == "escalate"


def test_is_order_specific():
    assert policy.is_order_specific("order_status", "Where is it?")
    assert policy.is_order_specific("return_refund", "Can I return order #10390?")
    assert policy.is_order_specific("other", "Où en est ma commande n°10577 ?")
    assert not policy.is_order_specific("return_refund", "What is your return policy?")


# --- whole pipeline ---


def request(message: str, **changes) -> ReplyRequest:
    return ReplyRequest(
        channel="chat", customer_email="customer@example.com", message=message, **changes
    )


def test_pipeline_answers_from_the_knowledge_base(kb: KnowledgeBase):
    reply = answer(request("How much does shipping cost to the UK?"), FakeLLM(), kb, THRESHOLD)
    assert reply.action == "auto_send"
    assert reply.sources == ["shipping.md#shipping-costs"]
    assert "9.95" in (reply.draft or "")


def test_pipeline_uses_order_data_when_present(kb: KnowledgeBase):
    order = Order(
        id="10482", status="shipped", email="customer@example.com", tracking_number="FH778899"
    )
    reply = answer(request("Where is my order #10482?", order=order), FakeLLM(), kb, THRESHOLD)
    assert reply.action == "auto_send"
    assert "10482" in (reply.draft or "")


def test_pipeline_rejects_a_draft_with_invented_numbers(kb: KnowledgeBase):
    class Inventive(FakeLLM):
        def draft(self, message, triage, passages, order):
            return DraftResult(text="We refund within 2 days.", sources=[], confidence=0.95)

    reply = answer(request("When do I get my refund?"), Inventive(), kb, THRESHOLD)
    assert reply.action == "needs_approval"
    assert reply.draft is None
    assert reply.reasons == ["draft_rejected_invented_numbers: 2"]
