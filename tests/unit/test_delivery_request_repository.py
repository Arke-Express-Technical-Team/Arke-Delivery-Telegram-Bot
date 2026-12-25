"""Contract tests for the in-memory delivery request repository."""
import re
import uuid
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
    request_id = saved_request.id

    stored = await repository.get(request_id)

    assert stored is not None
    assert stored.pickup == sample_request.pickup
    assert stored.dropoff == sample_request.dropoff
    assert stored.price == sample_request.price
    assert stored.reference_code == saved_request.reference_code


@pytest.mark.asyncio
async def test_get_returns_none_for_unknown_id(repository):
    assert await repository.get(str(uuid.uuid4())) is None


@pytest.mark.asyncio
async def test_update_status_returns_updated_request(repository, sample_request):
    saved_request = await repository.create(sample_request)
    request_id = saved_request.id

    updated = await repository.update_status(request_id, DeliveryRequestStatus.PAID)

    assert updated is not None
    assert updated.status is DeliveryRequestStatus.PAID
    assert updated.pickup == sample_request.pickup
    assert updated.dropoff == sample_request.dropoff
    assert updated.price == sample_request.price
    assert (await repository.get(request_id)) == updated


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
    request_id = saved_request.id

    cancelled = await repository.cancel_pending_for_customer(request_id, 123456789)

    assert cancelled is not None
    assert cancelled.status is DeliveryRequestStatus.CANCELLED
    assert await repository.get_pending_for_customer(request_id, 123456789) is None
    assert await repository.cancel_pending_for_customer(request_id, 123456789) is None


@pytest.mark.asyncio
async def test_cancel_pending_for_customer_rejects_another_customer(
    repository,
    sample_request,
):
    saved_request = await repository.create(sample_request)
    request_id = saved_request.id

    assert await repository.cancel_pending_for_customer(request_id, 999999) is None
    assert (await repository.get(request_id)).status is DeliveryRequestStatus.PENDING_PAYMENT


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
