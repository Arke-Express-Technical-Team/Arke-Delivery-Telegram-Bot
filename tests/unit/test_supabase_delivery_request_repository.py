"""Tests for the Supabase-backed delivery request repository."""
from decimal import Decimal
from typing import Any

import pytest

from models.delivery import DeliveryRequest, Location, LocationCategory, PricingResult
from repositories.delivery_request_repository import SupabaseDeliveryRequestRepository
from services.contracts import DeliveryRequestSaveError


@pytest.fixture
def sample_request() -> DeliveryRequest:
    return DeliveryRequest(
        pickup=Location("chapel", "Chapel", LocationCategory.OTHER),
        dropoff=Location("deborah", "Deborah", LocationCategory.FEMALE_HALL),
        price=PricingResult(Decimal("700.00"), "NGN"),
        customer_telegram_id=123456789,
        customer_telegram_username="sample_customer",
    )


class FakeResponse:
    def __init__(self, status: int, payload: Any) -> None:
        self.status = status
        self.payload = payload

    async def __aenter__(self) -> "FakeResponse":
        return self

    async def __aexit__(self, *args: object) -> None:
        return None

    async def json(self) -> Any:
        return self.payload


class FakeSession:
    def __init__(self, response: FakeResponse) -> None:
        self.response = response
        self.request: dict[str, Any] = {}

    async def __aenter__(self) -> "FakeSession":
        return self

    async def __aexit__(self, *args: object) -> None:
        return None

    def post(self, url: str, *, json: dict[str, Any], headers: dict[str, str]) -> FakeResponse:
        self.request = {"url": url, "json": json, "headers": headers}
        return self.response


@pytest.mark.asyncio
async def test_create_posts_customer_route_and_decimal_amount(monkeypatch, sample_request):
    session = FakeSession(FakeResponse(201, [{"id": "5d4f4f6e-4b9f-4f68-a62f-54f4e6a5b0e1"}]))
    monkeypatch.setattr(
        "repositories.delivery_request_repository.aiohttp.ClientSession",
        lambda **kwargs: session,
    )
    repository = SupabaseDeliveryRequestRepository(
        "http://127.0.0.1:54321", "local-service-role-secret"
    )

    request_id = await repository.create(sample_request)

    assert request_id == "5d4f4f6e-4b9f-4f68-a62f-54f4e6a5b0e1"
    assert session.request["url"] == "http://127.0.0.1:54321/rest/v1/delivery_requests"
    assert session.request["json"] == {
        "customer_telegram_id": 123456789,
        "customer_telegram_username": "sample_customer",
        "pickup_location_id": "chapel",
        "pickup_location_name": "Chapel",
        "dropoff_location_id": "deborah",
        "dropoff_location_name": "Deborah",
        "amount": "700.00",
        "currency": "NGN",
    }
    assert session.request["headers"]["Prefer"] == "return=representation"
    assert session.request["headers"]["Authorization"] == "Bearer local-service-role-secret"


@pytest.mark.asyncio
async def test_create_raises_when_supabase_rejects_insert(monkeypatch, sample_request):
    session = FakeSession(FakeResponse(500, {"message": "database unavailable"}))
    monkeypatch.setattr(
        "repositories.delivery_request_repository.aiohttp.ClientSession",
        lambda **kwargs: session,
    )
    repository = SupabaseDeliveryRequestRepository("http://localhost:54321", "secret")

    with pytest.raises(DeliveryRequestSaveError, match="HTTP 500"):
        await repository.create(sample_request)


@pytest.mark.asyncio
async def test_create_raises_when_response_has_no_id(monkeypatch, sample_request):
    session = FakeSession(FakeResponse(201, []))
    monkeypatch.setattr(
        "repositories.delivery_request_repository.aiohttp.ClientSession",
        lambda **kwargs: session,
    )
    repository = SupabaseDeliveryRequestRepository("http://localhost:54321", "secret")

    with pytest.raises(DeliveryRequestSaveError, match="identifier"):
        await repository.create(sample_request)
