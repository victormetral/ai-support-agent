"""Drafting: a reply in the customer's language, from retrieved sources only."""

import logging

from brain.llm import LLM
from brain.schemas import DraftResult, Order, Passage, Triage

log = logging.getLogger(__name__)


def write_draft(
    llm: LLM, message: str, triage: Triage, passages: list[Passage], order: Order | None
) -> DraftResult:
    """Ask the quality model for a draft; keep only sources that retrieval really returned."""
    try:
        result = llm.draft(message, triage, passages, order)
    except Exception:
        log.exception("drafting failed, no draft")
        return DraftResult(text=None, sources=[], confidence=0.0)
    known = {p.ref for p in passages}
    return result.model_copy(update={"sources": [s for s in result.sources if s in known]})
