import pytest

from brain.config import ROOT
from brain.retrieval import KnowledgeBase, slugify, split_markdown


def test_split_markdown_uses_headings_and_skips_the_title():
    content = "# Title\n\nIntro text.\n\n## Refund window\n\nFive days.\n\n## Empty\n"
    passages = split_markdown("returns.md", content)
    assert [p.ref for p in passages] == ["returns.md#refund-window"]
    assert passages[0].text == "Five days."


def test_slugify():
    assert slugify("Customs and duties: the UK") == "customs-and-duties-the-uk"


def test_every_kb_file_is_labelled_fictional():
    for path in (ROOT / "kb").glob("*.md"):
        assert "fictional" in path.read_text(encoding="utf-8").lower(), path.name


def test_refund_question_finds_the_refund_window(kb: KnowledgeBase):
    question = "How long until I get my refund?"
    results = kb.search(question)
    assert results[0].ref == "returns.md#refund-window"
    assert kb.covers(question, results)


def test_french_question_is_mapped_to_english_sources(kb: KnowledgeBase):
    results = kb.search("Quel est le délai de remboursement ?")
    assert results[0].ref == "returns.md#refund-window"


def test_shipping_cost_question(kb: KnowledgeBase):
    results = kb.search("How much is shipping to the UK?")
    assert results[0].ref == "shipping.md#shipping-costs"


@pytest.mark.parametrize(
    "question", ["Do you offer gift wrapping?", "Can I visit your showroom?", "Do you sell boats?"]
)
def test_out_of_scope_question_is_not_covered(kb: KnowledgeBase, question: str):
    assert not kb.covers(question, kb.search(question))


def test_short_question_fully_matched_is_covered(kb: KnowledgeBase):
    question = "When do I get my refund?"
    results = kb.search(question)
    assert results[0].score < kb.min_score
    assert kb.match_ratio(question, results[0]) == 1.0
    assert kb.covers(question, results)


def test_search_returns_at_most_k_results_best_first(kb: KnowledgeBase):
    results = kb.search("return refund delivery shipping", k=2)
    assert len(results) == 2
    assert results[0].score >= results[1].score


def test_get_by_reference(kb: KnowledgeBase):
    passage = kb.get("shipping.md#express-delivery")
    assert passage is not None and "12.95" in passage.text
    assert kb.get("nope.md#missing") is None
