"""Settings read from environment variables (put them in a local .env, never committed)."""

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

ROOT = Path(__file__).resolve().parent.parent


@dataclass(frozen=True)
class Settings:
    anthropic_api_key: str = ""
    brain_token: str = ""
    triage_model: str = "claude-haiku-5-5"
    draft_model: str = "claude-sonnet-5-5"
    confidence_threshold: float = 0.75
    llm_mode: Literal["fake", "anthropic"] = "fake"
    kb_dir: Path = ROOT / "kb"
    # Shopify order lookup (read only). Empty shop = lookup turned off.
    shopify_shop: str = ""
    shopify_client_id: str = ""
    shopify_client_secret: str = ""
    shopify_api_version: str = "2026-10"

    @classmethod
    def from_env(cls) -> Settings:
        mode = os.environ.get("LLM_MODE", "fake").strip().lower()
        if mode not in ("fake", "anthropic"):
            raise ValueError(f"LLM_MODE must be 'fake' or 'anthropic', got {mode!r}")
        threshold = float(os.environ.get("CONFIDENCE_THRESHOLD", "0.75"))
        if not 0 <= threshold <= 1:
            raise ValueError("CONFIDENCE_THRESHOLD must be between 0 and 1")
        return cls(
            anthropic_api_key=os.environ.get("ANTHROPIC_API_KEY", ""),
            brain_token=os.environ.get("BRAIN_TOKEN", ""),
            triage_model=os.environ.get("TRIAGE_MODEL") or cls.triage_model,
            draft_model=os.environ.get("DRAFT_MODEL") or cls.draft_model,
            confidence_threshold=threshold,
            llm_mode=mode,  # type: ignore[arg-type]
            shopify_shop=os.environ.get("SHOPIFY_SHOP", "").strip(),
            shopify_client_id=os.environ.get("SHOPIFY_CLIENT_ID", "").strip(),
            shopify_client_secret=os.environ.get("SHOPIFY_CLIENT_SECRET", "").strip(),
            shopify_api_version=os.environ.get("SHOPIFY_API_VERSION") or cls.shopify_api_version,
        )
