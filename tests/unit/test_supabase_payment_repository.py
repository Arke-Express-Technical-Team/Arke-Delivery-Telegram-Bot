"""Tests for the Supabase-backed payment repository.

All HTTP requests are intercepted with fake responses; no credentials or hosted
Supabase project are required.
"""
from decimal import Decimal
from typing import Any

import pytest

from models.delivery import (
    DeliveryRequestStatus,
    PaymentAttempt,
    PaymentEvent,
    PaymentEventProcessingStatus,
    PaymentMethod,
    PaymentStatus,
)
from repositories.payment_repository import SupabasePaymentRepository
from services.contracts import (
    PaymentCreationError,
    PaymentEventRecordingError,
    PaymentRetrievalError,
    PaymentStatusUpdateError,
)

PAYMENT_ID = "5d4f4f6e-4b9f-4f68-a62f-54f4e6a5b0e1"
DELIVERY_ID = "e8f9c3f2-4eae-42a7-9d4a-f302118b9ab1"
PAYMENT_REFERENCE = "arke-paystack-test-123"


def payment_record(status: str = "pending") -> dict[str, Any]:
    return {
        "id": PAYMENT_ID,
        "delivery_request_id": DELIVERY_ID,
        "provider": "paystack",
        "provider_reference": PAYMENT_REFERENCE,
        "provider_transaction_id": None,
        "amount": "700.00",
        "currency": "NGN",
        "payment_method": "card",
        "status": status,
        "checkout_url": "https://checkout.example.test/session",
        "provider_metadata": {"channel": "card"},
        "paid_at": None,
        "created_at": "2026-12-24T10:00:00+00:00",
        "updated_at": "2026-12-24T10:00:00+00:00",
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
    def __init__(self, responses: list[FakeResponse]) -> None:
        self.responses = responses
        self.requests: list[dict[str, Any]] = []

    async def __aenter__(self) -> "FakeSession":
        return self

    async def __aexit__(self, *args: object) -> None:
        return None

    def post(
        self,
        url: str,
        *,
        json: dict[str, Any] | None,
        headers: dict[str, str],
    ) -> FakeResponse:
        return self.request(
            "POST",
            url,
            params=None,
            json=json,
            headers=headers,
        )

    def request(
        self,
        method: str,
        url: str,
        *,
        params: dict[str, str] | None,
        json: dict[str, Any] | None,
        headers: dict[str, str],
    ) -> FakeResponse:
        self.requests.append(
            {
                "method": method,
                "url": url,
                "params": params,
                "json": json,
                "headers": headers,
            }
        )
        return self.responses.pop(0)


def fake_repository(
    monkeypatch: pytest.MonkeyPatch,
    session: FakeSession,
) -> SupabasePaymentRepository:
    monkeypatch.setattr(
        "repositories.payment_repository.aiohttp.ClientSession",
        lambda **kwargs: session,
    )
    return SupabasePaymentRepository(
        "http://127.0.0.1:65431",
        "local-service-role-secret",
    )


@pytest.fixture
def sample_attempt() -> PaymentAttempt:
    return PaymentAttempt(
        delivery_request_id=DELIVERY_ID,
        provider_reference=PAYMENT_REFERENCE,
        amount=Decimal("700.00"),
        payment_method=PaymentMethod.CARD,
        checkout_url="https://checkout.example.test/session",
        provider_metadata={"channel": "card"},
    )


@pytest.mark.asyncio
async def test_create_posts_payment_attempt_and_returns_database_id(
    monkeypatch,
    sample_attempt,
):
    session = FakeSession([FakeResponse(201, [{"id": PAYMENT_ID}])])
    repository = fake_repository(monkeypatch, session)

    payment_id = await repository.create(sample_attempt)

    request = session.requests[0]
    assert payment_id == PAYMENT_ID
    assert request["method"] == "POST"
    assert request["url"] == "http://127.0.0.1:65431/rest/v1/payments"
    assert request["json"] == {
        "delivery_request_id": DELIVERY_ID,
        "provider": "paystack",
        "provider_reference": PAYMENT_REFERENCE,
        "provider_transaction_id": None,
        "amount": "700.00",
        "currency": "NGN",
        "payment_method": "card",
        "status": "pending",
        "checkout_url": "https://checkout.example.test/session",
        "provider_metadata": {"channel": "card"},
        "paid_at": None,
    }
    assert request["headers"]["Authorization"] == "Bearer local-service-role-secret"


@pytest.mark.asyncio
async def test_create_wraps_supabase_errors(monkeypatch, sample_attempt):
    session = FakeSession([FakeResponse(409, {"message": "duplicate reference"})])
    repository = fake_repository(monkeypatch, session)

    with pytest.raises(PaymentCreationError, match="HTTP 409"):
        await repository.create(sample_attempt)


@pytest.mark.asyncio
async def test_get_by_reference_reconstructs_attempt_and_queries_reference(
    monkeypatch,
):
    session = FakeSession([FakeResponse(200, [payment_record()])])
    repository = fake_repository(monkeypatch, session)

    attempt = await repository.get_by_reference(PAYMENT_REFERENCE)

    assert attempt is not None
    assert attempt.id == PAYMENT_ID
    assert attempt.delivery_request_id == DELIVERY_ID
    assert attempt.amount == Decimal("700.00")
    assert attempt.payment_method is PaymentMethod.CARD
    assert attempt.status is PaymentStatus.PENDING
    assert attempt.provider_metadata == {"channel": "card"}
    assert session.requests[0]["method"] == "GET"
    assert session.requests[0]["params"] == {
        "provider_reference": f"eq.{PAYMENT_REFERENCE}",
        "select": "*",
    }


@pytest.mark.asyncio
async def test_get_by_reference_returns_none_for_missing_payment(monkeypatch):
    session = FakeSession([FakeResponse(200, [])])
    repository = fake_repository(monkeypatch, session)

    assert await repository.get_by_reference("missing-reference") is None


@pytest.mark.asyncio
async def test_get_by_reference_wraps_supabase_errors(monkeypatch):
    session = FakeSession([FakeResponse(503, {"message": "unavailable"})])
    repository = fake_repository(monkeypatch, session)

    with pytest.raises(PaymentRetrievalError, match="HTTP 503"):
        await repository.get_by_reference(PAYMENT_REFERENCE)


@pytest.mark.asyncio
async def test_update_status_persists_status_and_transaction_id(monkeypatch):
    paid_record = payment_record("success")
    paid_record["provider_transaction_id"] = "paystack-txn-123"
    paid_record["paid_at"] = "2026-12-24T10:05:00+00:00"
    session = FakeSession([FakeResponse(200, [paid_record])])
    repository = fake_repository(monkeypatch, session)

    updated = await repository.update_status(
        PAYMENT_REFERENCE,
        PaymentStatus.SUCCESS,
        provider_transaction_id="paystack-txn-123",
        checkout_url="https://checkout.example.test/updated-session",
    )

    request = session.requests[0]
    assert updated is not None
    assert updated.status is PaymentStatus.SUCCESS
    assert type(updated.status) is not DeliveryRequestStatus
    assert updated.provider_transaction_id == "paystack-txn-123"
    assert request["method"] == "PATCH"
    assert request["params"] == {
        "provider_reference": f"eq.{PAYMENT_REFERENCE}",
        "select": "*",
    }
    assert request["json"]["status"] == "success"
    assert request["json"]["provider_transaction_id"] == "paystack-txn-123"
    assert request["json"]["checkout_url"] == "https://checkout.example.test/updated-session"
    assert request["json"]["paid_at"]


@pytest.mark.asyncio
async def test_update_status_returns_none_for_missing_reference(monkeypatch):
    session = FakeSession([FakeResponse(200, [])])
    repository = fake_repository(monkeypatch, session)

    assert (
        await repository.update_status(PAYMENT_REFERENCE, PaymentStatus.FAILED)
        is None
    )


@pytest.mark.asyncio
async def test_update_status_wraps_supabase_errors(monkeypatch):
    session = FakeSession([FakeResponse(500, {"message": "database unavailable"})])
    repository = fake_repository(monkeypatch, session)

    with pytest.raises(PaymentStatusUpdateError, match="HTTP 500"):
        await repository.update_status(PAYMENT_REFERENCE, PaymentStatus.FAILED)


@pytest.mark.asyncio
async def test_mark_pending_terminal_uses_atomic_rpc_and_maps_updated_attempt(monkeypatch):
    failed_record = payment_record("failed")
    session = FakeSession([FakeResponse(200, failed_record)])
    repository = fake_repository(monkeypatch, session)

    updated = await repository.mark_pending_terminal(
        PAYMENT_REFERENCE,
        PaymentStatus.FAILED,
    )

    request = session.requests[0]
    assert updated is not None
    assert updated.status is PaymentStatus.FAILED
    assert request["method"] == "POST"
    assert request["url"] == (
        "http://127.0.0.1:65431/rest/v1/rpc/mark_pending_payment_attempt_terminal"
    )
    assert request["json"] == {
        "p_provider_reference": PAYMENT_REFERENCE,
        "p_target_status": "failed",
    }


@pytest.mark.asyncio
async def test_mark_pending_terminal_returns_none_when_a_success_won_the_race(monkeypatch):
    session = FakeSession([FakeResponse(200, None)])
    repository = fake_repository(monkeypatch, session)

    updated = await repository.mark_pending_terminal(
        PAYMENT_REFERENCE,
        PaymentStatus.FAILED,
    )

    assert updated is None


@pytest.mark.asyncio
async def test_record_processed_event_resolves_payment_and_persists_processed_state(
    monkeypatch,
):
    session = FakeSession(
        [
            FakeResponse(200, [{"id": PAYMENT_ID}]),
            FakeResponse(201, [{"id": "event-123"}]),
        ]
    )
    repository = fake_repository(monkeypatch, session)
    event = PaymentEvent(
        event_type="charge.success",
        provider_event_id="evt-123",
        payment_reference=PAYMENT_REFERENCE,
        payload={"event": "charge.success"},
    )

    event_id = await repository.record_processed_event(event)

    lookup, insert = session.requests
    assert event_id == "event-123"
    assert lookup["method"] == "GET"
    assert lookup["url"] == "http://127.0.0.1:65431/rest/v1/payments"
    assert lookup["params"] == {
        "provider_reference": f"eq.{PAYMENT_REFERENCE}",
        "select": "id",
    }
    assert insert["method"] == "POST"
    assert insert["url"] == "http://127.0.0.1:65431/rest/v1/payment_events"
    assert insert["json"]["payment_id"] == PAYMENT_ID
    assert insert["json"]["provider_event_id"] == "evt-123"
    assert insert["json"]["processing_status"] == PaymentEventProcessingStatus.PROCESSED.value
    assert insert["json"]["processed_at"]


@pytest.mark.asyncio
async def test_record_processed_event_wraps_supabase_errors(monkeypatch):
    session = FakeSession(
        [
            FakeResponse(200, [{"id": PAYMENT_ID}]),
            FakeResponse(409, {"message": "duplicate event"}),
        ]
    )
    repository = fake_repository(monkeypatch, session)

    with pytest.raises(PaymentEventRecordingError, match="HTTP 409"):
        await repository.record_processed_event(
            PaymentEvent(
                event_type="charge.success",
                provider_event_id="evt-duplicate",
                payment_reference=PAYMENT_REFERENCE,
                payload={"event": "charge.success"},
            )
        )


@pytest.mark.asyncio
async def test_create_persists_customer_email(monkeypatch):
    session = FakeSession([FakeResponse(201, [{"id": PAYMENT_ID}])])
    repository = fake_repository(monkeypatch, session)
    attempt = PaymentAttempt(
        delivery_request_id=DELIVERY_ID,
        provider_reference=PAYMENT_REFERENCE,
        amount=Decimal("700.00"),
        customer_email="customer@example.com",
    )

    await repository.create(attempt)

    assert session.requests[0]["json"]["customer_email"] == "customer@example.com"


@pytest.mark.asyncio
async def test_get_by_reference_reconstructs_customer_email(monkeypatch):
    record = payment_record()
    record["customer_email"] = "customer@example.com"
    session = FakeSession([FakeResponse(200, [record])])
    repository = fake_repository(monkeypatch, session)

    attempt = await repository.get_by_reference(PAYMENT_REFERENCE)

    assert attempt is not None
    assert attempt.customer_email == "customer@example.com"
