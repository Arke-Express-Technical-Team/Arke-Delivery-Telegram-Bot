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
    PaymentMethod,
    PaymentStatus,
    PricingResult,
)
from repositories.delivery_request_repository import InMemoryDeliveryRequestRepository
from repositories.payment_repository import InMemoryPaymentRepository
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
    ) -> dict[str, Any]:
        if self.fail_initialization:
            raise PaystackServiceError("provider unavailable")
        self.initialization = {
            "email": email,
            "amount_kobo": amount_kobo,
            "reference": reference,
            "delivery_request_id": delivery_request_id,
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
    delivery_id = await deliveries.create(make_delivery())
    service = PaystackPaymentService(
        provider,
        payments,
        deliveries,
        webhook_secret=WEBHOOK_SECRET,
        legacy_webhook_secret="sk_test_example",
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
    assert re.fullmatch(r"arke-[0-9a-f]{32}", gateway.initialization["reference"])
    stored = await payments.get_by_reference(attempt.provider_reference)
    assert stored == attempt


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
async def test_success_webhook_verifies_amount_and_marks_request_paid_only() -> None:
    service, gateway, payments, deliveries, delivery_id = await make_service()
    payment_id = await payments.create(
        PaymentAttempt(
            delivery_request_id=delivery_id,
            provider_reference="arke-webhook-reference",
            amount=Decimal("707.50"),
            customer_email="customer@example.com",
        )
    )
    raw_body, headers = signed_webhook(
        {
            "event": "charge.success",
            "data": {
                "id": 456789,
                "reference": "arke-webhook-reference",
                "status": "success",
                "amount": 70750,
                "currency": "NGN",
            },
        }
    )

    result = await service.handle_webhook(raw_body, headers, now=1_800_000_000)

    stored_payment = await payments.get_by_reference("arke-webhook-reference")
    stored_delivery = await deliveries.get(delivery_id)
    assert result.delivery_request_id == delivery_id
    assert result.customer_telegram_id == 123456789
    assert stored_payment is not None
    assert stored_payment.id == payment_id
    assert stored_payment.status is PaymentStatus.SUCCESS
    assert stored_payment.provider_transaction_id == "456789"
    assert stored_payment.provider_metadata["channel"] == "bank"
    assert stored_payment.payment_method is PaymentMethod.BANK_TRANSFER
    assert stored_payment.paid_at is not None
    assert stored_delivery is not None
    assert stored_delivery.status is DeliveryRequestStatus.PAID
    assert stored_delivery.status is not DeliveryRequestStatus.ACCEPTED
    assert gateway.verification_calls == 1
    assert len(payments._events) == 1


@pytest.mark.asyncio
async def test_duplicate_webhook_does_not_repeat_telegram_notification() -> None:
    service, _, payments, _, delivery_id = await make_service()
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
                "status": "success",
                "amount": 70750,
                "currency": "NGN",
            },
        }
    )

    first = await service.handle_webhook(raw_body, headers, now=1_800_000_000)
    second = await service.handle_webhook(raw_body, headers, now=1_800_000_000)

    assert first.customer_telegram_id == 123456789
    assert second.duplicate is True
    assert second.customer_telegram_id is None
    assert len(payments._events) == 1


@pytest.mark.asyncio
async def test_success_webhook_rejects_a_mismatched_amount() -> None:
    service, gateway, payments, deliveries, delivery_id = await make_service()
    await payments.create(
        PaymentAttempt(
            delivery_request_id=delivery_id,
            provider_reference="arke-wrong-amount",
            amount=Decimal("707.50"),
        )
    )
    gateway.verification["amount"] = 100
    raw_body, headers = signed_webhook(
        {"event": "charge.success", "data": {"reference": "arke-wrong-amount"}}
    )

    with pytest.raises(PaystackServiceError, match="amount does not match"):
        await service.handle_webhook(raw_body, headers, now=1_800_000_000)

    attempt = await payments.get_by_reference("arke-wrong-amount")
    delivery = await deliveries.get(delivery_id)
    assert attempt is not None
    assert attempt.status is PaymentStatus.PENDING
    assert delivery is not None
    assert delivery.status is DeliveryRequestStatus.PENDING_PAYMENT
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
    assert json.loads(payload["metadata"]) == {"delivery_request_id": DELIVERY_ID}
