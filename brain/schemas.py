"""Data shapes shared by the API and the modules (validated with Pydantic)."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

Channel = Literal["email", "chat"]
Role = Literal["customer", "agent"]
Intent = Literal[
    "order_status",
    "return_refund",
    "shipping_info",
    "product_question",
    "complaint",
    "cancellation",
    "other",
]
Urgency = Literal["low", "medium", "high"]
Sentiment = Literal["negative", "neutral", "positive"]
Action = Literal["auto_send", "needs_approval", "escalate", "refuse"]


class Turn(BaseModel):
    """One earlier message of the conversation."""

    model_config = ConfigDict(extra="forbid")

    role: Role
    text: str = Field(max_length=5000)


class Order(BaseModel):
    """Order data looked up by n8n (filled from block 2; always null in block 1)."""

    model_config = ConfigDict(extra="allow")

    id: str
    status: str
    email: str | None = None
    total: str | None = None
    currency: str | None = None
    tracking_number: str | None = None
    items: list[str] = Field(default_factory=list)


class ReplyRequest(BaseModel):
    """Body of POST /v1/reply."""

    model_config = ConfigDict(extra="forbid")

    channel: Channel
    customer_email: str = Field(pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$", max_length=254)
    message: str = Field(min_length=1, max_length=5000)
    history: list[Turn] = Field(default_factory=list, max_length=50)
    order: Order | None = None
    failed_attempts: int = Field(default=0, ge=0)


class Triage(BaseModel):
    """What the fast model says about the message."""

    intent: Intent
    urgency: Urgency
    sentiment: Sentiment
    language: str = Field(pattern=r"^[a-z]{2}$")
    confidence: float = Field(ge=0, le=1)


class Passage(BaseModel):
    """One section of a knowledge-base file, found by retrieval."""

    ref: str  # e.g. "returns.md#refund-window"
    title: str
    text: str
    score: float = 0.0


class DraftResult(BaseModel):
    """What the quality model wrote, with the sources it used."""

    text: str | None
    sources: list[str] = Field(default_factory=list)
    confidence: float = Field(ge=0, le=1)
    answerable: bool = True  # False when the model says the sources do not answer


class ReplyResponse(BaseModel):
    """Decision returned to n8n. The brain never sends anything itself."""

    intent: Intent
    urgency: Urgency
    sentiment: Sentiment
    language: str
    action: Action
    draft: str | None
    confidence: float = Field(ge=0, le=1)
    sources: list[str]
    reasons: list[str]
