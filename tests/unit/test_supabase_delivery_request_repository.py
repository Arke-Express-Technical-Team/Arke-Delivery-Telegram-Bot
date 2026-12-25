"""Tests for the Supabase-backed delivery request repository.

All HTTP requests are intercepted with a fake session; no Supabase account,
production URL, or service-role credential is required.
"""
from decimal import Decimal
from typing import Any

import pytest

from models.delivery import (
    DeliveryRequest,
    DeliveryRequestStatus,
    Location,
    LocationCategory,
    PricingResult,
)
from repositories.delivery_request_repository import SupabaseDeliveryRequestRepository
from services.contracts import (
    DeliveryRequestRetrievalError,
    DeliveryRequestSaveError,
    DeliveryRequestStatusUpdateError,
)


@pytest.fixture
def sample_request() -> DeliveryRequest:
    return DeliveryRequest(
        pickup=Location("chapel", "Chapel", LocationCategory.OTHER),
        dropoff=Location("deborah", "Deborah", LocationCategory.FEMALE_HALL),
        price=PricingResult(Decimal("700.00"), "NGN"),
        customer_telegram_id=123456789,
        customer_telegram_username="sample_customer",
    )


def response_record(status: str = "pending_payment") -> dict[str, Any]:
    return {
        "id": "5d4f4f6e-4b9f-4f68-a62f-54f4e6a5b0e1",
        "reference_code": "ARK-AB12",
        "customer_telegram_id": 123456789,
        "customer_telegram_username": "sample_customer",
        "pickup_location_id": "chapel",
        "pickup_location_name": "Chapel",
        "pickup_location_category": "other",
        "dropoff_location_id": "deborah",
        "dropoff_location_name": "Deborah",
        "dropoff_location_category": "female_hall",
        "amount": "700.00",
        "currency": "NGN",
        "status": status,
    }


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
        self.request_data: dict[str, Any] = {}

    async def __aenter__(self) -> "FakeSession":
        return self

    async def __aexit__(self, *args: object) -> None:
        return None

    def request(
        self,
        method: str,
        url: str,
        *,
        params: dict[str, str] | None,
        json: dict[str, Any] | None,
        headers: dict[str, str],
    ) -> FakeResponse:
        self.request_data = {
            "method": method,
            "url": url,
            "params": params,
            "json": json,
            "headers": headers,
        }
        return self.response


def fake_repository(monkeypatch, session: FakeSession) -> SupabaseDeliveryRequestRepository:
    monkeypatch.setattr(
        "repositories.delivery_request_repository.aiohttp.ClientSession",
        lambda **kwargs: session,
    )
    return SupabaseDeliveryRequestRepository(
        "http://127.0.0.1:65431",
        "local-service-role-secret",
    )


@pytest.mark.asyncio
async def test_create_posts_customer_location_category_and_decimal_amount(
    monkeypatch,
    sample_request,
):
    session = FakeSession(FakeResponse(201, [{
        "id": response_record()["id"],
        "reference_code": response_record()["reference_code"],
    }]))
    repository = fake_repository(monkeypatch, session)

    saved_request = await repository.create(sample_request)

    assert saved_request.id == response_record()["id"]
    assert saved_request.reference_code == response_record()["reference_code"]
    assert session.request_data["method"] == "POST"
    assert session.request_data["url"] == (
        "http://127.0.0.1:65431/rest/v1/delivery_requests"
    )
    assert session.request_data["json"] == {
        "customer_telegram_id": 123456789,
        "customer_telegram_username": "sample_customer",
        "pickup_location_id": "chapel",
        "pickup_location_name": "Chapel",
        "pickup_location_category": "other",
        "dropoff_location_id": "deborah",
        "dropoff_location_name": "Deborah",
        "dropoff_location_category": "female_hall",
        "amount": "700.00",
        "currency": "NGN",
        "status": "pending_payment",
    }
    assert session.request_data["headers"]["Prefer"] == "return=representation"
    assert session.request_data["headers"]["Authorization"] == (
        "Bearer local-service-role-secret"
    )


@pytest.mark.asyncio
async def test_create_requires_telegram_customer_id(monkeypatch):
    session = FakeSession(FakeResponse(201, [{
        "id": response_record()["id"],
        "reference_code": response_record()["reference_code"],
    }]))
    repository = fake_repository(monkeypatch, session)
    request = DeliveryRequest(
        pickup=Location("chapel", "Chapel"),
        dropoff=Location("deborah", "Deborah"),
        price=PricingResult(Decimal("700.00"), "NGN"),
    )

    with pytest.raises(DeliveryRequestSaveError, match="Telegram customer ID"):
        await repository.create(request)

    assert session.request_data == {}


@pytest.mark.asyncio
async def test_create_raises_when_supabase_rejects_insert(monkeypatch, sample_request):
    session = FakeSession(FakeResponse(500, {"message": "database unavailable"}))
    repository = fake_repository(monkeypatch, session)

    with pytest.raises(DeliveryRequestSaveError, match="HTTP 500"):
        await repository.create(sample_request)


@pytest.mark.asyncio
async def test_create_raises_when_response_has_no_id(monkeypatch, sample_request):
    session = FakeSession(FakeResponse(201, []))
    repository = fake_repository(monkeypatch, session)

    with pytest.raises(DeliveryRequestSaveError, match="identifier"):
        await repository.create(sample_request)


@pytest.mark.asyncio
async def test_get_reconstructs_request_and_status_from_supabase(monkeypatch):
    session = FakeSession(FakeResponse(200, [response_record("paid")]))
    repository = fake_repository(monkeypatch, session)

    request = await repository.get(response_record()["id"])

    assert request is not None
    assert request.customer_telegram_id == 123456789
    assert request.customer_telegram_username == "sample_customer"
    assert request.pickup.category is LocationCategory.OTHER
    assert request.dropoff.category is LocationCategory.FEMALE_HALL
    assert request.price.amount == Decimal("700.00")
    assert request.status is DeliveryRequestStatus.PAID
    assert session.request_data["method"] == "GET"
    assert session.request_data["params"] == {
        "id": f"eq.{response_record()['id']}",
        "select": "*",
    }


@pytest.mark.asyncio
async def test_get_returns_none_when_request_does_not_exist(monkeypatch):
    session = FakeSession(FakeResponse(200, []))
    repository = fake_repository(monkeypatch, session)

    assert await repository.get("missing-id") is None


@pytest.mark.asyncio
async def test_get_wraps_supabase_errors(monkeypatch):
    session = FakeSession(FakeResponse(503, {"message": "unavailable"}))
    repository = fake_repository(monkeypatch, session)

    with pytest.raises(DeliveryRequestRetrievalError, match="HTTP 503"):
        await repository.get(response_record()["id"])


@pytest.mark.asyncio
async def test_cancel_pending_for_customer_uses_owner_and_pending_status_filters(
    monkeypatch,
):
    session = FakeSession(FakeResponse(200, [response_record("cancelled")]))
    repository = fake_repository(monkeypatch, session)

    cancelled = await repository.cancel_pending_for_customer(
        response_record()["id"],
        123456789,
    )

    assert cancelled is not None
    assert cancelled.status is DeliveryRequestStatus.CANCELLED
    assert session.request_data["method"] == "PATCH"
    assert session.request_data["params"] == {
        "id": f"eq.{response_record()['id']}",
        "customer_telegram_id": "eq.123456789",
        "status": "eq.pending_payment",
        "select": "*",
    }
    assert session.request_data["json"]["status"] == "cancelled"
    assert "updated_at" in session.request_data["json"]


@pytest.mark.asyncio
async def test_cancel_pending_for_customer_returns_none_when_not_pending_or_not_owned(
    monkeypatch,
):
    session = FakeSession(FakeResponse(200, []))
    repository = fake_repository(monkeypatch, session)

    cancelled = await repository.cancel_pending_for_customer(
        response_record()["id"],
        999999,
    )

    assert cancelled is None
    assert session.request_data["params"]["customer_telegram_id"] == "eq.999999"
    assert session.request_data["params"]["status"] == "eq.pending_payment"


@pytest.mark.asyncio
async def test_update_status_patches_and_returns_updated_request(monkeypatch):
    session = FakeSession(FakeResponse(200, [response_record("accepted")]))
    repository = fake_repository(monkeypatch, session)

    updated = await repository.update_status(
        response_record()["id"],
        DeliveryRequestStatus.ACCEPTED,
    )

    assert updated is not None
    assert updated.status is DeliveryRequestStatus.ACCEPTED
    assert session.request_data["method"] == "PATCH"
    assert session.request_data["params"] == {
        "id": f"eq.{response_record()['id']}",
        "select": "*",
    }
    assert session.request_data["json"]["status"] == "accepted"
    assert "updated_at" in session.request_data["json"]


@pytest.mark.asyncio
async def test_update_status_returns_none_when_request_does_not_exist(monkeypatch):
    session = FakeSession(FakeResponse(200, []))
    repository = fake_repository(monkeypatch, session)

    assert (
        await repository.update_status("missing-id", DeliveryRequestStatus.CANCELLED)
        is None
    )


@pytest.mark.asyncio
async def test_update_status_wraps_supabase_errors(monkeypatch):
    session = FakeSession(FakeResponse(500, {"message": "database unavailable"}))
    repository = fake_repository(monkeypatch, session)

    with pytest.raises(DeliveryRequestStatusUpdateError, match="HTTP 500"):
        await repository.update_status(
            response_record()["id"],
            DeliveryRequestStatus.CANCELLED,
        )
