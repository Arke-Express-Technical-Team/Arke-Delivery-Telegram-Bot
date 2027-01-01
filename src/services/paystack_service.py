"""Paystack hosted-checkout initialization and verified webhook processing."""
import hashlib
import hmac
import json
import logging
import re
import time
import uuid
from collections.abc import Mapping
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Any
from urllib.parse import quote, urlsplit

import aiohttp

from models.delivery import (
    DeliveryRequest,
    DeliveryRequestStatus,
    PaymentAttempt,
    PaymentStatus,
)
from services.contracts import (
    DeliveryRequestRepository,
    DeliveryRequestRepositoryError,
    PaymentCreationError,
    PaymentRepository,
    PaymentRepositoryError,
)

logger = logging.getLogger(__name__)
PAYSTACK_API_ROOT = "https://api.paystack.co"
PAYMENT_CHANNELS = ["card", "bank_transfer"]
EMAIL_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
SIGNATURE_TOLERANCE_SECONDS = 300


class PaystackServiceError(Exception):
    """Base error for Paystack integration operations."""


class PaystackNotConfiguredError(PaystackServiceError):
    """Raised when required Paystack credentials are not configured."""


class PaystackInitializationError(PaystackServiceError):
    """Raised when a hosted checkout cannot be initialized."""


class InvalidPaystackWebhookSignature(PaystackServiceError):
    """Raised when a webhook signature is missing, invalid, or stale."""


class InvalidPaystackWebhookPayload(PaystackServiceError):
    """Raised when a webhook body is malformed."""


class PaystackVerificationError(PaystackServiceError):
    """Raised when a successful provider transaction cannot be verified."""


@dataclass(frozen=True, slots=True)
class PaystackWebhookResult:
    """Effects of a verified webhook that may be used for a Telegram notification."""

    delivery_request_id: str | None = None
    customer_telegram_id: int | None = None
    duplicate: bool = False


def is_valid_email(value: str) -> bool:
    """Apply a conservative format check before sending the address to Paystack."""
    normalized = value.strip()
    return len(normalized) <= 254 and EMAIL_PATTERN.fullmatch(normalized) is not None


class PaystackGateway:
    """Small HTTP client for Paystack's server-side Transactions API."""

    def __init__(self, secret_key: str | None) -> None:
        self._secret_key = secret_key.strip() if secret_key else None

    @property
    def is_configured(self) -> bool:
        return bool(self._secret_key)

    async def initialize_transaction(
        self,
        *,
        email: str,
        amount_kobo: int,
        reference: str,
        delivery_request_id: str,
        delivery_request_reference: str,
    ) -> dict[str, Any]:
        if not self.is_configured:
            raise PaystackNotConfiguredError("Paystack is not configured.")
        payload = {
            "email": email,
            "amount": str(amount_kobo),
            "channels": PAYMENT_CHANNELS,
            "currency": "NGN",
            "reference": reference,
            "metadata": json.dumps(
                {
                    "delivery_request_id": delivery_request_id,
                    "delivery_request_reference": delivery_request_reference,
                },
                separators=(",", ":"),
            ),
        }
        return await self._request("POST", "/transaction/initialize", payload=payload)

    async def verify_transaction(self, reference: str) -> dict[str, Any]:
        if not self.is_configured:
            raise PaystackNotConfiguredError("Paystack is not configured.")
        return await self._request(
            "GET",
            f"/transaction/verify/{quote(reference, safe='')}",
        )

    async def _request(
        self,
        method: str,
        path: str,
        *,
        payload: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        if not self._secret_key:
            raise PaystackNotConfiguredError("Paystack is not configured.")
        try:
            timeout = aiohttp.ClientTimeout(total=20)
            async with aiohttp.ClientSession(timeout=timeout) as session:
                async with session.request(
                    method,
                    f"{PAYSTACK_API_ROOT}{path}",
                    json=payload,
                    headers={
                        "Authorization": f"Bearer {self._secret_key}",
                        "Content-Type": "application/json",
                    },
                ) as response:
                    body = await response.json(content_type=None)
                    if response.status != 200 or not isinstance(body, dict):
                        raise PaystackServiceError(
                            f"Paystack API returned HTTP {response.status}."
                        )
                    if body.get("status") is not True or not isinstance(body.get("data"), dict):
                        raise PaystackServiceError("Paystack did not confirm the API operation.")
                    return body["data"]
        except PaystackServiceError:
            raise
        except (aiohttp.ClientError, TimeoutError, ValueError, TypeError) as exc:
            raise PaystackServiceError("Unable to communicate with Paystack.") from exc


class PaystackPaymentService:
    """Coordinates Paystack with the existing delivery and payment repositories."""

    def __init__(
        self,
        gateway: PaystackGateway,
        payment_repository: PaymentRepository,
        delivery_request_repository: DeliveryRequestRepository,
        *,
        webhook_secret: str | None = None,
        legacy_webhook_secret: str | None = None,
        webhook_repository: Any | None = None,
    ) -> None:
        self._gateway = gateway
        self._payments = payment_repository
        self._deliveries = delivery_request_repository
        self._webhook_secret = webhook_secret.strip() if webhook_secret else None
        self._legacy_webhook_secret = (
            legacy_webhook_secret.strip() if legacy_webhook_secret else None
        )
        self._webhook_repository = webhook_repository

    @property
    def is_configured(self) -> bool:
        return self._gateway.is_configured

    async def get_delivery_reference_code(self, delivery_request_id: str) -> str:
        """Resolve the customer-facing reference for an internal request UUID."""
        try:
            delivery = await self._deliveries.get(delivery_request_id)
        except DeliveryRequestRepositoryError as exc:
            raise PaystackServiceError(
                "The delivery request reference could not be loaded."
            ) from exc
        if delivery is None or not delivery.reference_code:
            raise PaystackServiceError(
                "The delivery request has no human-readable reference."
            )
        return delivery.reference_code

    async def get_delivery_request_for_notification(
        self,
        delivery_request_id: str,
    ) -> DeliveryRequest:
        """Load persisted delivery details for a paid-request admin notification."""
        try:
            delivery = await self._deliveries.get(delivery_request_id)
        except DeliveryRequestRepositoryError as exc:
            raise PaystackServiceError(
                "The delivery request details could not be loaded for notification."
            ) from exc
        if delivery is None or not delivery.reference_code:
            raise PaystackServiceError(
                "The delivery request details are unavailable for notification."
            )
        return delivery

    @property
    def webhook_is_configured(self) -> bool:
        # Intake must not acknowledge charge.success events that this process
        # cannot subsequently verify against Paystack.
        return self.is_configured and bool(
            self._webhook_secret or self._legacy_webhook_secret
        )

    async def _close_pending_attempt(
        self,
        provider_reference: str,
        terminal_status: PaymentStatus,
    ) -> PaymentAttempt:
        """Close a failed/abandoned attempt without overwriting a concurrent success."""
        updated = await self._payments.mark_pending_terminal(
            provider_reference,
            terminal_status,
        )
        if updated is not None:
            return updated
        current = await self._payments.get_by_reference(provider_reference)
        if current is None or current.status is PaymentStatus.PENDING:
            raise PaystackVerificationError(
                "The payment attempt changed while its provider status was being checked."
            )
        return current

    async def start_checkout(self, delivery_request_id: str, email: str) -> PaymentAttempt:
        """Create a pending attempt, initialize Paystack, then return its hosted URL."""
        if not self.is_configured:
            raise PaystackNotConfiguredError("Paystack is not configured.")
        normalized_email = email.strip()
        if not is_valid_email(normalized_email):
            raise PaystackInitializationError("A valid email address is required.")

        try:
            delivery = await self._deliveries.get(delivery_request_id)
        except DeliveryRequestRepositoryError as exc:
            raise PaystackInitializationError("The delivery request could not be loaded.") from exc
        if delivery is None:
            raise PaystackInitializationError("The delivery request does not exist.")
        if delivery.status is not DeliveryRequestStatus.PENDING_PAYMENT:
            raise PaystackInitializationError("This delivery request is not awaiting payment.")
        if not delivery.reference_code:
            raise PaystackInitializationError(
                "The delivery request has no human-readable reference."
            )

        # A previous checkout may have succeeded while its webhook was delayed.
        # Check before issuing another payable reference for the same request.
        try:
            pending = await self._payments.list_pending_for_delivery(delivery_request_id)
            if len(pending) > 1:
                raise PaystackInitializationError(
                    "More than one pending checkout exists for this request. "
                    "Contact support before retrying."
                )
            for previous in pending:
                transaction = await self._gateway.verify_transaction(previous.provider_reference)
                if transaction.get("reference") != previous.provider_reference:
                    raise PaystackVerificationError(
                        "The previous checkout reference could not be verified."
                    )
                provider_status = transaction.get("status")
                if provider_status == "success":
                    await self.reconcile_pending_attempt(previous)
                    raise PaystackInitializationError(
                        "Your payment was received and is being confirmed. Please wait."
                    )
                if provider_status in {"failed", "abandoned"}:
                    terminal_status = (
                        PaymentStatus.FAILED
                        if provider_status == "failed"
                        else PaymentStatus.ABANDONED
                    )
                    closed = await self._close_pending_attempt(
                        previous.provider_reference,
                        terminal_status,
                    )
                    if closed.status is PaymentStatus.SUCCESS:
                        raise PaystackInitializationError(
                            "Your payment was confirmed while this checkout was being checked. "
                            "Please do not pay again."
                        )
                    if closed.status not in {
                        PaymentStatus.FAILED,
                        PaymentStatus.ABANDONED,
                    }:
                        raise PaystackInitializationError(
                            "The previous payment attempt could not be closed safely."
                        )
                    continue
                if previous.checkout_url:
                    return previous
                raise PaystackInitializationError(
                    "A previous checkout is being prepared. Please try again shortly."
                )
        except PaystackInitializationError:
            raise
        except (PaystackServiceError, PaymentRepositoryError) as exc:
            raise PaystackInitializationError(
                "We could not check your previous payment. Please try again shortly."
            ) from exc

        try:
            amount = Decimal(str(delivery.price.amount))
            if not amount.is_finite() or amount <= 0:
                raise ValueError("Invalid amount.")
            if amount != amount.quantize(Decimal("0.01")):
                raise ValueError("NGN amounts must have at most two decimal places.")
            if delivery.price.currency != "NGN":
                raise ValueError("Only NGN payments are supported.")
            amount_kobo = int(amount * 100)
        except (InvalidOperation, ValueError, TypeError) as exc:
            raise PaystackInitializationError("The delivery price is invalid.") from exc

        reference = f"arke-{uuid.uuid4().hex}"
        attempt = PaymentAttempt(
            delivery_request_id=delivery_request_id,
            provider_reference=reference,
            amount=amount,
            currency="NGN",
            customer_email=normalized_email,
            provider_metadata={
                "delivery_request_id": delivery_request_id,
                "delivery_request_reference": delivery.reference_code,
            },
        )
        try:
            await self._payments.create(attempt)
        except (PaymentCreationError, PaymentRepositoryError) as exc:
            # A concurrent retry may have inserted the unique pending attempt.
            # Reuse its checkout URL; never initialize a second payable reference.
            try:
                concurrent_pending = await self._payments.list_pending_for_delivery(
                    delivery_request_id
                )
            except PaymentRepositoryError as lookup_error:
                raise PaystackInitializationError(
                    "The existing payment attempt could not be checked. Please try again shortly."
                ) from lookup_error
            if len(concurrent_pending) == 1:
                existing = concurrent_pending[0]
                if existing.checkout_url:
                    return existing
                raise PaystackInitializationError(
                    "A previous checkout is being prepared. Please try again shortly."
                ) from exc
            raise PaystackInitializationError(
                "The payment attempt could not be saved."
            ) from exc

        try:
            initialized = await self._gateway.initialize_transaction(
                email=normalized_email,
                amount_kobo=amount_kobo,
                reference=reference,
                delivery_request_id=delivery_request_id,
                delivery_request_reference=delivery.reference_code,
            )
            authorization_url = initialized.get("authorization_url")
            returned_reference = initialized.get("reference")
            try:
                parsed_url = (
                    urlsplit(authorization_url)
                    if isinstance(authorization_url, str)
                    else None
                )
            except ValueError as exc:
                raise PaystackServiceError(
                    "Paystack returned an invalid checkout URL."
                ) from exc
            if (
                returned_reference != reference
                or parsed_url is None
                or parsed_url.scheme != "https"
                or parsed_url.hostname != "checkout.paystack.com"
            ):
                raise PaystackServiceError(
                    "Paystack returned an invalid checkout session."
                )

            metadata = {
                "delivery_request_id": delivery_request_id,
                "delivery_request_reference": delivery.reference_code,
                "access_code": initialized.get("access_code"),
            }
            updated = await self._payments.update_status(
                reference,
                PaymentStatus.PENDING,
                provider_metadata=metadata,
                checkout_url=authorization_url,
            )
            if updated is None:
                raise PaystackInitializationError(
                    "The payment attempt could not be updated."
                )
            return updated
        except (PaystackServiceError, PaymentRepositoryError) as exc:
            await self._mark_initialization_failed(reference)
            raise PaystackInitializationError(
                "We could not start Paystack checkout. Please try again."
            ) from exc

    async def _mark_initialization_failed(self, reference: str) -> None:
        try:
            await self._payments.update_status(
                reference,
                PaymentStatus.INITIALIZATION_FAILED,
            )
        except PaymentRepositoryError:
            logger.exception("Could not mark Paystack initialization attempt as failed")

    async def enqueue_webhook(
        self,
        raw_body: bytes,
        headers: Mapping[str, str],
        *,
        now: int | None = None,
    ) -> PaystackWebhookResult:
        """Verify the request signature and durably enqueue it before acknowledging."""
        if not self.webhook_is_configured:
            raise PaystackNotConfiguredError("Paystack webhook verification is not configured.")
        if self._webhook_repository is None:
            raise PaystackNotConfiguredError("The durable webhook queue is not configured.")
        if not self._verify_signature(raw_body, headers, now=now):
            raise InvalidPaystackWebhookSignature("The Paystack webhook signature is invalid.")

        try:
            payload = json.loads(raw_body)
        except (json.JSONDecodeError, UnicodeDecodeError, TypeError) as exc:
            raise InvalidPaystackWebhookPayload("The webhook body is not valid JSON.") from exc
        if not isinstance(payload, dict):
            raise InvalidPaystackWebhookPayload("The webhook body must be a JSON object.")
        event_type = payload.get("event")
        data = payload.get("data")
        if (
            not isinstance(event_type, str)
            or not event_type.strip()
            or not isinstance(data, dict)
        ):
            raise InvalidPaystackWebhookPayload("The webhook event is incomplete.")

        reference_value = data.get("reference")
        reference = reference_value if isinstance(reference_value, str) else None
        provider_event_id = f"paystack:{hashlib.sha256(raw_body).hexdigest()}"
        queued = await self._webhook_repository.enqueue_event(
            provider_event_id=provider_event_id,
            event_type=event_type,
            payment_reference=reference,
            payload=payload,
        )
        return PaystackWebhookResult(duplicate=bool(queued.get("duplicate")))

    async def handle_webhook(
        self,
        raw_body: bytes,
        headers: Mapping[str, str],
        *,
        now: int | None = None,
    ) -> PaystackWebhookResult:
        """Backward-compatible alias: webhook requests are always queued, never processed inline."""
        return await self.enqueue_webhook(raw_body, headers, now=now)

    async def reconcile_pending_attempt(self, payment: PaymentAttempt) -> None:
        """Queue a verified success when the provider webhook has not arrived."""
        if self._webhook_repository is None:
            raise PaystackNotConfiguredError("The durable webhook queue is not configured.")
        reference = payment.provider_reference
        transaction = await self._gateway.verify_transaction(reference)
        if transaction.get("status") != "success":
            return
        await self._verify_successful_transaction(reference, payment)
        await self._webhook_repository.enqueue_event(
            provider_event_id=f"paystack:reconciliation:{reference}",
            event_type="charge.success",
            payment_reference=reference,
            payload={"event": "charge.success", "data": {"reference": reference}},
        )

    async def reconcile_delivery_pending_attempts(
        self,
        delivery_request_id: str,
    ) -> bool:
        """Verify existing pending attempts and enqueue success without starting checkout."""
        if self._webhook_repository is None:
            raise PaystackNotConfiguredError("The durable webhook queue is not configured.")
        try:
            attempts = await self._payments.list_pending_for_delivery(delivery_request_id)
            if len(attempts) > 1:
                raise PaystackVerificationError(
                    "Multiple pending attempts require support review before retry."
                )
            queued = False
            for attempt in attempts:
                verified = await self._gateway.verify_transaction(attempt.provider_reference)
                if verified.get("reference") != attempt.provider_reference:
                    raise PaystackVerificationError(
                        "The verified transaction reference does not match."
                    )
                provider_status = verified.get("status")
                if provider_status in {"failed", "abandoned"}:
                    terminal_status = (
                        PaymentStatus.FAILED
                        if provider_status == "failed"
                        else PaymentStatus.ABANDONED
                    )
                    closed = await self._close_pending_attempt(
                        attempt.provider_reference,
                        terminal_status,
                    )
                    if closed.status is PaymentStatus.SUCCESS:
                        queued = True
                        continue
                    if closed.status not in {
                        PaymentStatus.FAILED,
                        PaymentStatus.ABANDONED,
                    }:
                        raise PaystackVerificationError(
                            "The previous payment attempt could not be closed safely."
                        )
                    continue
                if provider_status != "success":
                    continue
                if verified.get("currency") != attempt.currency or attempt.currency != "NGN":
                    raise PaystackVerificationError(
                        "The verified transaction currency does not match."
                    )
                amount_value = verified.get("amount")
                if isinstance(amount_value, bool) or not isinstance(amount_value, (int, str)):
                    raise PaystackVerificationError(
                        "The verified transaction amount is invalid."
                    )
                try:
                    if int(amount_value) != int(attempt.amount * 100):
                        raise PaystackVerificationError(
                            "The verified transaction amount does not match."
                        )
                except (TypeError, ValueError, InvalidOperation) as exc:
                    raise PaystackVerificationError(
                        "The verified transaction amount is invalid."
                    ) from exc
                await self._webhook_repository.enqueue_event(
                    provider_event_id=f"paystack:reconciliation:{attempt.provider_reference}",
                    event_type="charge.success",
                    payment_reference=attempt.provider_reference,
                    payload={
                        "event": "charge.success",
                        "data": {"reference": attempt.provider_reference},
                    },
                )
                queued = True
            return queued
        except (PaystackServiceError, PaymentRepositoryError) as exc:
            if isinstance(exc, PaystackVerificationError):
                raise
            raise PaystackVerificationError(
                "The existing payment attempt could not be verified."
            ) from exc

    async def _verify_successful_transaction(
        self,
        reference: str,
        payment: PaymentAttempt,
    ) -> dict[str, Any]:
        try:
            verified = await self._gateway.verify_transaction(reference)
        except PaystackServiceError as exc:
            raise PaystackVerificationError(
                "Paystack could not verify the transaction."
            ) from exc

        if verified.get("status") != "success" or verified.get("reference") != reference:
            raise PaystackVerificationError("The Paystack transaction is not successful.")
        if verified.get("currency") != payment.currency or payment.currency != "NGN":
            raise PaystackVerificationError("The Paystack transaction currency does not match.")
        amount_value = verified.get("amount")
        if isinstance(amount_value, bool) or not isinstance(amount_value, (int, str)):
            raise PaystackVerificationError("The Paystack transaction amount is invalid.")
        try:
            verified_amount = int(amount_value)
            expected_amount = int(payment.amount * 100)
        except (TypeError, ValueError, InvalidOperation) as exc:
            raise PaystackVerificationError("The Paystack transaction amount is invalid.") from exc
        if verified_amount != expected_amount:
            raise PaystackVerificationError("The Paystack transaction amount does not match.")
        return verified

    def _verify_signature(
        self,
        raw_body: bytes,
        headers: Mapping[str, str],
        *,
        now: int | None = None,
    ) -> bool:
        normalized_headers = {key.lower(): value for key, value in headers.items()}
        current_time = int(time.time()) if now is None else now
        modern_header = normalized_headers.get("paystack-signature")
        if modern_header is not None:
            if not self._webhook_secret:
                return False
            timestamp: str | None = None
            signatures: list[str] = []
            for entry in modern_header.split(","):
                key, separator, value = entry.strip().partition("=")
                if not separator:
                    continue
                if key == "t":
                    if timestamp is not None or not value.isdigit():
                        return False
                    timestamp = value
                elif key == "v1":
                    _, separator, signature = value.partition(":")
                    if separator and re.fullmatch(r"[0-9a-f]{128}", signature):
                        signatures.append(signature)
            if timestamp is None or not signatures:
                return False
            timestamp_value = int(timestamp)
            if abs(current_time - timestamp_value) > SIGNATURE_TOLERANCE_SECONDS:
                return False
            signed_content = timestamp.encode("ascii") + b"." + raw_body
            expected = hmac.new(
                self._webhook_secret.encode("utf-8"),
                signed_content,
                hashlib.sha512,
            ).hexdigest()
            return any(hmac.compare_digest(expected, signature) for signature in signatures)

        legacy_signature = normalized_headers.get("x-paystack-signature")
        if legacy_signature is None or not self._legacy_webhook_secret:
            return False
        if not re.fullmatch(r"[0-9a-f]{128}", legacy_signature):
            return False
        expected = hmac.new(
            self._legacy_webhook_secret.encode("utf-8"),
            raw_body,
            hashlib.sha512,
        ).hexdigest()
        return hmac.compare_digest(expected, legacy_signature)
