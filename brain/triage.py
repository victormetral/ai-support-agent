"""Triage: intent, urgency, sentiment and language, from the fast model."""

import logging

from brain.llm import LLM, low_confidence_triage
from brain.schemas import Triage, Turn

log = logging.getLogger(__name__)


def run_triage(llm: LLM, message: str, history: list[Turn]) -> Triage:
    """Classify the message; any provider error becomes a zero-confidence result, not a crash."""
    try:
        return llm.classify(message, history)
    except Exception:
        log.exception("triage failed, falling back to low confidence")
        return low_confidence_triage(message)
