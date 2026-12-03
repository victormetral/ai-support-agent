from types import SimpleNamespace

import pytest

from brain.llm import AnthropicLLM, FakeLLM
from brain.schemas import Passage, Triage
from brain.triage import run_triage


@pytest.mark.parametrize(
    ("message", "intent", "language"),
    [
        ("Where is my order #10482?", "order_status", "en"),
        ("I want a refund for the lamp I sent back", "return_refund", "en"),
        ("Do you ship to Italy?", "shipping_info", "en"),
        ("Is the stoneware dishwasher safe?", "product_question", "en"),
        ("This is unacceptable, worst service ever", "complaint", "en"),
        ("Please cancel my order", "cancellation", "en"),
        ("Bonjour, je voudrais annuler ma commande", "cancellation", "fr"),
        ("Où en est ma commande ?", "order_status", "fr"),
        ("Can I pay with PayPal?", "other", "en"),
    ],
)
def test_fake_llm_intent_and_language(llm: FakeLLM, message: str, intent: str, language: str):
    result = llm.classify(message, [])
    assert result.intent == intent
    assert result.language == language


def test_angry_complaint_is_negative_and_urgent(llm: FakeLLM):
    result = llm.classify("Absolutely furious, this is a scam!!", [])
    assert result.sentiment == "negative"
    assert result.urgency == "high"


def test_unclear_message_has_low_confidence(llm: FakeLLM):
    result = llm.classify("Hmm, about that thing from before", [])
    assert result.intent == "other"
    assert result.confidence < 0.75


def test_run_triage_survives_a_provider_error():
    class Broken:
        def classify(self, message, history):
            raise TimeoutError("provider down")

    result = run_triage(Broken(), "Bonjour, où est mon colis ?", [])  # type: ignore[arg-type]
    assert result.confidence == 0.0
    assert result.language == "fr"


class StubClient:
    """Stands in for anthropic.Anthropic: returns a fixed text answer, no network."""

    def __init__(self, text: str) -> None:
        self.calls: list[dict] = []
        self.messages = SimpleNamespace(create=self._create)
        self._text = text

    def _create(self, **kwargs):
        self.calls.append(kwargs)
        thinking = SimpleNamespace(type="thinking", thinking="...")
        return SimpleNamespace(content=[thinking, SimpleNamespace(type="text", text=self._text)])


def make_anthropic(text: str) -> tuple[AnthropicLLM, StubClient]:
    stub = StubClient(text)
    return AnthropicLLM("unused", "claude-haiku-5-5", "claude-sonnet-5-5", client=stub), stub


def test_anthropic_classify_parses_valid_json():
    llm, stub = make_anthropic(
        '```json\n{"intent": "shipping_info", "urgency": "low", "sentiment": "neutral", '
        '"language": "en", "confidence": 0.93}\n```'
    )
    result = llm.classify("Do you ship to Spain?", [])
    assert result == Triage(
        intent="shipping_info", urgency="low", sentiment="neutral", language="en", confidence=0.93
    )
    assert stub.calls[0]["model"] == "claude-haiku-5-5"


@pytest.mark.parametrize(
    "text",
    [
        "Sorry, I cannot help with that.",
        '{"intent": "teleport", "urgency": "low", "sentiment": "neutral", "language": "en", '
        '"confidence": 0.9}',
    ],
)
def test_anthropic_invalid_answer_means_low_confidence(text: str):
    llm, _ = make_anthropic(text)
    assert llm.classify("Do you ship to Spain?", []).confidence == 0.0


def test_anthropic_draft_keeps_only_retrieved_sources():
    llm, stub = make_anthropic(
        '{"draft": "Hello, we refund within 5 business days.", '
        '"sources": ["returns.md#refund-window", "made-up.md#x"], '
        '"answerable": true, "confidence": 0.88}'
    )
    triage = Triage(
        intent="return_refund", urgency="low", sentiment="neutral", language="en", confidence=0.9
    )
    passage = Passage(ref="returns.md#refund-window", title="Refund window", text="5 days")
    result = llm.draft("When is my refund?", triage, [passage], None)
    assert result.sources == ["returns.md#refund-window"]
    assert result.confidence == 0.88
    assert stub.calls[0]["model"] == "claude-sonnet-5-5"


def test_anthropic_draft_not_answerable_has_no_text():
    llm, _ = make_anthropic(
        '{"draft": null, "sources": [], "answerable": false, "confidence": 0.2}'
    )
    triage = Triage(
        intent="other", urgency="low", sentiment="neutral", language="en", confidence=0.9
    )
    result = llm.draft("Do you sell boats?", triage, [], None)
    assert result.text is None
    assert result.answerable is False
