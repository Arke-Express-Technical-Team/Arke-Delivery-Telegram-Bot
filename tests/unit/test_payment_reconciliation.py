"""Reconciliation uses the same durable completion path as webhooks."""

from decimal import Decimal
from unittest.mock import AsyncMock

import pytest

from models.delivery import PaymentAttempt
from services.paystack_service import PaystackPaymentService, PaystackVerificationError


@pytest.mark.asyncio
async def test_reconciliation_queues_verified_success():
    payment = PaymentAttempt(
        delivery_request_id="delivery", provider_reference="ref", amount=Decimal("700")
    )
    gateway = AsyncMock()
    gateway.verify_transaction.return_value = {
        "status": "success", "reference": "ref", "currency": "NGN", "amount": 70000
    }
    queue = AsyncMock()
    service = PaystackPaymentService(gateway, AsyncMock(), AsyncMock(), webhook_repository=queue)
    await service.reconcile_pending_attempt(payment)
    queue.enqueue_event.assert_awaited_once_with(
        provider_event_id="paystack:reconciliation:ref", event_type="charge.success",
        payment_reference="ref", payload={"event": "charge.success", "data": {"reference": "ref"}},
    )


@pytest.mark.asyncio
async def test_reconciliation_does_not_queue_mismatched_amount():
    payment = PaymentAttempt(
        delivery_request_id="delivery", provider_reference="ref", amount=Decimal("700")
    )
    gateway = AsyncMock()
    gateway.verify_transaction.return_value = {
        "status": "success", "reference": "ref", "currency": "NGN", "amount": 100
    }
    queue = AsyncMock()
    service = PaystackPaymentService(gateway, AsyncMock(), AsyncMock(), webhook_repository=queue)
    with pytest.raises(PaystackVerificationError):
        await service.reconcile_pending_attempt(payment)
    queue.enqueue_event.assert_not_awaited()
