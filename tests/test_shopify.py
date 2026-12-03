"""Order lookup and identity check. Shopify is simulated with httpx.MockTransport (no network)."""

import json

import httpx
import pytest

from brain.config import Settings
from brain.guardrails import same_customer
from brain.llm import FakeLLM
from brain.pipeline import answer
from brain.retrieval import KnowledgeBase
from brain.schemas import Order, ReplyRequest
from brain.shopify import ShopifyClient, ShopifyError, extract_order_number, mask_email

THRESHOLD = 0.75
SHOP = "fernhollow-home-test"

ORDER_1001 = {
    "name": "#1001",
    "email": "ayumu.hirano@example.com",
    "cancelledAt": None,
    "displayFinancialStatus": "PAID",
    "displayFulfillmentStatus": "UNFULFILLED",
    "totalPriceSet": {"shopMoney": {"amount": "89.0", "currencyCode": "EUR"}},
    "lineItems": {"nodes": [{"name": "Linen duvet cover, sage", "quantity": 1}]},
    "fulfillments": [],
}
ORDER_1002 = ORDER_1001 | {
    "name": "#1002",
    "email": "karine.ruby@example.com",
    "displayFulfillmentStatus": "FULFILLED",
    "fulfillments": [{"trackingInfo": [{"number": "FH1002TEST"}]}],
}


class FakeShopify:
    """Answers the two Shopify endpoints the client uses, and records the calls."""

    def __init__(self, nodes: list[dict] | None = None, errors: list[dict] | None = None):
        self.nodes = nodes if nodes is not None else [ORDER_1001, ORDER_1002]
        self.errors = errors
        self.token_calls = 0
        self.queries: list[str] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        assert request.url.host == f"{SHOP}.myshopify.com"
        if request.url.path == "/admin/oauth/access_token":
            self.token_calls += 1
            form = dict(httpx.QueryParams(request.content.decode()))
            if form.get("client_secret") != "secret":
                return httpx.Response(400, json={"error": "invalid_client"})
            assert form["grant_type"] == "client_credentials"
            return httpx.Response(
                200, json={"access_token": "tok", "scope": "read_orders", "expires_in": 86399}
            )
        assert request.url.path == "/admin/api/2026-10/graphql.json"
        assert request.headers["X-Shopify-Access-Token"] == "tok"
        payload = json.loads(request.content)
        self.queries.append(payload["variables"]["query"])
        number = payload["variables"]["query"].removeprefix("name:").strip('"#')
        found = [n for n in self.nodes if n["name"].lstrip("#").startswith(number)]
        body: dict = {"data": {"orders": {"nodes": found}}}
        if self.errors:
            body["errors"] = self.errors
        return httpx.Response(200, json=body)


class Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


def make_client(fake: FakeShopify, secret: str = "secret", clock: Clock | None = None):
    http = httpx.Client(transport=httpx.MockTransport(fake))
    return ShopifyClient(SHOP, "client-id", secret, "2026-10", http=http, clock=clock or Clock())


def request(message: str, email: str = "ayumu.hirano@example.com") -> ReplyRequest:
    return ReplyRequest(channel="email", customer_email=email, message=message)


# --- reading an order ---


@pytest.mark.parametrize(
    ("message", "number"),
    [
        ("Where is my order #1001?", "1001"),
        ("where is order 1002 please", "1002"),
        ("Order number: 1001", "1001"),
        ("Où en est ma commande n° 1002 ?", "1002"),
        ("Hello, where is my parcel?", None),
        ("I live at 12 High Street", None),
    ],
)
def test_extract_order_number(message: str, number: str | None):
    assert extract_order_number(message) == number


def test_find_order_maps_the_fields_a_reply_needs():
    order = make_client(FakeShopify()).find_order("1002")
    assert order == Order(
        id="#1002",
        status="shipped",
        email="karine.ruby@example.com",
        total="89.0",
        currency="EUR",
        tracking_number="FH1002TEST",
        items=["Linen duvet cover, sage x1"],
    )


def test_find_order_keeps_only_an_exact_name_match():
    fake = FakeShopify(nodes=[ORDER_1001 | {"name": "#10010"}])
    assert make_client(fake).find_order("1001") is None


def test_find_order_tries_the_second_spelling():
    class FirstSpellingFails(FakeShopify):
        def __call__(self, request):
            if b'"name:1001"' in request.content:
                return httpx.Response(200, json={"data": {"orders": {"nodes": []}}})
            return super().__call__(request)

    fake = FirstSpellingFails()
    assert make_client(fake).find_order("1001").id == "#1001"
    assert fake.queries == ['name:"#1001"']


def test_cancelled_order_says_cancelled():
    fake = FakeShopify(nodes=[ORDER_1001 | {"cancelledAt": "2026-12-03T18:00:00Z"}])
    assert make_client(fake).find_order("1001").status == "cancelled"


def test_token_is_cached_then_renewed_before_it_expires():
    fake, clock = FakeShopify(), Clock()
    client = make_client(fake, clock=clock)
    client.find_order("1001")
    client.find_order("1002")
    assert fake.token_calls == 1
    clock.now += 86399 - 200  # inside the 5-minute renewal margin
    client.find_order("1001")
    assert fake.token_calls == 2


def test_refused_credentials_raise_without_leaking_the_secret():
    with pytest.raises(ShopifyError) as error:
        make_client(FakeShopify(), secret="wrong").find_order("1001")
    assert "HTTP 400" in str(error.value)
    assert "wrong" not in str(error.value)


def test_graphql_errors_fail_closed():
    errors = [{"message": "This app is not approved to use the email field."}]
    with pytest.raises(ShopifyError, match="not approved"):
        make_client(FakeShopify(errors=errors)).find_order("1001")


@pytest.mark.parametrize("shop", ["evil.com/x", "a.b", "", "-start", "x" * 70])
def test_shop_name_must_be_a_plain_subdomain(shop: str):
    with pytest.raises(ValueError):
        ShopifyClient(shop, "id", "secret")


def test_shop_accepts_the_full_myshopify_domain():
    client = ShopifyClient("Fernhollow-Home-Test.myshopify.com", "id", "secret")
    assert client.base == f"https://{SHOP}.myshopify.com"


def test_lookup_is_off_without_a_shop():
    assert ShopifyClient.from_settings(Settings()) is None


def test_mask_email():
    assert mask_email("ayumu.hirano@example.com") == "a***@example.com"


# --- identity check ---


@pytest.mark.parametrize(
    ("order_email", "sender", "expected"),
    [
        ("ayumu.hirano@example.com", "ayumu.hirano@example.com", True),
        ("Ayumu.Hirano@Example.com", " ayumu.hirano@example.com ", True),
        ("ayumu.hirano@example.com", "karine.ruby@example.com", False),
        (None, "ayumu.hirano@example.com", False),
    ],
)
def test_same_customer(order_email: str | None, sender: str, expected: bool):
    order = Order(id="#1001", status="shipped", email=order_email)
    assert same_customer(order, sender) is expected


# --- the full pipeline with a lookup ---


def test_owner_gets_the_order_status(kb: KnowledgeBase):
    reply = answer(
        request("Where is my order #1002?", "karine.ruby@example.com"),
        FakeLLM(),
        kb,
        THRESHOLD,
        make_client(FakeShopify()),
    )
    assert reply.action == "auto_send"
    assert "shipped" in reply.draft
    assert "FH1002TEST" in reply.draft


def test_stranger_learns_nothing_about_the_order(kb: KnowledgeBase):
    reply = answer(
        request("Where is my order #1002?", "someone.else@example.com"),
        FakeLLM(),
        kb,
        THRESHOLD,
        make_client(FakeShopify()),
    )
    assert reply.action == "needs_approval"
    assert reply.reasons == ["order_identity_mismatch"]
    assert "FH1002TEST" not in reply.draft and "shipped" not in reply.draft


def test_unknown_order_gets_the_same_reply_as_a_stranger(kb: KnowledgeBase):
    lookup = make_client(FakeShopify())
    stranger = answer(
        request("Where is my order #1002?", "x@example.com"), FakeLLM(), kb, 0.75, lookup
    )
    unknown = answer(
        request("Where is my order #9999?", "x@example.com"), FakeLLM(), kb, 0.75, lookup
    )
    assert unknown.reasons == ["order_not_found"]
    assert unknown.draft == stranger.draft  # no way to tell a real number from a fake one


def test_no_number_asks_for_it_without_a_lookup(kb: KnowledgeBase):
    fake = FakeShopify()
    reply = answer(request("Where is my order?"), FakeLLM(), kb, THRESHOLD, make_client(fake))
    assert reply.action == "auto_send"
    assert reply.reasons == ["order_number_needed"]
    assert "order number" in reply.draft
    assert fake.queries == []


def test_shopify_failure_goes_to_a_human(kb: KnowledgeBase):
    errors = [{"message": "Throttled"}]
    reply = answer(
        request("Where is my order #1001?"),
        FakeLLM(),
        kb,
        THRESHOLD,
        make_client(FakeShopify(errors=errors)),
    )
    assert reply.action == "needs_approval"
    assert reply.reasons == ["order_lookup_failed"]


def test_order_sent_by_n8n_is_checked_too(kb: KnowledgeBase):
    order = Order(id="#1002", status="shipped", email="karine.ruby@example.com")
    message = request("Where is my order #1002?", "someone.else@example.com")
    reply = answer(message.model_copy(update={"order": order}), FakeLLM(), kb, THRESHOLD)
    assert reply.reasons == ["order_identity_mismatch"]


def test_drafting_model_never_sees_the_email(kb: KnowledgeBase):
    seen = []

    class Spy(FakeLLM):
        def draft(self, message, triage, passages, order):
            seen.append(order)
            return super().draft(message, triage, passages, order)

    answer(request("Where is my order #1001?"), Spy(), kb, THRESHOLD, make_client(FakeShopify()))
    assert seen and seen[0].email is None
