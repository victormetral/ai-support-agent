"""HTTP API called by n8n. Run with: uvicorn brain.api:create_app --factory"""

import hmac
from typing import Annotated

from fastapi import Depends, FastAPI, Header, HTTPException, status

from brain import __version__
from brain.config import Settings
from brain.llm import LLM, AnthropicLLM, FakeLLM
from brain.pipeline import answer
from brain.retrieval import KnowledgeBase
from brain.schemas import ReplyRequest, ReplyResponse
from brain.shopify import OrderLookup, ShopifyClient


def build_llm(settings: Settings) -> LLM:
    """Pick the model implementation from LLM_MODE (fake by default: no network, no cost)."""
    if settings.llm_mode == "anthropic":
        if not settings.anthropic_api_key:
            raise RuntimeError("LLM_MODE=anthropic needs ANTHROPIC_API_KEY")
        return AnthropicLLM(settings.anthropic_api_key, settings.triage_model, settings.draft_model)
    return FakeLLM()


def create_app(
    settings: Settings | None = None,
    llm: LLM | None = None,
    orders: OrderLookup | None = None,
) -> FastAPI:
    settings = settings or Settings.from_env()
    model = llm or build_llm(settings)
    kb = KnowledgeBase.from_dir(settings.kb_dir)
    # Order lookup is optional: without SHOPIFY_SHOP, order questions go to a human.
    order_lookup = orders or ShopifyClient.from_settings(settings)
    # No public schema or docs pages: only /health is reachable without the token.
    app = FastAPI(
        title="ai-support-agent brain",
        version=__version__,
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )

    def require_token(
        token: Annotated[str | None, Header(alias="X-Brain-Token")] = None,
    ) -> None:
        """Shared secret between n8n and the brain, compared in constant time."""
        if not settings.brain_token:
            raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "BRAIN_TOKEN is not set")
        if token is None or not hmac.compare_digest(token.encode(), settings.brain_token.encode()):
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, "invalid or missing token")

    @app.get("/health")
    def health() -> dict[str, str]:
        lookup = "on" if order_lookup is not None else "off"
        return {"status": "ok", "llm_mode": settings.llm_mode, "order_lookup": lookup}

    @app.post("/v1/reply", dependencies=[Depends(require_token)])
    def reply(request: ReplyRequest) -> ReplyResponse:
        return answer(request, model, kb, settings.confidence_threshold, order_lookup)

    return app
