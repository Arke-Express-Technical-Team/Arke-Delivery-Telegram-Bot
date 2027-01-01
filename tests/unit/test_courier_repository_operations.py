"""Tests for in-memory courier assignment and fulfillment operations."""

from decimal import Decimal

import pytest

from models.delivery import DeliveryRequest, DeliveryRequestStatus, Location, PricingResult
from repositories.delivery_request_repository import InMemoryDeliveryRequestRepository
from services.contracts import DeliveryRequestStatusUpdateError


async def create_accepted_request(repository: InMemoryDeliveryRequestRepository):
    saved = await repository.create(
        DeliveryRequest(
            pickup=Location("chapel", "Chapel"),
            dropoff=Location("deborah", "Deborah"),
            price=PricingResult(Decimal("850.00")),
            customer_telegram_id=775051,
            customer_telegram_username="customer",
        )
    )
    await repository.transition_status(
        saved.id, DeliveryRequestStatus.PENDING_PAYMENT, DeliveryRequestStatus.PAID
    )
    accepted = await repository.accept_paid_request(saved.id, 990051)
    assert accepted is not None
    return saved.id


@pytest.mark.asyncio
async def test_assignment_starts_delivery_and_courier_reads_are_scoped():
    repository = InMemoryDeliveryRequestRepository()
    request_id = await create_accepted_request(repository)
    assigned = await repository.assign_courier(
        request_id, 990051, 880051, idempotency_key="assignment:one"
    )

    assert assigned is not None
    assert assigned.status is DeliveryRequestStatus.IN_PROGRESS
    assert assigned.assigned_courier_telegram_id == 880051
    assert assigned.assigned_at is not None
    assert assigned.in_progress_at is not None
    assert await repository.get_for_courier(request_id, 880052) is None
    page = await repository.list_active_for_courier(880051, limit=5, offset=0)
    assert page.total == 1
    assert page.requests[0].reference_code == assigned.reference_code


@pytest.mark.asyncio
async def test_assignment_is_idempotent_and_cannot_be_taken_over_by_another_admin():
    repository = InMemoryDeliveryRequestRepository()
    request_id = await create_accepted_request(repository)
    first = await repository.assign_courier(
        request_id, 990051, 880051, idempotency_key="assignment:retry"
    )
    retry = await repository.assign_courier(
        request_id, 990051, 880051, idempotency_key="assignment:retry"
    )
    competing = await repository.assign_courier(
        request_id, 990052, 880052, idempotency_key="assignment:other"
    )

    assert first == retry
    assert competing is None
    current = await repository.get(request_id)
    assert current is not None and current.assigned_courier_telegram_id == 880051


@pytest.mark.asyncio
async def test_reassignment_records_reason_and_removes_old_courier_access():
    repository = InMemoryDeliveryRequestRepository()
    request_id = await create_accepted_request(repository)
    await repository.assign_courier(
        request_id, 990051, 880051, idempotency_key="assignment:reassign"
    )
    reassigned = await repository.reassign_courier(
        request_id, 990051, 880051, 880052, "Courier workload changed",
        idempotency_key="reassign:one",
    )

    assert reassigned is not None
    assert reassigned.status is DeliveryRequestStatus.IN_PROGRESS
    assert reassigned.assigned_courier_telegram_id == 880052
    assert await repository.get_for_courier(request_id, 880051) is None
    assert await repository.get_for_courier(request_id, 880052) is not None
    assert repository._operation_events[-1]["reason"] == "Courier workload changed"


@pytest.mark.asyncio
async def test_courier_report_and_customer_confirmation_are_idempotent():
    repository = InMemoryDeliveryRequestRepository()
    request_id = await create_accepted_request(repository)
    await repository.assign_courier(
        request_id, 990051, 880051, idempotency_key="assignment:completion"
    )
    reported = await repository.report_delivery(
        request_id, 880051, idempotency_key="reported:one"
    )

    assert reported is not None
    assert reported.status is DeliveryRequestStatus.AWAITING_CUSTOMER_CONFIRMATION
    assert reported.delivery_reported_at is not None
    assert await repository.report_delivery(
        request_id, 880052, idempotency_key="reported:wrong"
    ) is None

    completed = await repository.confirm_delivery(
        request_id, 775051, (990051, 990052, 990051), idempotency_key="confirmed:one"
    )
    repeated = await repository.confirm_delivery(
        request_id, 775051, (990051, 990052), idempotency_key="confirmed:one"
    )
    assert completed is not None
    assert completed.status is DeliveryRequestStatus.COMPLETED
    assert completed.completed_at is not None
    assert completed == repeated
    assert await repository.confirm_delivery(
        request_id, 775099, (), idempotency_key="confirmed:wrong"
    ) is None


@pytest.mark.asyncio
async def test_courier_and_customer_exception_reports_do_not_advance_lifecycle():
    repository = InMemoryDeliveryRequestRepository()
    request_id = await create_accepted_request(repository)
    await repository.assign_courier(
        request_id, 990051, 880051, idempotency_key="assignment:exception"
    )
    assert await repository.report_courier_unable_to_deliver(
        request_id, 880051, "Unable to reach the drop-off location", (990051,),
        idempotency_key="exception:courier",
    ) is True
    current = await repository.get(request_id)
    assert current is not None and current.status is DeliveryRequestStatus.IN_PROGRESS
    assert await repository.report_courier_unable_to_deliver(
        request_id, 880052, "Not assigned", (990051,),
        idempotency_key="exception:wrong-courier",
    ) is False

    await repository.report_delivery(request_id, 880051, idempotency_key="reported:exception")
    assert await repository.report_customer_delivery_problem(
        request_id, 775051, "The courier has not handed over the package", (990051,),
        idempotency_key="exception:customer",
    ) is True
    still_open = await repository.get(request_id)
    assert still_open is not None
    assert still_open.status is DeliveryRequestStatus.AWAITING_CUSTOMER_CONFIRMATION


@pytest.mark.asyncio
async def test_invalid_reassignment_reason_and_idempotency_reuse_are_rejected():
    repository = InMemoryDeliveryRequestRepository()
    request_id = await create_accepted_request(repository)
    await repository.assign_courier(
        request_id, 990051, 880051, idempotency_key="assignment:invalid"
    )
    with pytest.raises(DeliveryRequestStatusUpdateError):
        await repository.reassign_courier(
            request_id, 990051, 880051, 880052, " ", idempotency_key="reassign:invalid"
        )
    await repository.reassign_courier(
        request_id, 990051, 880051, 880052, "A valid reason", idempotency_key="reassign:valid"
    )
    with pytest.raises(DeliveryRequestStatusUpdateError):
        await repository.assign_courier(
            request_id, 990051, 880052, idempotency_key="reassign:valid"
        )
