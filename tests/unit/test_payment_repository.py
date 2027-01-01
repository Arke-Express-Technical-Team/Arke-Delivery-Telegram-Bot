"""Contract tests for the in-memory payment repository."""
from decimal import Decimal

import pytest

from models.delivery import (
    DeliveryRequestStatus,
    PaymentAttempt,
    PaymentEvent,
    PaymentEventProcessingStatus,
    PaymentMethod,
    PaymentStatus,
)
from repositories.payment_repository import InMemoryPaymentRepository
from services.contracts import (
    PaymentCreationError,
    PaymentEventRecordingError,
    PaymentStatusUpdateError,
)


@pytest.fixture
def repository() -> InMemoryPaymentRepository:
    return InMemoryPaymentRepository()


@pytest.fixture
def attempt() -> PaymentAttempt:
    return PaymentAttempt(
        delivery_request_id="delivery-123",
        provider_reference="arke-test-reference",
        amount=Decimal("700.00"),
        payment_method=PaymentMethod.CARD,
        checkout_url="https://checkout.example.test/session",
    )


@pytest.mark.asyncio
async def test_create_returns_id_and_get_returns_attempt(repository, attempt):
    payment_id = await repository.create(attempt)

    stored = await repository.get_by_reference(attempt.provider_reference)

    assert payment_id
    assert stored is not None
    assert stored.id == payment_id
    assert stored.provider_reference == attempt.provider_reference
    assert stored.delivery_request_id == attempt.delivery_request_id
    assert stored.amount == attempt.amount
    assert stored.payment_method is PaymentMethod.CARD
    assert stored.status is PaymentStatus.PENDING


@pytest.mark.asyncio
async def test_create_rejects_duplicate_provider_reference(repository, attempt):
    await repository.create(attempt)

    with pytest.raises(PaymentCreationError, match="already exists"):
        await repository.create(attempt)


@pytest.mark.asyncio
async def test_create_rejects_non_positive_amount(repository, attempt):
    invalid = PaymentAttempt(
        delivery_request_id=attempt.delivery_request_id,
        provider_reference=attempt.provider_reference,
        amount=Decimal("0"),
    )

    with pytest.raises(PaymentCreationError, match="greater than zero"):
        await repository.create(invalid)


@pytest.mark.asyncio
async def test_update_status_changes_payment_without_changing_delivery_lifecycle(
    repository,
    attempt,
):
    await repository.create(attempt)

    updated = await repository.update_status(
        attempt.provider_reference,
        PaymentStatus.SUCCESS,
        provider_transaction_id="paystack-txn-123",
        checkout_url="https://checkout.example.test/updated-session",
    )

    assert updated is not None
    assert updated.status is PaymentStatus.SUCCESS
    assert updated.provider_transaction_id == "paystack-txn-123"
    assert updated.checkout_url == "https://checkout.example.test/updated-session"
    assert updated.paid_at is not None
    assert DeliveryRequestStatus.PAID.value == "paid"
    assert PaymentStatus.SUCCESS.value == "success"
    assert isinstance(updated.status, PaymentStatus)
    assert type(updated.status) is not DeliveryRequestStatus


@pytest.mark.asyncio
async def test_mark_pending_terminal_closes_only_attempts_still_pending(repository, attempt):
    await repository.create(attempt)

    closed = await repository.mark_pending_terminal(
        attempt.provider_reference,
        PaymentStatus.FAILED,
    )

    assert closed is not None
    assert closed.status is PaymentStatus.FAILED
    assert (
        await repository.mark_pending_terminal(
            attempt.provider_reference,
            PaymentStatus.ABANDONED,
        )
        is None
    )


@pytest.mark.asyncio
async def test_mark_pending_terminal_does_not_overwrite_success(repository, attempt):
    await repository.create(attempt)
    await repository.update_status(attempt.provider_reference, PaymentStatus.SUCCESS)

    closed = await repository.mark_pending_terminal(
        attempt.provider_reference,
        PaymentStatus.FAILED,
    )

    stored = await repository.get_by_reference(attempt.provider_reference)
    assert closed is None
    assert stored is not None
    assert stored.status is PaymentStatus.SUCCESS


@pytest.mark.asyncio
async def test_mark_pending_terminal_rejects_non_terminal_status(repository, attempt):
    await repository.create(attempt)

    with pytest.raises(PaymentStatusUpdateError, match="Only failed or abandoned"):
        await repository.mark_pending_terminal(
            attempt.provider_reference,
            PaymentStatus.SUCCESS,
        )


@pytest.mark.asyncio
async def test_update_status_returns_none_for_unknown_reference(repository):
    assert (
        await repository.update_status("missing-reference", PaymentStatus.FAILED)
        is None
    )


@pytest.mark.asyncio
async def test_record_processed_event_links_payment_and_sets_processed_timestamp(
    repository,
    attempt,
):
    payment_id = await repository.create(attempt)
    event = PaymentEvent(
        event_type="charge.success",
        provider_event_id="evt-123",
        payment_reference=attempt.provider_reference,
        payload={
            "event": "charge.success",
            "data": {"reference": attempt.provider_reference},
        },
    )

    event_id = await repository.record_processed_event(event)

    stored = repository._events[event_id]
    assert event_id
    assert stored.payment_id == payment_id
    assert stored.processing_status is PaymentEventProcessingStatus.PROCESSED
    assert stored.processed_at is not None
    assert stored.provider_event_id == "evt-123"


@pytest.mark.asyncio
async def test_record_processed_event_rejects_duplicate_provider_event_id(repository):
    event = PaymentEvent(
        event_type="charge.success",
        provider_event_id="evt-duplicate",
        payload={"event": "charge.success"},
    )
    await repository.record_processed_event(event)

    with pytest.raises(PaymentEventRecordingError, match="already been recorded"):
        await repository.record_processed_event(event)


@pytest.mark.asyncio
async def test_record_processed_event_can_store_unmatched_provider_event(repository):
    event_id = await repository.record_processed_event(
        PaymentEvent(
            event_type="charge.failed",
            provider_event_id="evt-unmatched",
            payment_reference="unknown-reference",
            payload={"event": "charge.failed"},
        )
    )

    assert repository._events[event_id].payment_id is None


@pytest.mark.asyncio
async def test_update_status_rejects_a_delivery_status(repository, attempt):
    await repository.create(attempt)

    with pytest.raises(PaymentStatusUpdateError, match="valid payment status"):
        await repository.update_status(
            attempt.provider_reference,
            DeliveryRequestStatus.PAID,
        )
