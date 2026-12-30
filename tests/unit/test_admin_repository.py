"""Tests for Supabase paid-request administration RPC operations."""
from decimal import Decimal
from typing import Any

import pytest

from models.delivery import DeliveryRequestStatus, PaymentStatus
from repositories.delivery_request_repository import SupabaseDeliveryRequestRepository
from services.contracts import (
    DeliveryRequestRetrievalError,
    DeliveryRequestStatusUpdateError,
)


def admin_record(status: str = "paid") -> dict[str, Any]:
    return {
        "id": "5d4f4f6e-4b9f-4f68-a62f-54f4e6a5b0e1",
        "reference_code": "ARK-AB12",
        "customer_telegram_id": 123456789,
        "customer_telegram_username": "sample_customer",
        "pickup_location_id": "peter",
        "pickup_location_name": "Peter",
        "pickup_location_category": "male_hall",
        "dropoff_location_id": "lydia",
        "dropoff_location_name": "Lydia",
        "dropoff_location_category": "female_hall",
        "amount": "850.00",
        "currency": "NGN",
        "status": status,
        "payment_status": "success",
        "created_at": "2026-12-30T10:30:00+00:00",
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
        self.call: dict[str, Any] = {}

    async def __aenter__(self) -> "FakeSession":
        return self

    async def __aexit__(self, *args: object) -> None:
        return None

    def post(
        self,
        url: str,
        *,
        json: dict[str, Any],
        headers: dict[str, str],
    ) -> FakeResponse:
        self.call = {"url": url, "json": json, "headers": headers}
        return self.response


def make_repository(monkeypatch: pytest.MonkeyPatch, session: FakeSession):
    monkeypatch.setattr(
        "repositories.delivery_request_repository.aiohttp.ClientSession",
        lambda **kwargs: session,
    )
    return SupabaseDeliveryRequestRepository(
        "https://project.supabase.co",
        "service-role-secret",
    )


@pytest.mark.asyncio
async def test_paid_request_page_uses_database_query_and_maps_admin_read_model(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    record = admin_record()
    session = FakeSession(
        FakeResponse(200, {"total": 1, "requests": [record]})
    )
    repository = make_repository(monkeypatch, session)

    page = await repository.list_paid_for_review(limit=5, offset=10)

    assert page.total == 1
    assert len(page.requests) == 1
    request = page.requests[0]
    assert request.id == "5d4f4f6e-4b9f-4f68-a62f-54f4e6a5b0e1"
    assert request.reference_code == "ARK-AB12"
    assert request.customer_telegram_id == 123456789
    assert request.pickup.name == "Peter"
    assert request.dropoff.name == "Lydia"
    assert request.price.amount == Decimal("850.00")
    assert request.status is DeliveryRequestStatus.PAID
    assert request.payment_status is PaymentStatus.SUCCESS
    assert request.created_at.isoformat() == "2026-12-30T10:30:00+00:00"
    assert session.call["url"].endswith("/rpc/list_paid_delivery_requests")
    assert session.call["json"] == {"p_limit": 5, "p_offset": 10}
    assert session.call["headers"]["Authorization"] == "Bearer service-role-secret"


@pytest.mark.asyncio
async def test_paid_request_detail_returns_none_when_database_says_not_reviewable(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session = FakeSession(FakeResponse(200, None))
    repository = make_repository(monkeypatch, session)

    request = await repository.get_paid_for_review("5d4f4f6e-4b9f-4f68-a62f-54f4e6a5b0e1")

    assert request is None
    assert session.call["url"].endswith("/rpc/get_paid_delivery_request")
    assert session.call["json"] == {"p_request_id": "5d4f4f6e-4b9f-4f68-a62f-54f4e6a5b0e1"}


@pytest.mark.asyncio
async def test_accept_paid_request_uses_conditional_database_rpc(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session = FakeSession(FakeResponse(200, admin_record(status="accepted")))
    repository = make_repository(monkeypatch, session)

    accepted = await repository.accept_paid_request(
        "5d4f4f6e-4b9f-4f68-a62f-54f4e6a5b0e1",
        987654321,
    )

    assert accepted is not None
    assert accepted.status is DeliveryRequestStatus.ACCEPTED
    assert accepted.payment_status is PaymentStatus.SUCCESS
    assert session.call["url"].endswith("/rpc/accept_paid_delivery_request")
    assert session.call["json"] == {
        "p_request_id": "5d4f4f6e-4b9f-4f68-a62f-54f4e6a5b0e1",
        "p_admin_telegram_user_id": 987654321,
    }


@pytest.mark.asyncio
async def test_accept_paid_request_returns_none_when_database_rejects_transition(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session = FakeSession(FakeResponse(200, None))
    repository = make_repository(monkeypatch, session)

    assert (
        await repository.accept_paid_request(
            "5d4f4f6e-4b9f-4f68-a62f-54f4e6a5b0e1",
            987654321,
        )
        is None
    )


@pytest.mark.asyncio
async def test_paid_request_query_errors_are_reported(monkeypatch: pytest.MonkeyPatch) -> None:
    session = FakeSession(FakeResponse(503, {"message": "database unavailable"}))
    repository = make_repository(monkeypatch, session)

    with pytest.raises(DeliveryRequestRetrievalError, match="HTTP 503"):
        await repository.list_paid_for_review(limit=5, offset=0)


@pytest.mark.asyncio
async def test_paid_request_acceptance_errors_are_reported(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session = FakeSession(FakeResponse(503, {"message": "database unavailable"}))
    repository = make_repository(monkeypatch, session)

    with pytest.raises(DeliveryRequestStatusUpdateError, match="HTTP 503"):
        await repository.accept_paid_request("5d4f4f6e-4b9f-4f68-a62f-54f4e6a5b0e1", 987654321)
