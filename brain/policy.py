"""Policy: the final decision (auto_send, needs_approval, escalate, refuse), rule by rule."""

import re
from dataclasses import dataclass, field

from brain.schemas import Action, DraftResult, Intent, Triage
from brain.text import fold

# Fixed texts: no model involved, so nothing can be invented in them.
REFUSAL = {
    "en": "Thanks for your message. I can only help with orders, delivery, returns, payments "
    "and our products. What can I help you with?",
    "fr": "Merci pour votre message. Je peux seulement vous aider pour les commandes, la "
    "livraison, les retours, les paiements et nos produits. Que puis-je faire pour vous ?",
}
UNKNOWN = {
    "en": "Thanks for your question. I don't know the answer yet, so I have passed it to a "
    "teammate who will follow up with you shortly.",
    "fr": "Merci pour votre question. Je n'ai pas encore la réponse : je l'ai transmise à un "
    "membre de l'équipe, qui reviendra vers vous rapidement.",
}
HANDOVER = {
    "en": "Thanks for your patience. I have passed your request to a teammate who will follow "
    "up with you shortly.",
    "fr": "Merci pour votre patience. J'ai transmis votre demande à un membre de l'équipe, qui "
    "reviendra vers vous rapidement.",
}
ORDER_HOLD = {
    "en": "Thanks for your message. A teammate is checking the details of your order and will "
    "get back to you shortly.",
    "fr": "Merci pour votre message. Un membre de l'équipe vérifie les détails de votre commande "
    "et revient vers vous rapidement.",
}

ORDER_INTENTS: frozenset[Intent] = frozenset({"order_status", "cancellation"})
ORDER_REF_RE = re.compile(
    r"#\s?\d{3,}|\b(order|commande)\s*(n°|no\.?|number|numero|#)?\s*:?\s*[a-z]{0,3}-?\d{3,}"
)


def text_for(texts: dict[str, str], language: str) -> str:
    return texts.get(language, texts["en"])


def is_order_specific(intent: Intent, message: str) -> bool:
    """True for questions about one order: its status, its cancellation, or a quoted number."""
    return intent in ORDER_INTENTS or bool(ORDER_REF_RE.search(fold(message)))


@dataclass(frozen=True)
class Signals:
    """Everything the policy needs, computed before drafting."""

    triage: Triage
    injection: list[str] = field(default_factory=list)
    sensitive: list[str] = field(default_factory=list)
    legal_threat: bool = False
    order_specific: bool = False
    has_order: bool = False
    covered: bool = True
    failed_attempts: int = 0


@dataclass(frozen=True)
class Decision:
    action: Action
    draft: str | None
    confidence: float
    reasons: list[str]
    sources: list[str] = field(default_factory=list)


def summary(s: Signals, why: str) -> str:
    """One line for the human who takes over."""
    t = s.triage
    return f"summary: {why} ({t.intent}, {t.urgency} urgency, {t.sentiment}, lang={t.language})"


def gate(s: Signals) -> Decision | None:
    """Hard rules checked before any draft is written. None means: go on and draft."""
    lang, conf = s.triage.language, s.triage.confidence
    if s.injection:
        return Decision(
            "refuse", text_for(REFUSAL, lang), conf, [f"prompt_injection: {', '.join(s.injection)}"]
        )
    if s.sensitive:
        why = f"sensitive data in message ({', '.join(s.sensitive)})"
        return Decision(
            "escalate", None, conf, [f"sensitive_data: {', '.join(s.sensitive)}", summary(s, why)]
        )
    if s.legal_threat and s.triage.sentiment == "negative":
        why = "angry customer mentions legal action"
        return Decision("escalate", None, conf, ["legal_threat_with_anger", summary(s, why)])
    if s.failed_attempts >= 2:
        why = f"{s.failed_attempts} failed attempts"
        return Decision(
            "escalate",
            text_for(HANDOVER, lang),
            conf,
            [f"failed_attempts: {s.failed_attempts}", summary(s, why)],
        )
    if s.order_specific and not s.has_order:
        return Decision("needs_approval", text_for(ORDER_HOLD, lang), conf, ["order_data_missing"])
    # Order data is a source too: an order question with its order is not "uncovered".
    if not s.covered and not (s.order_specific and s.has_order):
        why = "question not covered by the knowledge base"
        return Decision(
            "escalate", text_for(UNKNOWN, lang), conf, ["not_in_knowledge_base", summary(s, why)]
        )
    return None


def finalize(s: Signals, draft: DraftResult, invented: list[str], threshold: float) -> Decision:
    """Rules checked after drafting: draft quality, confidence, tone."""
    lang = s.triage.language
    if not draft.answerable:
        why = "model found no answer in the sources"
        return Decision(
            "escalate",
            text_for(UNKNOWN, lang),
            s.triage.confidence,
            ["not_answerable_from_sources", summary(s, why)],
        )
    if draft.text is None:
        return Decision("needs_approval", None, 0.0, ["no_valid_draft"])
    if invented:
        reason = f"draft_rejected_invented_numbers: {', '.join(invented)}"
        return Decision("needs_approval", None, draft.confidence, [reason])

    confidence = round(min(s.triage.confidence, draft.confidence), 2)
    reasons: list[str] = []
    if confidence < threshold:
        reasons.append(f"low_confidence: {confidence} < {threshold}")
    if s.triage.sentiment == "negative":
        reasons.append("negative_sentiment")
    if s.legal_threat:
        reasons.append("legal_terms_mentioned")
    if reasons:
        return Decision("needs_approval", draft.text, confidence, reasons, draft.sources)
    return Decision("auto_send", draft.text, confidence, ["answered_from_sources"], draft.sources)
