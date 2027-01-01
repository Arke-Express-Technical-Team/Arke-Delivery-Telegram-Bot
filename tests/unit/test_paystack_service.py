"""Unit tests for Paystack checkout and verified webhook processing."""

import hashlib
import hmac
import json
import re
from decimal import Decimal
from typing import Any

import pytest

from models.delivery import (
    DeliveryRequest,
    DeliveryRequestStatus,
    Location,
    PaymentAttempt,
    PaymentStatus,
    PricingResult,
)
from repositories.delivery_request_repository import InMemoryDeliveryRequestRepository
from repositories.payment_repository import InMemoryPaymentRepository
from services.contracts import PaymentCreationError
from services.paystack_service import (
    InvalidPaystackWebhookSignature,
    PaystackGateway,
    PaystackInitializationError,
    PaystackPaymentService,
    PaystackServiceError,
)

DELIVERY_ID = "f33d9f9b-1a8e-4ad0-9e43-92e7f5bfedaa"
WEBHOOK_SECRET = "whsec_test_signing_secret"


class FakeGateway(PaystackGateway):
    def __init__(self) -> None:
        super().__init__("sk_test_example")
        self.initialization: dict[str, Any] = {}
        self.verification: dict[str, Any] = {
            "id": 456789,
            "status": "success",
            "amount": 70750,
            "currency": "NGN",
            "channel": "bank",
        }
        self.fail_initialization = False
        self.verification_calls = 0

    async def initialize_transaction(
        self,
        *,
        email: str,
        amount_kobo: int,
        reference: str,
        delivery_request_id: str,
        delivery_request_reference: str,
    ) -> dict[str, Any]:
        if self.fail_initialization:
            raise PaystackServiceError("provider unavailable")
        self.initialization = {
            "email": email,
            "amount_kobo": amount_kobo,
            "reference": reference,
            "delivery_request_id": delivery_request_id,
            "delivery_request_reference": delivery_request_reference,
        }
        return {
            "authorization_url": "https://checkout.paystack.com/example-session",
            "access_code": "example-access-code",
            "reference": reference,
        }

    async def verify_transaction(self, reference: str) -> dict[str, Any]:
        self.verification_calls += 1
        result = dict(self.verification)
        result["reference"] = reference
        return result


def make_delivery() -> DeliveryRequest:
    return DeliveryRequest(
        pickup=Location("chapel", "Chapel"),
        dropoff=Location("deborah", "Deborah"),
        price=PricingResult(Decimal("707.50"), "NGN"),
        customer_telegram_id=123456789,
        customer_telegram_username="test_customer",
    )


class FakeWebhookQueue:
    def __init__(self) -> None:
        self.events: dict[str, dict[str, Any]] = {}

    async def enqueue_event(self, **event: Any) -> dict[str, Any]:
        provider_event_id = event["provider_event_id"]
        duplicate = provider_event_id in self.events
        if not duplicate:
            self.events[provider_event_id] = event
        return {"id": provider_event_id, "duplicate": duplicate}


async def make_service(
    gateway: FakeGateway | None = None,
) -> tuple[
    PaystackPaymentService,
    FakeGateway,
    InMemoryPaymentRepository,
    InMemoryDeliveryRequestRepository,
    str,
]:
    provider = gateway or FakeGateway()
    payments = InMemoryPaymentRepository()
    deliveries = InMemoryDeliveryRequestRepository()
    webhook_queue = FakeWebhookQueue()
    saved_request = await deliveries.create(make_delivery())
    delivery_id = saved_request.id
    service = PaystackPaymentService(
        provider,
        payments,
        deliveries,
        webhook_secret=WEBHOOK_SECRET,
        legacy_webhook_secret="sk_test_example",
        webhook_repository=webhook_queue,
    )
    return service, provider, payments, deliveries, delivery_id


def signed_webhook(
    payload: dict[str, Any],
    *,
    timestamp: int = 1_800_000_000,
) -> tuple[bytes, dict[str, str]]:
    raw_body = json.dumps(payload, separators=(",", ":")).encode("utf-8")
    signed = str(timestamp).encode("ascii") + b"." + raw_body
    signature = hmac.new(
        WEBHOOK_SECRET.encode("utf-8"),
        signed,
        hashlib.sha512,
    ).hexdigest()
    return raw_body, {
        "Paystack-Signature": f"t={timestamp},v1=whk_test_id:{signature}",
    }


def test_webhook_intake_requires_paystack_verification_credentials() -> None:
    service = PaystackPaymentService(
        PaystackGateway(None),
        InMemoryPaymentRepository(),
        InMemoryDeliveryRequestRepository(),
        webhook_secret=WEBHOOK_SECRET,
    )

    assert service.webhook_is_configured is False


@pytest.mark.asyncio
async def test_delivery_reference_lookup_returns_customer_facing_code() -> None:
    service, _, _, _, delivery_id = await make_service()

    reference_code = await service.get_delivery_reference_code(delivery_id)

    assert re.fullmatch(r"ARK-[A-Z0-9]{4}", reference_code)


@pytest.mark.asyncio
async def test_start_checkout_converts_ngn_to_kobo_and_persists_pending_attempt() -> None:
    service, gateway, payments, _, delivery_id = await make_service()

    attempt = await service.start_checkout(delivery_id, "customer@example.com")

    assert attempt.status is PaymentStatus.PENDING
    assert attempt.delivery_request_id == delivery_id
    assert attempt.amount == Decimal("707.50")
    assert attempt.customer_email == "customer@example.com"
    assert attempt.checkout_url == "https://checkout.paystack.com/example-session"
    assert gateway.initialization["email"] == "customer@example.com"
    assert gateway.initialization["amount_kobo"] == 70750
    assert gateway.initialization["delivery_request_id"] == delivery_id
    assert re.fullmatch(
        r"ARK-[A-Z0-9]{4}",
        gateway.initialization["delivery_request_reference"],
    )
    assert attempt.provider_metadata["delivery_request_reference"] == (
        gateway.initialization["delivery_request_reference"]
    )
    assert re.fullmatch(r"arke-[0-9a-f]{32}", gateway.initialization["reference"])
    stored = await payments.get_by_reference(attempt.provider_reference)
    assert stored == attempt


@pytest.mark.asyncio
async def test_start_checkout_reuses_existing_pending_checkout_instead_of_creating_a_second():
    service, gateway, payments, _, delivery_id = await make_service()
    gateway.verification["status"] = "ongoing"
    previous = PaymentAttempt(
        delivery_request_id=delivery_id,
        provider_reference="arke-existing-pending-reference",
        amount=Decimal("707.50"),
    )
    await payments.create(previous)
    stored = await payments.update_status(
        previous.provider_reference,
        PaymentStatus.PENDING,
        checkout_url="https://checkout.paystack.com/existing-session",
    )
    assert stored is not None

    attempt = await service.start_checkout(delivery_id, "customer@example.com")

    assert attempt.provider_reference == previous.provider_reference
    assert attempt.checkout_url == "https://checkout.paystack.com/existing-session"
    assert gateway.initialization == {}


@pytest.mark.asyncio
async def test_failed_existing_checkout_is_closed_before_a_new_retry_is_created():
    service, gateway, payments, _, delivery_id = await make_service()
    gateway.verification["status"] = "failed"
    previous = PaymentAttempt(
        delivery_request_id=delivery_id,
        provider_reference="arke-failed-checkout-reference",
        amount=Decimal("707.50"),
    )
    await payments.create(previous)
    await payments.update_status(
        previous.provider_reference,
        PaymentStatus.PENDING,
        checkout_url="https://checkout.paystack.com/expired-session",
    )

    retried = await service.start_checkout(delivery_id, "customer@example.com")

    assert retried.provider_reference != previous.provider_reference
    assert retried.checkout_url == "https://checkout.paystack.com/example-session"
    assert gateway.initialization["reference"] == retried.provider_reference
    old_attempt = await payments.get_by_reference(previous.provider_reference)
    assert old_attempt is not None
    assert old_attempt.status is PaymentStatus.FAILED


@pytest.mark.asyncio
async def test_payment_status_check_marks_terminal_failed_attempt_before_retry():
    service, gateway, payments, _, delivery_id = await make_service()
    gateway.verification["status"] = "abandoned"
    previous = PaymentAttempt(
        delivery_request_id=delivery_id,
        provider_reference="arke-abandoned-checkout-reference",
        amount=Decimal("707.50"),
    )
    await payments.create(previous)

    queued = await service.reconcile_delivery_pending_attempts(delivery_id)

    assert queued is False
    stored = await payments.get_by_reference(previous.provider_reference)
    assert stored is not None
    assert stored.status is PaymentStatus.ABANDONED


@pytest.mark.asyncio
async def test_in_memory_repository_rejects_second_pending_attempt_for_one_delivery():
    service, _, payments, _, delivery_id = await make_service()
    del service
    first = PaymentAttempt(
        delivery_request_id=delivery_id,
        provider_reference="arke-first-pending-reference",
        amount=Decimal("707.50"),
    )
    second = PaymentAttempt(
        delivery_request_id=delivery_id,
        provider_reference="arke-second-pending-reference",
        amount=Decimal("707.50"),
    )
    await payments.create(first)

    with pytest.raises(PaymentCreationError, match="pending payment attempt already exists"):
        await payments.create(second)


@pytest.mark.asyncio
async def test_customer_payment_status_reconciliation_queues_success_without_new_checkout():
    service, gateway, payments, _, delivery_id = await make_service()
    await payments.create(
        PaymentAttempt(
            delivery_request_id=delivery_id,
            provider_reference="arke-check-status-reference",
            amount=Decimal("707.50"),
        )
    )

    queued = await service.reconcile_delivery_pending_attempts(delivery_id)

    assert queued is True
    assert gateway.initialization == {}
    assert "paystack:reconciliation:arke-check-status-reference" in (
        service._webhook_repository.events
    )


@pytest.mark.asyncio
async def test_start_checkout_rejects_invalid_email_without_creating_payment() -> None:
    service, _, payments, _, delivery_id = await make_service()

    with pytest.raises(PaystackInitializationError, match="valid email"):
        await service.start_checkout(delivery_id, "not-an-email")

    assert payments._payments == {}


@pytest.mark.asyncio
async def test_initialization_failure_marks_payment_attempt_failed() -> None:
    gateway = FakeGateway()
    gateway.fail_initialization = True
    service, _, payments, _, delivery_id = await make_service(gateway)

    with pytest.raises(PaystackInitializationError, match="try again"):
        await service.start_checkout(delivery_id, "customer@example.com")

    assert len(payments._payments) == 1
    attempt = next(iter(payments._payments.values()))
    assert attempt.status is PaymentStatus.INITIALIZATION_FAILED


@pytest.mark.asyncio
async def test_webhook_is_durably_queued_without_inline_payment_mutation() -> None:
    service, gateway, payments, deliveries, delivery_id = await make_service()
    await payments.create(
        PaymentAttempt(
            delivery_request_id=delivery_id,
            provider_reference="arke-webhook-reference",
            amount=Decimal("707.50"),
        )
    )
    raw_body, headers = signed_webhook(
        {
            "event": "charge.success",
            "data": {
                "reference": "arke-webhook-reference",
                "amount": 70750,
                "currency": "NGN",
            },
        }
    )

    result = await service.handle_webhook(raw_body, headers, now=1_800_000_000)

    stored_payment = await payments.get_by_reference("arke-webhook-reference")
    stored_delivery = await deliveries.get(delivery_id)
    assert result.duplicate is False
    assert stored_payment is not None and stored_payment.status is PaymentStatus.PENDING
    assert stored_delivery is not None
    assert stored_delivery.status is DeliveryRequestStatus.PENDING_PAYMENT
    assert gateway.verification_calls == 0
    assert len(service._webhook_repository.events) == 1


@pytest.mark.asyncio
async def test_duplicate_webhook_is_deduplicated_at_durable_intake() -> None:
    service, gateway, payments, _, delivery_id = await make_service()
    await payments.create(
        PaymentAttempt(
            delivery_request_id=delivery_id,
            provider_reference="arke-duplicate-reference",
            amount=Decimal("707.50"),
        )
    )
    raw_body, headers = signed_webhook(
        {
            "event": "charge.success",
            "data": {
                "reference": "arke-duplicate-reference",
                "amount": 70750,
                "currency": "NGN",
            },
        }
    )

    first = await service.handle_webhook(raw_body, headers, now=1_800_000_000)
    second = await service.handle_webhook(raw_body, headers, now=1_800_000_000)

    assert first.duplicate is False
    assert second.duplicate is True
    assert gateway.verification_calls == 0
    assert len(service._webhook_repository.events) == 1


@pytest.mark.asyncio
async def test_transaction_verification_rejects_a_mismatched_amount() -> None:
    service, gateway, payments, deliveries, delivery_id = await make_service()
    await payments.create(
        PaymentAttempt(
            delivery_request_id=delivery_id,
            provider_reference="arke-wrong-amount",
            amount=Decimal("707.50"),
        )
    )
    gateway.verification["amount"] = 100
    payment = await payments.get_by_reference("arke-wrong-amount")
    assert payment is not None

    with pytest.raises(PaystackServiceError, match="amount does not match"):
        await service._verify_successful_transaction("arke-wrong-amount", payment)

    stored_payment = await payments.get_by_reference("arke-wrong-amount")
    stored_delivery = await deliveries.get(delivery_id)
    assert stored_payment is not None and stored_payment.status is PaymentStatus.PENDING
    assert stored_delivery is not None
    assert stored_delivery.status is DeliveryRequestStatus.PENDING_PAYMENT
    assert payments._events == {}


@pytest.mark.asyncio
async def test_webhook_signature_rejects_invalid_and_stale_signatures() -> None:
    service, _, _, _, _ = await make_service()
    raw_body, headers = signed_webhook(
        {"event": "charge.success", "data": {}},
        timestamp=1_800_000_000,
    )

    with pytest.raises(InvalidPaystackWebhookSignature):
        await service.handle_webhook(
            raw_body,
            {"Paystack-Signature": "invalid"},
            now=1_800_000_000,
        )

    with pytest.raises(InvalidPaystackWebhookSignature):
        await service.handle_webhook(raw_body, headers, now=1_800_000_301)


@pytest.mark.asyncio
async def test_gateway_initialization_sends_required_checkout_parameters(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class FakeResponse:
        status = 200

        async def __aenter__(self) -> "FakeResponse":
            return self

        async def __aexit__(self, *_: object) -> None:
            return None

        async def json(self, *, content_type: str | None = None) -> dict[str, Any]:
            return {
                "status": True,
                "data": {
                    "authorization_url": "https://checkout.paystack.com/example",
                    "access_code": "access-code",
                    "reference": "arke-ref",
                },
            }

    class FakeSession:
        def __init__(self, **_: Any) -> None:
            self.request_args: dict[str, Any] = {}

        async def __aenter__(self) -> "FakeSession":
            return self

        async def __aexit__(self, *_: object) -> None:
            return None

        def request(self, method: str, url: str, **kwargs: Any) -> FakeResponse:
            self.request_args = {"method": method, "url": url, **kwargs}
            return FakeResponse()

    session = FakeSession()
    monkeypatch.setattr(
        "services.paystack_service.aiohttp.ClientSession",
        lambda **kwargs: session,
    )
    gateway = PaystackGateway("sk_test_example")

    await gateway.initialize_transaction(
        email="customer@example.com",
        amount_kobo=70750,
        reference="arke-ref",
        delivery_request_id=DELIVERY_ID,
        delivery_request_reference="ARK-7K3F",
    )

    request = session.request_args
    payload = request["json"]
    assert request["method"] == "POST"
    assert request["url"] == "https://api.paystack.co/transaction/initialize"
    assert request["headers"]["Authorization"] == "Bearer sk_test_example"
    assert payload["email"] == "customer@example.com"
    assert payload["amount"] == "70750"
    assert payload["channels"] == ["card", "bank_transfer"]
    assert payload["currency"] == "NGN"
    assert payload["reference"] == "arke-ref"
    assert json.loads(payload["metadata"]) == {
        "delivery_request_id": DELIVERY_ID,
        "delivery_request_reference": "ARK-7K3F",
    }
