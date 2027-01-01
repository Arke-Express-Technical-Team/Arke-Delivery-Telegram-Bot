"""Contract tests for the in-memory delivery request repository."""

import asyncio
import re
import uuid
from dataclasses import replace
from decimal import Decimal

import pytest

from models.delivery import (
    DeliveryRequest,
    DeliveryRequestStatus,
    Location,
    LocationCategory,
    PricingResult,
)
from repositories.delivery_request_repository import InMemoryDeliveryRequestRepository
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


@pytest.fixture
def repository() -> InMemoryDeliveryRequestRepository:
    return InMemoryDeliveryRequestRepository()


@pytest.mark.asyncio
async def test_create_returns_a_unique_uuid(repository, sample_request):
    saved_request = await repository.create(sample_request)
    uuid.UUID(saved_request.id)
    assert re.fullmatch(r"ARK-[A-Z0-9]{4}", saved_request.reference_code)


@pytest.mark.asyncio
async def test_get_returns_the_saved_request(repository, sample_request):
    saved_request = await repository.create(sample_request)
    stored = await repository.get(saved_request.id)
    assert stored is not None
    assert stored.pickup == sample_request.pickup
    assert stored.dropoff == sample_request.dropoff
    assert stored.price == sample_request.price
    assert stored.reference_code == saved_request.reference_code


@pytest.mark.asyncio
async def test_update_status_returns_updated_request(repository, sample_request):
    saved_request = await repository.create(sample_request)
    updated = await repository.update_status(saved_request.id, DeliveryRequestStatus.PAID)
    assert updated is not None
    assert updated.status is DeliveryRequestStatus.PAID
    assert updated.pickup == sample_request.pickup
    assert updated.dropoff == sample_request.dropoff
    assert updated.price == sample_request.price
    assert (await repository.get(saved_request.id)) == updated


@pytest.mark.asyncio
async def test_update_status_returns_none_for_unknown_id(repository):
    assert (
        await repository.update_status(str(uuid.uuid4()), DeliveryRequestStatus.CANCELLED)
        is None
    )


@pytest.mark.asyncio
async def test_cancel_pending_for_customer_changes_only_owned_pending_request(
    repository,
    sample_request,
):
    saved_request = await repository.create(sample_request)
    cancelled = await repository.cancel_pending_for_customer(saved_request.id, 123456789)
    assert cancelled is not None
    assert cancelled.status is DeliveryRequestStatus.CANCELLED
    assert await repository.get_pending_for_customer(saved_request.id, 123456789) is None
    assert await repository.cancel_pending_for_customer(saved_request.id, 123456789) is None


@pytest.mark.asyncio
async def test_cancel_pending_for_customer_rejects_another_customer(
    repository,
    sample_request,
):
    saved_request = await repository.create(sample_request)
    assert await repository.cancel_pending_for_customer(saved_request.id, 999999) is None
    stored = await repository.get(saved_request.id)
    assert stored is not None
    assert stored.status is DeliveryRequestStatus.PENDING_PAYMENT


@pytest.mark.asyncio
async def test_multiple_requests_receive_distinct_ids(repository, sample_request):
    first = await repository.create(sample_request)
    second = await repository.create(sample_request)
    assert first.id != second.id
    assert first.reference_code != second.reference_code
    assert re.fullmatch(r"ARK-[A-Z0-9]{4}", first.reference_code)
    assert re.fullmatch(r"ARK-[A-Z0-9]{4}", second.reference_code)
    assert (await repository.get(first.id)).reference_code == first.reference_code
    assert (await repository.get(second.id)).reference_code == second.reference_code


def test_new_delivery_requests_start_pending_payment(sample_request):
    assert sample_request.status is DeliveryRequestStatus.PENDING_PAYMENT


def test_request_status_defines_the_complete_delivery_lifecycle():
    assert [status.value for status in DeliveryRequestStatus] == [
        "pending_payment",
        "paid",
        "accepted",
        "in_progress",
        "awaiting_customer_confirmation",
        "completed",
        "cancelled",
    ]


@pytest.mark.asyncio
async def test_generator_retries_a_reference_collision(monkeypatch, repository, sample_request):
    candidates = iter(["ARK-AAAA", "ARK-AAAA", "ARK-BBBB"])
    monkeypatch.setattr(
        "repositories.delivery_request_repository.generate_request_reference",
        lambda: next(candidates),
    )
    first = await repository.create(sample_request)
    second = await repository.create(sample_request)
    assert first.reference_code == "ARK-AAAA"
    assert second.reference_code == "ARK-BBBB"


@pytest.mark.asyncio
async def test_create_rejects_request_without_telegram_customer_id(repository):
    request = DeliveryRequest(
        pickup=Location("chapel", "Chapel", LocationCategory.OTHER),
        dropoff=Location("deborah", "Deborah", LocationCategory.FEMALE_HALL),
        price=PricingResult(Decimal("700.00"), "NGN"),
    )
    with pytest.raises(DeliveryRequestSaveError, match="Telegram customer ID"):
        await repository.create(request)


@pytest.mark.asyncio
async def test_paid_review_listing_excludes_unpaid_and_returns_successful_payment_details(
    repository,
    sample_request,
):
    unpaid = await repository.create(sample_request)
    paid = await repository.create(sample_request)
    await repository.update_status(paid.id, DeliveryRequestStatus.PAID)

    page = await repository.list_paid_for_review(limit=5, offset=0)

    assert page.total == 1
    assert [request.id for request in page.requests] == [paid.id]
    assert page.requests[0].payment_status.value == "success"
    assert page.requests[0].reference_code == paid.reference_code
    assert await repository.get_paid_for_review(unpaid.id) is None
    assert (await repository.get_paid_for_review(paid.id)).id == paid.id


@pytest.mark.asyncio
async def test_acceptance_is_paid_only_and_one_admin_wins_concurrent_acceptance(
    repository,
    sample_request,
):
    unpaid = await repository.create(sample_request)
    paid = await repository.create(sample_request)
    await repository.update_status(paid.id, DeliveryRequestStatus.PAID)

    assert await repository.accept_paid_request(unpaid.id, 123456789) is None

    first, second = await asyncio.gather(
        repository.accept_paid_request(paid.id, 123456789),
        repository.accept_paid_request(paid.id, 987654321),
    )
    results = [result for result in (first, second) if result is not None]
    assert len(results) == 1
    assert results[0].status is DeliveryRequestStatus.ACCEPTED
    assert await repository.get_paid_for_review(paid.id) is None

    winning_admin_id = 123456789 if first is not None else 987654321
    competing_admin_id = 987654321 if first is not None else 123456789
    assert (
        await repository.accept_paid_request(paid.id, winning_admin_id)
    ) is not None
    assert await repository.accept_paid_request(paid.id, competing_admin_id) is None



@pytest.mark.asyncio
async def test_customer_active_list_is_scoped_to_customer_and_excludes_terminal_requests(
    repository,
    sample_request,
):
    active = await repository.create(sample_request)
    cancelled = await repository.create(sample_request)
    await repository.create(replace(sample_request, customer_telegram_id=987654321))
    await repository.cancel_pending_for_customer(cancelled.id, 123456789)

    page = await repository.list_active_for_customer(123456789, limit=5, offset=0)

    assert page.total == 1
    assert [request.id for request in page.requests] == [active.id]


@pytest.mark.asyncio
async def test_customer_history_contains_only_terminal_requests_newest_first(
    repository,
    sample_request,
):
    older = await repository.create(sample_request)
    newer = await repository.create(sample_request)
    await repository.cancel_pending_for_customer(older.id, 123456789)
    await repository.cancel_pending_for_customer(newer.id, 123456789)

    page = await repository.list_history_for_customer(123456789, limit=5, offset=0)

    assert page.total == 2
    assert [request.id for request in page.requests] == [newer.id, older.id]
    assert all(request.status is DeliveryRequestStatus.CANCELLED for request in page.requests)


@pytest.mark.asyncio
async def test_customer_details_are_scoped_to_the_owning_telegram_user(
    repository,
    sample_request,
):
    saved = await repository.create(sample_request)

    assert await repository.get_for_customer(saved.id, 999999) is None
    own_request = await repository.get_for_customer(saved.id, 123456789)
    assert own_request is not None
    assert own_request.id == saved.id
    assert own_request.reference_code == saved.reference_code


@pytest.mark.asyncio
async def test_lifecycle_transitions_record_distinct_milestone_timestamps(
    repository,
    sample_request,
):
    from datetime import UTC, datetime

    assigned_at = datetime.now(UTC)
    assigned_request = replace(
        sample_request,
        assigned_courier_telegram_id=555001,
        assigned_at=assigned_at,
    )
    saved = await repository.create(assigned_request)

    paid = await repository.transition_status(
        saved.id,
        DeliveryRequestStatus.PENDING_PAYMENT,
        DeliveryRequestStatus.PAID,
    )
    assert paid is not None and paid.paid_at is not None

    accepted = await repository.transition_status(
        saved.id,
        DeliveryRequestStatus.PAID,
        DeliveryRequestStatus.ACCEPTED,
    )
    assert accepted is not None and accepted.accepted_at is not None

    in_progress = await repository.transition_status(
        saved.id,
        DeliveryRequestStatus.ACCEPTED,
        DeliveryRequestStatus.IN_PROGRESS,
    )
    assert in_progress is not None
    assert in_progress.in_progress_at is not None
    assert in_progress.assigned_courier_telegram_id == 555001
    assert in_progress.assigned_at == assigned_at

    reported = await repository.transition_status(
        saved.id,
        DeliveryRequestStatus.IN_PROGRESS,
        DeliveryRequestStatus.AWAITING_CUSTOMER_CONFIRMATION,
    )
    assert reported is not None and reported.delivery_reported_at is not None

    completed = await repository.transition_status(
        saved.id,
        DeliveryRequestStatus.AWAITING_CUSTOMER_CONFIRMATION,
        DeliveryRequestStatus.COMPLETED,
    )
    assert completed is not None and completed.completed_at is not None


@pytest.mark.asyncio
async def test_lifecycle_rejects_skipped_transition_and_requires_assignment_for_progress(
    repository,
    sample_request,
):
    saved = await repository.create(sample_request)

    assert await repository.transition_status(
        saved.id,
        DeliveryRequestStatus.PENDING_PAYMENT,
        DeliveryRequestStatus.IN_PROGRESS,
    ) is None

    await repository.transition_status(
        saved.id,
        DeliveryRequestStatus.PENDING_PAYMENT,
        DeliveryRequestStatus.PAID,
    )
    await repository.transition_status(
        saved.id,
        DeliveryRequestStatus.PAID,
        DeliveryRequestStatus.ACCEPTED,
    )
    assert await repository.transition_status(
        saved.id,
        DeliveryRequestStatus.ACCEPTED,
        DeliveryRequestStatus.IN_PROGRESS,
    ) is None


@pytest.mark.asyncio
async def test_repeating_lifecycle_transition_returns_existing_target_state(
    repository,
    sample_request,
):
    saved = await repository.create(sample_request)
    first = await repository.transition_status(
        saved.id,
        DeliveryRequestStatus.PENDING_PAYMENT,
        DeliveryRequestStatus.PAID,
    )
    repeated = await repository.transition_status(
        saved.id,
        DeliveryRequestStatus.PENDING_PAYMENT,
        DeliveryRequestStatus.PAID,
    )

    assert first is not None and repeated is not None
    assert repeated.status is DeliveryRequestStatus.PAID
    assert repeated.paid_at == first.paid_at


@pytest.mark.asyncio
async def test_lifecycle_rejects_stale_expected_state(repository, sample_request):
    saved = await repository.create(sample_request)
    await repository.transition_status(
        saved.id,
        DeliveryRequestStatus.PENDING_PAYMENT,
        DeliveryRequestStatus.PAID,
    )

    stale = await repository.transition_status(
        saved.id,
        DeliveryRequestStatus.PENDING_PAYMENT,
        DeliveryRequestStatus.CANCELLED,
    )
    stored = await repository.get(saved.id)

    assert stale is None
    assert stored is not None
    assert stored.status is DeliveryRequestStatus.PAID
