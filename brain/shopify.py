"""Read-only order lookup in the Shopify Admin API (GraphQL).

The app gets its access token with the client credentials grant: no merchant session, a token
valid for 24 hours, cached and renewed before it expires. The app only has the read_orders
scope and, among protected customer data, only the email field (used for the identity check).

Live check, on a machine with a filled .env:  uv run --env-file .env python -m brain.shopify 1001
"""

import json
import re
import sys
import time
from collections.abc import Callable
from typing import Any, Protocol

import httpx

from brain.config import Settings
from brain.schemas import Order
from brain.text import fold

SHOP_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,62}$")
VERSION_RE = re.compile(r"^\d{4}-\d{2}$")
# "#1001", "order 1001", "order number: 1001", "commande n° 1001" (on accent-free lowercase text).
ORDER_NUMBER_RE = re.compile(
    r"#\s?(\d{3,10})\b|\b(?:order|commande)\s*(?:n°|no\.?|number|numero|num|#)?\s*:?\s*(\d{3,10})\b"
)
RENEW_MARGIN_S = 300  # ask for a new token 5 minutes before the old one expires
TIMEOUT_S = 10.0

ORDER_QUERY = """
query OrderByName($query: String!) {
  orders(first: 5, query: $query) {
    nodes {
      name
      email
      cancelledAt
      displayFinancialStatus
      displayFulfillmentStatus
      totalPriceSet { shopMoney { amount currencyCode } }
      lineItems(first: 20) { nodes { name quantity } }
      fulfillments(first: 5) { trackingInfo(first: 3) { number } }
    }
  }
}
"""

# Shopify's fulfillment status -> words a customer understands.
FULFILLMENT_WORDS = {
    "UNFULFILLED": "not shipped yet",
    "SCHEDULED": "not shipped yet",
    "IN_PROGRESS": "being prepared",
    "PENDING_FULFILLMENT": "being prepared",
    "OPEN": "being prepared",
    "ON_HOLD": "on hold",
    "PARTIALLY_FULFILLED": "partly shipped",
    "FULFILLED": "shipped",
    "RESTOCKED": "returned to stock",
}


class ShopifyError(Exception):
    """The lookup failed (network, credentials, scope, protected data). Never holds a secret."""


class OrderLookup(Protocol):
    """What the pipeline needs: find one order by its number, or None."""

    def find_order(self, number: str) -> Order | None: ...


def extract_order_number(message: str) -> str | None:
    """The first order number quoted in the message ("#1001" -> "1001"), or None."""
    match = ORDER_NUMBER_RE.search(fold(message))
    if match is None:
        return None
    return match.group(1) or match.group(2)


def to_order(node: dict[str, Any]) -> Order:
    """Keep only what a support reply needs from one GraphQL order node."""
    money = (node.get("totalPriceSet") or {}).get("shopMoney") or {}
    if node.get("cancelledAt"):
        status = "cancelled"
    else:
        raw = node.get("displayFulfillmentStatus") or "UNKNOWN"
        status = FULFILLMENT_WORDS.get(raw, raw.replace("_", " ").lower())
    tracking = [
        info["number"]
        for fulfillment in node.get("fulfillments") or []
        for info in fulfillment.get("trackingInfo") or []
        if info.get("number")
    ]
    items = [
        f"{line['name']} x{line['quantity']}"
        for line in (node.get("lineItems") or {}).get("nodes") or []
    ]
    return Order(
        id=node["name"],
        status=status,
        email=node.get("email"),
        total=money.get("amount"),
        currency=money.get("currencyCode"),
        tracking_number=tracking[0] if tracking else None,
        items=items,
    )


class ShopifyClient:
    """Admin API client with one job: read an order. It has no method that writes."""

    def __init__(
        self,
        shop: str,
        client_id: str,
        client_secret: str,
        api_version: str = "2026-10",
        http: httpx.Client | None = None,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        shop = shop.strip().lower().removesuffix(".myshopify.com")
        # The shop name builds the URL: a strict pattern keeps requests on myshopify.com.
        if not SHOP_RE.fullmatch(shop):
            raise ValueError("SHOPIFY_SHOP must be the store subdomain, e.g. my-store-abc123")
        if not VERSION_RE.fullmatch(api_version):
            raise ValueError("SHOPIFY_API_VERSION must look like 2026-10")
        if not client_id or not client_secret:
            raise ValueError("SHOPIFY_CLIENT_ID and SHOPIFY_CLIENT_SECRET are both required")
        self.base = f"https://{shop}.myshopify.com"
        self.api_version = api_version
        self._client_id = client_id
        self._client_secret = client_secret
        self._http = http or httpx.Client(timeout=TIMEOUT_S)
        self._clock = clock
        self._token: str | None = None
        self._expires_at = 0.0
        self.scopes: list[str] = []

    @classmethod
    def from_settings(cls, settings: Settings) -> ShopifyClient | None:
        """None when Shopify is not configured: the brain then works without order lookup."""
        if not settings.shopify_shop:
            return None
        return cls(
            settings.shopify_shop,
            settings.shopify_client_id,
            settings.shopify_client_secret,
            settings.shopify_api_version,
        )

    def _access_token(self) -> str:
        """Cached token; a new one is requested shortly before the old one expires."""
        if self._token and self._clock() < self._expires_at - RENEW_MARGIN_S:
            return self._token
        try:
            response = self._http.post(
                f"{self.base}/admin/oauth/access_token",
                data={
                    "grant_type": "client_credentials",
                    "client_id": self._client_id,
                    "client_secret": self._client_secret,
                },
            )
        except httpx.HTTPError as exc:
            raise ShopifyError(f"token request failed: {type(exc).__name__}") from None
        if response.status_code != 200:
            raise ShopifyError(f"token request refused: HTTP {response.status_code}")
        body = response.json()
        self._token = body["access_token"]
        self._expires_at = self._clock() + float(body.get("expires_in", 0))
        self.scopes = sorted(s for s in str(body.get("scope", "")).split(",") if s)
        return self._token

    def _graphql(self, query: str, variables: dict[str, Any]) -> dict[str, Any]:
        url = f"{self.base}/admin/api/{self.api_version}/graphql.json"
        try:
            response = self._http.post(
                url,
                json={"query": query, "variables": variables},
                headers={"X-Shopify-Access-Token": self._access_token()},
            )
        except httpx.HTTPError as exc:
            raise ShopifyError(f"GraphQL request failed: {type(exc).__name__}") from None
        if response.status_code != 200:
            raise ShopifyError(f"GraphQL request refused: HTTP {response.status_code}")
        body = response.json()
        if body.get("errors"):
            # Protected data that is not granted comes back as null plus an error: fail
            # closed, so an order is never used without the email needed to check identity.
            messages = "; ".join(str(e.get("message", e)) for e in body["errors"])
            raise ShopifyError(f"GraphQL errors: {messages}")
        return body.get("data") or {}

    def find_order(self, number: str) -> Order | None:
        """The order named "#<number>", or None. Read only."""
        if not number.isdigit():
            return None
        # Two spellings of the search, in case one is not matched; the search is fuzzy, so
        # only an exact name match is kept.
        for search in (f"name:{number}", f'name:"#{number}"'):
            data = self._graphql(ORDER_QUERY, {"query": search})
            nodes = (data.get("orders") or {}).get("nodes") or []
            exact = [n for n in nodes if n.get("name") == f"#{number}"]
            if exact:
                return to_order(exact[0])
        return None


def mask_email(email: str | None) -> str | None:
    """ "ayumu.hirano@example.com" -> "a***@example.com" (for printing)."""
    if not email or "@" not in email:
        return email
    local, domain = email.split("@", 1)
    return f"{local[:1]}***@{domain}"


def main(argv: list[str]) -> int:
    """Live check: token, scopes, and one order (email masked)."""
    if len(argv) != 1:
        print("usage: python -m brain.shopify ORDER_NUMBER   (e.g. 1001)")
        return 2
    client = ShopifyClient.from_settings(Settings.from_env())
    if client is None:
        print("SHOPIFY_SHOP is empty in .env")
        return 2
    try:
        order = client.find_order(argv[0].lstrip("#"))
    except ShopifyError as exc:
        print(f"error: {exc}")
        return 1
    print(f"token: ok, scopes: {', '.join(client.scopes) or 'none'}")
    if order is None:
        print(f"order #{argv[0].lstrip('#')}: not found")
        return 1
    shown = order.model_dump() | {"email": mask_email(order.email)}
    print(json.dumps(shown, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
