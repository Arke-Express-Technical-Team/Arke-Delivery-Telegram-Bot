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


class FakeRPCSession(FakeSession):
    def __init__(self, request_response: FakeResponse, rpc_response: FakeResponse) -> None:
        super().__init__(request_response)
        self.rpc_response = rpc_response
        self.rpc_data: dict[str, Any] = {}

    def post(self, url: str, *, json: dict[str, Any], headers: dict[str, str]) -> FakeResponse:
        self.rpc_data = {"url": url, "json": json, "headers": headers}
        return self.rpc_response


@pytest.mark.asyncio
async def test_customer_active_list_uses_scoped_rpc_and_maps_milestones(monkeypatch):
    row = response_record("in_progress")
    # The customer RPC omits identity fields from its projection.
    row.pop("customer_telegram_id")
    row.pop("customer_telegram_username")
    row.update({
        "created_at": "2027-01-01T00:00:00+00:00",
        "paid_at": "2027-01-01T00:01:00+00:00",
        "accepted_at": "2027-01-01T00:02:00+00:00",
        "in_progress_at": "2027-01-01T00:03:00+00:00",
        "assigned_at": "2027-01-01T00:02:30+00:00",
        "delivery_reported_at": None,
        "completed_at": None,
        "cancelled_at": None,
        "payment_status": "success",
    })
    session = FakeRPCSession(
        FakeResponse(200, []),
        FakeResponse(200, {"total": 1, "requests": [row]}),
    )
    monkeypatch.setattr(
        "repositories.delivery_request_repository.aiohttp.ClientSession",
        lambda **kwargs: session,
    )
    repository = SupabaseDeliveryRequestRepository(
        "https://project.supabase.co",
        "service-role-secret",
    )

    page = await repository.list_active_for_customer(123456789, limit=5, offset=0)

    assert page.total == 1
    assert page.requests[0].status is DeliveryRequestStatus.IN_PROGRESS
    assert page.requests[0].payment_status.value == "success"
    assert page.requests[0].in_progress_at is not None
    assert page.requests[0].assigned_at is not None
    assert session.rpc_data["url"].endswith("/rpc/list_customer_delivery_requests")
    assert session.rpc_data["json"] == {
        "p_customer_telegram_id": 123456789,
        "p_request_group": "active",
        "p_limit": 5,
        "p_offset": 0,
    }


@pytest.mark.asyncio
async def test_history_maps_counts_across_all_pages(monkeypatch):
    session = FakeRPCSession(
        FakeResponse(200, []),
        FakeResponse(200, {
            "total": 7, "requests": [], "completed_count": 2, "cancelled_count": 5,
        }),
    )
    monkeypatch.setattr(
        "repositories.delivery_request_repository.aiohttp.ClientSession",
        lambda **kwargs: session,
    )
    repository = SupabaseDeliveryRequestRepository("https://project.supabase.co", "test-key")
    page = await repository.list_history_for_customer(123456789, limit=5, offset=10)
    assert (page.total, page.completed_count, page.cancelled_count) == (7, 2, 5)


@pytest.mark.asyncio
async def test_customer_details_rpc_returns_none_for_non_owner(monkeypatch):
    session = FakeRPCSession(
        FakeResponse(200, []),
        FakeResponse(200, None),
    )
    monkeypatch.setattr(
        "repositories.delivery_request_repository.aiohttp.ClientSession",
        lambda **kwargs: session,
    )
    repository = SupabaseDeliveryRequestRepository(
        "https://project.supabase.co",
        "service-role-secret",
    )

    request = await repository.get_for_customer(
        response_record()["id"],
        999999,
    )

    assert request is None
    assert session.rpc_data["json"] == {
        "p_request_id": response_record()["id"],
        "p_customer_telegram_id": 999999,
    }


@pytest.mark.asyncio
async def test_transition_status_uses_conditional_rpc(monkeypatch):
    paid = response_record("paid")
    paid["paid_at"] = "2027-01-01T00:01:00+00:00"
    session = FakeRPCSession(
        FakeResponse(200, []),
        FakeResponse(200, paid),
    )
    monkeypatch.setattr(
        "repositories.delivery_request_repository.aiohttp.ClientSession",
        lambda **kwargs: session,
    )
    repository = SupabaseDeliveryRequestRepository(
        "https://project.supabase.co",
        "service-role-secret",
    )

    updated = await repository.transition_status(
        response_record()["id"],
        DeliveryRequestStatus.PENDING_PAYMENT,
        DeliveryRequestStatus.PAID,
    )

    assert updated is not None
    assert updated.status is DeliveryRequestStatus.PAID
    assert session.rpc_data["url"].endswith("/rpc/transition_delivery_request_status")
    assert session.rpc_data["json"] == {
        "p_request_id": response_record()["id"],
        "p_expected_status": "pending_payment",
        "p_target_status": "paid",
    }


@pytest.mark.asyncio
async def test_repeated_transition_returns_current_target_state(monkeypatch):
    accepted = response_record("accepted")
    accepted["accepted_at"] = "2027-01-01T00:02:00+00:00"
    session = FakeSession(FakeResponse(200, [accepted]))
    repository = fake_repository(monkeypatch, session)

    current = await repository.transition_status(
        response_record()["id"],
        DeliveryRequestStatus.PENDING_PAYMENT,
        DeliveryRequestStatus.ACCEPTED,
    )

    assert current is not None
    assert current.status is DeliveryRequestStatus.ACCEPTED
    assert session.request_data["method"] == "GET"


@pytest.mark.asyncio
async def test_transition_status_rejects_illegal_transition_without_rpc(monkeypatch):
    session = FakeRPCSession(
        FakeResponse(200, []),
        FakeResponse(200, {}),
    )
    monkeypatch.setattr(
        "repositories.delivery_request_repository.aiohttp.ClientSession",
        lambda **kwargs: session,
    )
    repository = SupabaseDeliveryRequestRepository(
        "https://project.supabase.co",
        "service-role-secret",
    )

    result = await repository.transition_status(
        response_record()["id"],
        DeliveryRequestStatus.PENDING_PAYMENT,
        DeliveryRequestStatus.IN_PROGRESS,
    )

    assert result is None
    assert session.rpc_data == {}


@pytest.mark.asyncio
async def test_update_status_uses_conditional_rpc_and_returns_updated_request(monkeypatch):
    paid = response_record("paid")
    accepted = response_record("accepted")
    accepted["accepted_at"] = "2027-01-01T00:02:00+00:00"
    session = FakeRPCSession(
        FakeResponse(200, [paid]),
        FakeResponse(200, accepted),
    )
    monkeypatch.setattr(
        "repositories.delivery_request_repository.aiohttp.ClientSession",
        lambda **kwargs: session,
    )
    repository = SupabaseDeliveryRequestRepository(
        "https://project.supabase.co",
        "service-role-secret",
    )

    updated = await repository.update_status(
        response_record()["id"],
        DeliveryRequestStatus.ACCEPTED,
    )

    assert updated is not None
    assert updated.status is DeliveryRequestStatus.ACCEPTED
    assert session.request_data["method"] == "GET"
    assert session.rpc_data["url"].endswith("/rpc/transition_delivery_request_status")
    assert session.rpc_data["json"]["p_expected_status"] == "paid"
    assert session.rpc_data["json"]["p_target_status"] == "accepted"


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



def courier_projection_record(status: str = "in_progress") -> dict[str, Any]:
    row = response_record(status)
    row.pop("customer_telegram_id")
    row.pop("customer_telegram_username")
    row.update({
        "created_at": "2027-01-01T00:00:00+00:00",
        "accepted_at": "2027-01-01T00:02:00+00:00",
        "assigned_courier_telegram_id": 880051,
        "assigned_at": "2027-01-01T00:02:30+00:00",
        "in_progress_at": "2027-01-01T00:03:00+00:00",
        "delivery_reported_at": None,
        "completed_at": None,
    })
    return row


@pytest.mark.asyncio
async def test_assign_courier_calls_atomic_dispatch_rpc_and_maps_assignment_fields(monkeypatch):
    row = response_record("in_progress")
    row.update({
        "created_at": "2027-01-01T00:00:00+00:00",
        "accepted_at": "2027-01-01T00:02:00+00:00",
        "assigned_courier_telegram_id": 880051,
        "assigned_at": "2027-01-01T00:02:30+00:00",
        "in_progress_at": "2027-01-01T00:03:00+00:00",
        "payment_status": "success",
    })
    session = FakeRPCSession(
        FakeResponse(200, []),
        FakeResponse(200, row),
    )
    repository = fake_repository(monkeypatch, session)

    assigned = await repository.assign_courier(
        response_record()["id"],
        990051,
        880051,
        idempotency_key="telegram:admin:callback-1",
    )

    assert assigned is not None
    assert assigned.status is DeliveryRequestStatus.IN_PROGRESS
    assert assigned.assigned_courier_telegram_id == 880051
    assert assigned.accepted_at is not None
    assert assigned.assigned_at is not None
    assert assigned.in_progress_at is not None
    assert session.rpc_data["url"].endswith("/rpc/assign_courier_to_delivery_request")
    assert session.rpc_data["json"] == {
        "p_request_id": response_record()["id"],
        "p_admin_telegram_user_id": 990051,
        "p_courier_telegram_user_id": 880051,
        "p_idempotency_key": "telegram:admin:callback-1",
    }


@pytest.mark.asyncio
async def test_courier_active_query_passes_numeric_identity_and_maps_safe_projection(monkeypatch):
    row = courier_projection_record()
    session = FakeRPCSession(
        FakeResponse(200, []),
        FakeResponse(200, {"total": 1, "requests": [row]}),
    )
    repository = fake_repository(monkeypatch, session)

    page = await repository.list_active_for_courier(880051, limit=5, offset=0)

    assert page.total == 1
    assert page.requests[0].reference_code == "ARK-AB12"
    assert page.requests[0].assigned_at is not None
    assert not hasattr(page.requests[0], "customer_telegram_id")
    assert session.rpc_data["url"].endswith("/rpc/list_courier_delivery_requests")
    assert session.rpc_data["json"] == {
        "p_courier_telegram_id": 880051,
        "p_request_group": "active",
        "p_limit": 5,
        "p_offset": 0,
    }


@pytest.mark.asyncio
async def test_courier_delivery_report_and_customer_confirmation_use_scoped_rpcs(monkeypatch):
    courier_row = courier_projection_record("awaiting_customer_confirmation")
    courier_session = FakeRPCSession(
        FakeResponse(200, []),
        FakeResponse(200, courier_row),
    )
    courier_repository = fake_repository(monkeypatch, courier_session)
    reported = await courier_repository.report_delivery(
        response_record()["id"], 880051, idempotency_key="telegram:courier:report-1"
    )

    assert reported is not None
    assert reported.status is DeliveryRequestStatus.AWAITING_CUSTOMER_CONFIRMATION
    assert courier_session.rpc_data["url"].endswith("/rpc/report_delivery_to_customer")
    assert courier_session.rpc_data["json"]["p_courier_telegram_id"] == 880051

    customer_row = response_record("completed")
    customer_row.update({
        "created_at": "2027-01-01T00:00:00+00:00",
        "paid_at": "2027-01-01T00:01:00+00:00",
        "accepted_at": "2027-01-01T00:02:00+00:00",
        "in_progress_at": "2027-01-01T00:03:00+00:00",
        "assigned_at": "2027-01-01T00:02:30+00:00",
        "delivery_reported_at": "2027-01-01T00:04:00+00:00",
        "completed_at": "2027-01-01T00:05:00+00:00",
        "cancelled_at": None,
        "payment_status": "success",
    })
    customer_row.pop("customer_telegram_id")
    customer_row.pop("customer_telegram_username")
    customer_session = FakeRPCSession(
        FakeResponse(200, []),
        FakeResponse(200, customer_row),
    )
    customer_repository = fake_repository(monkeypatch, customer_session)

    completed = await customer_repository.confirm_delivery(
        response_record()["id"],
        123456789,
        (990051, 990052),
        idempotency_key="telegram:customer:confirm-1",
    )

    assert completed is not None
    assert completed.status is DeliveryRequestStatus.COMPLETED
    assert completed.completed_at is not None
    assert customer_session.rpc_data["url"].endswith("/rpc/confirm_delivery_receipt")
    assert customer_session.rpc_data["json"]["p_admin_telegram_user_ids"] == [990051, 990052]


@pytest.mark.asyncio
async def test_courier_exception_report_uses_reason_and_admin_recipients(monkeypatch):
    session = FakeRPCSession(FakeResponse(200, []), FakeResponse(200, True))
    repository = fake_repository(monkeypatch, session)

    reported = await repository.report_courier_unable_to_deliver(
        response_record()["id"],
        880051,
        "Unable to reach the drop-off",
        (990051, 990052),
        idempotency_key="telegram:courier:exception-1",
    )

    assert reported is True
    assert session.rpc_data["url"].endswith("/rpc/report_courier_unable_to_deliver")
    assert session.rpc_data["json"]["p_reason"] == "Unable to reach the drop-off"
    assert session.rpc_data["json"]["p_admin_telegram_user_ids"] == [990051, 990052]
