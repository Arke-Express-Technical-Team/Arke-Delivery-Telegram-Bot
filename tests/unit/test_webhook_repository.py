"""Tests for Supabase webhook queue and notification outbox RPC calls."""

from typing import Any

import pytest

from repositories.webhook_repository import SupabaseWebhookRepository
from services.contracts import PaymentRepositoryError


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

    def post(self, url: str, *, json: dict[str, Any], headers: dict[str, str]) -> FakeResponse:
        self.requests.append({"url": url, "json": json, "headers": headers})
        return self.responses.pop(0)


def make_repository(monkeypatch: pytest.MonkeyPatch, session: FakeSession):
    monkeypatch.setattr(
        "repositories.webhook_repository.aiohttp.ClientSession",
        lambda **kwargs: session,
    )
    return SupabaseWebhookRepository(
        "http://127.0.0.1:65431",
        "local-service-role-secret",
    )


@pytest.mark.asyncio
async def test_enqueue_event_uses_idempotent_database_rpc(monkeypatch):
    session = FakeSession([FakeResponse(200, {"id": "event-123", "duplicate": False})])
    repository = make_repository(monkeypatch, session)

    result = await repository.enqueue_event(
        provider_event_id="paystack:hash",
        event_type="charge.success",
        payment_reference="arke-reference",
        payload={"event": "charge.success", "data": {"reference": "arke-reference"}},
    )

    request = session.requests[0]
    assert result == {"id": "event-123", "duplicate": False}
    assert request["url"].endswith("/rpc/enqueue_paystack_webhook_event")
    assert request["json"]["p_provider_event_id"] == "paystack:hash"
    assert request["json"]["p_payment_reference"] == "arke-reference"
    assert request["headers"]["Authorization"] == "Bearer local-service-role-secret"


@pytest.mark.asyncio
async def test_complete_event_passes_configured_admin_recipient_ids(monkeypatch):
    session = FakeSession([FakeResponse(200, {"duplicate": False})])
    repository = make_repository(monkeypatch, session)

    await repository.complete_event(
        event_id="event-123",
        payment_reference="arke-reference",
        successful=True,
        admin_telegram_user_ids=(123456789, 987654321),
    )

    request = session.requests[0]
    assert request["url"].endswith("/rpc/complete_paystack_webhook_event")
    assert request["json"]["p_admin_telegram_user_ids"] == [123456789, 987654321]
    assert request["json"]["p_successful"] is True


@pytest.mark.asyncio
async def test_claim_events_returns_database_leased_rows(monkeypatch):
    rows = [{"id": "event-123", "processing_status": "processing", "attempts": 1}]
    session = FakeSession([FakeResponse(200, rows)])
    repository = make_repository(monkeypatch, session)

    result = await repository.claim_events(limit=5)

    assert result == rows
    assert session.requests[0]["url"].endswith("/rpc/claim_paystack_webhook_events")
    assert session.requests[0]["json"] == {"p_limit": 5}


@pytest.mark.asyncio
async def test_rpc_errors_are_not_silently_acknowledged(monkeypatch):
    session = FakeSession([FakeResponse(503, {"message": "database unavailable"})])
    repository = make_repository(monkeypatch, session)

    with pytest.raises(PaymentRepositoryError, match="HTTP 503"):
        await repository.enqueue_event(
            provider_event_id="paystack:hash",
            event_type="charge.success",
            payment_reference="arke-reference",
            payload={"event": "charge.success"},
        )
