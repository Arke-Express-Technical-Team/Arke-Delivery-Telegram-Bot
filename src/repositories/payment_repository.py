"""In-memory and Supabase-backed payment repositories."""
import uuid
from dataclasses import replace
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
from typing import Any

import aiohttp

from models.delivery import (
    PaymentAttempt,
    PaymentEvent,
    PaymentEventProcessingStatus,
    PaymentMethod,
    PaymentStatus,
)
from services.contracts import (
    PaymentCreationError,
    PaymentEventAlreadyRecordedError,
    PaymentEventRecordingError,
    PaymentRepository,
    PaymentRepositoryError,
    PaymentRetrievalError,
    PaymentStatusUpdateError,
)


def _utc_now() -> datetime:
    return datetime.now(UTC)


def _parse_datetime(value: Any) -> datetime | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value
    if not isinstance(value, str):
        raise ValueError("Expected a timestamp string.")
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def _validate_attempt(attempt: PaymentAttempt) -> None:
    if not attempt.delivery_request_id.strip():
        raise PaymentCreationError("A delivery request ID is required.")
    if not attempt.provider_reference.strip():
        raise PaymentCreationError("A provider reference is required.")
    try:
        amount = Decimal(str(attempt.amount))
    except (InvalidOperation, ValueError, TypeError) as exc:
        raise PaymentCreationError("A valid payment amount is required.") from exc
    if not amount.is_finite() or amount <= 0:
        raise PaymentCreationError("The payment amount must be greater than zero.")
    if attempt.currency != "NGN":
        raise PaymentCreationError("Only NGN payment attempts are supported.")
    if not isinstance(attempt.status, PaymentStatus):
        raise PaymentCreationError("The payment status is not supported.")
    if not isinstance(attempt.provider_metadata, dict):
        raise PaymentCreationError("Payment provider metadata must be a JSON object.")
    if attempt.customer_email is not None and not attempt.customer_email.strip():
        raise PaymentCreationError("A valid customer email is required.")
    if attempt.payment_method is not None and not isinstance(
        attempt.payment_method, PaymentMethod
    ):
        raise PaymentCreationError("The payment method is not supported.")


class InMemoryPaymentRepository(PaymentRepository):
    """In-memory implementation for isolated tests; data is not durable."""

    def __init__(self) -> None:
        self._payments: dict[str, PaymentAttempt] = {}
        self._events: dict[str, PaymentEvent] = {}
        self._provider_event_ids: set[str] = set()

    async def create(self, attempt: PaymentAttempt) -> str:
        _validate_attempt(attempt)
        if attempt.provider_reference in self._payments:
            raise PaymentCreationError("The provider reference already exists.")
        if attempt.status is PaymentStatus.PENDING and any(
            stored.delivery_request_id == attempt.delivery_request_id
            and stored.status is PaymentStatus.PENDING
            for stored in self._payments.values()
        ):
            raise PaymentCreationError(
                "A pending payment attempt already exists for this delivery request."
            )
        payment_id = str(uuid.uuid4())
        self._payments[attempt.provider_reference] = replace(attempt, id=payment_id)
        return payment_id

    async def get_by_reference(self, provider_reference: str) -> PaymentAttempt | None:
        return self._payments.get(provider_reference)

    async def mark_pending_terminal(
        self,
        provider_reference: str,
        status: PaymentStatus,
    ) -> PaymentAttempt | None:
        if status not in {PaymentStatus.FAILED, PaymentStatus.ABANDONED}:
            raise PaymentStatusUpdateError(
                "Only failed or abandoned statuses can close a pending attempt."
            )
        attempt = self._payments.get(provider_reference)
        if attempt is None or attempt.status is not PaymentStatus.PENDING:
            return None
        updated = replace(attempt, status=status, updated_at=_utc_now())
        self._payments[provider_reference] = updated
        return updated

    async def list_pending_for_delivery(self, delivery_request_id: str) -> list[PaymentAttempt]:
        return [
            p for p in self._payments.values()
            if p.delivery_request_id == delivery_request_id and p.status is PaymentStatus.PENDING
        ]

    async def update_status(
        self,
        provider_reference: str,
        status: PaymentStatus,
        *,
        payment_method: PaymentMethod | None = None,
        provider_transaction_id: str | None = None,
        provider_metadata: dict[str, Any] | None = None,
        checkout_url: str | None = None,
        paid_at: datetime | None = None,
    ) -> PaymentAttempt | None:
        if not isinstance(status, PaymentStatus):
            raise PaymentStatusUpdateError("A valid payment status is required.")
        attempt = await self.get_by_reference(provider_reference)
        if attempt is None:
            return None

        now = _utc_now()
        updates: dict[str, Any] = {
            "status": status,
            "updated_at": now,
        }
        if payment_method is not None:
            if not isinstance(payment_method, PaymentMethod):
                raise PaymentStatusUpdateError("A valid payment method is required.")
            updates["payment_method"] = payment_method
        if provider_transaction_id is not None:
            updates["provider_transaction_id"] = provider_transaction_id
        if provider_metadata is not None:
            updates["provider_metadata"] = provider_metadata
        if checkout_url is not None:
            updates["checkout_url"] = checkout_url
        if status is PaymentStatus.SUCCESS:
            updates["paid_at"] = paid_at or attempt.paid_at or now
        elif paid_at is not None:
            updates["paid_at"] = paid_at

        updated = replace(attempt, **updates)
        self._payments[provider_reference] = updated
        return updated

    async def record_processed_event(self, event: PaymentEvent) -> str:
        if not event.event_type.strip():
            raise PaymentEventRecordingError("A provider event type is required.")
        if event.provider_event_id and event.provider_event_id in self._provider_event_ids:
            raise PaymentEventAlreadyRecordedError(
                "The provider event has already been recorded."
            )

        now = _utc_now()
        payment = (
            await self.get_by_reference(event.payment_reference)
            if event.payment_reference is not None
            else None
        )
        event_id = str(uuid.uuid4())
        stored = replace(
            event,
            id=event_id,
            payment_id=payment.id if payment is not None else event.payment_id,
            processing_status=PaymentEventProcessingStatus.PROCESSED,
            received_at=event.received_at or now,
            processed_at=now,
        )
        self._events[event_id] = stored
        if event.provider_event_id:
            self._provider_event_ids.add(event.provider_event_id)
        return event_id


class SupabasePaymentRepository(PaymentRepository):
    """Persist payment attempts and processed events through Supabase REST.

    The service-role credential must remain server-side and must never be exposed
    to Telegram clients.
    """

    def __init__(self, supabase_url: str, service_role_key: str) -> None:
        self._rest_root = f"{supabase_url.rstrip('/')}/rest/v1"
        self._rpc_root = f"{self._rest_root}/rpc"
        self._service_role_key = service_role_key

    def _headers(self) -> dict[str, str]:
        return {
            "apikey": self._service_role_key,
            "Authorization": f"Bearer {self._service_role_key}",
            "Content-Type": "application/json",
            "Prefer": "return=representation",
        }

    async def mark_pending_terminal(
        self,
        provider_reference: str,
        status: PaymentStatus,
    ) -> PaymentAttempt | None:
        if status not in {PaymentStatus.FAILED, PaymentStatus.ABANDONED}:
            raise PaymentStatusUpdateError(
                "Only failed or abandoned statuses can close a pending attempt."
            )
        try:
            result = await self._request_rpc(
                "mark_pending_payment_attempt_terminal",
                {
                    "p_provider_reference": provider_reference,
                    "p_target_status": status.value,
                },
            )
            if result is None:
                return None
            if not isinstance(result, dict):
                raise PaymentRepositoryError(
                    "Supabase returned an invalid terminal payment update."
                )
            return self._from_record(result)
        except PaymentRepositoryError as exc:
            raise PaymentStatusUpdateError(str(exc)) from exc

    async def list_pending_for_delivery(self, delivery_request_id: str) -> list[PaymentAttempt]:
        rows = await self._request_rows("payments", "GET", params={
            "delivery_request_id": f"eq.{delivery_request_id}",
            "status": "eq.pending",
            "provider": "eq.paystack",
        })
        return [self._from_record(row) for row in rows]

    async def list_pending_for_reconciliation(
        self, after_reference: str | None = None, limit: int = 50
    ) -> list[PaymentAttempt]:
        """Page through pending attempts without skipping rows as statuses change."""
        params = {
            "status": "eq.pending",
            "provider": "eq.paystack",
            "order": "provider_reference.asc",
            "limit": str(limit),
        }
        if after_reference is not None:
            params["provider_reference"] = f"gt.{after_reference}"
        rows = await self._request_rows("payments", "GET", params=params)
        return [self._from_record(row) for row in rows]

    async def _request_rpc(
        self,
        function: str,
        payload: dict[str, Any],
    ) -> Any:
        try:
            timeout = aiohttp.ClientTimeout(total=15)
            async with aiohttp.ClientSession(timeout=timeout) as session:
                async with session.post(
                    f"{self._rpc_root}/{function}",
                    json=payload,
                    headers=self._headers(),
                ) as response:
                    if response.status != 200:
                        raise PaymentRepositoryError(
                            f"Supabase RPC {function} failed (HTTP {response.status})."
                        )
                    return await response.json()
        except PaymentRepositoryError:
            raise
        except (aiohttp.ClientError, TimeoutError, ValueError, TypeError, AttributeError) as exc:
            raise PaymentRepositoryError(
                f"Unable to execute Supabase RPC {function}."
            ) from exc

    async def _request_rows(
        self,
        resource: str,
        method: str,
        *,
        params: dict[str, str] | None = None,
        payload: dict[str, Any] | None = None,
    ) -> list[dict[str, Any]]:
        try:
            timeout = aiohttp.ClientTimeout(total=15)
            async with aiohttp.ClientSession(timeout=timeout) as session:
                async with session.request(
                    method,
                    f"{self._rest_root}/{resource}",
                    params=params,
                    json=payload,
                    headers=self._headers(),
                ) as response:
                    if response.status not in (200, 201):
                        raise PaymentRepositoryError(
                            f"Supabase rejected the payment operation (HTTP {response.status})."
                        )
                    rows = await response.json()
                    if not isinstance(rows, list) or any(
                        not isinstance(row, dict) for row in rows
                    ):
                        raise PaymentRepositoryError(
                            "Supabase returned an invalid payment response."
                        )
                    return rows
        except PaymentRepositoryError:
            raise
        except (aiohttp.ClientError, TimeoutError, ValueError, TypeError, AttributeError) as exc:
            raise PaymentRepositoryError(
                "Unable to communicate with Supabase for the payment operation."
            ) from exc

    @staticmethod
    def _to_record(attempt: PaymentAttempt) -> dict[str, Any]:
        _validate_attempt(attempt)
        record: dict[str, Any] = {
            "delivery_request_id": attempt.delivery_request_id,
            "provider": "paystack",
            "provider_reference": attempt.provider_reference,
            "provider_transaction_id": attempt.provider_transaction_id,
            "amount": str(Decimal(str(attempt.amount))),
            "currency": attempt.currency,
            "payment_method": (
                attempt.payment_method.value if attempt.payment_method is not None else None
            ),
            "status": attempt.status.value,
            "checkout_url": attempt.checkout_url,
            "provider_metadata": attempt.provider_metadata,
            "paid_at": attempt.paid_at.isoformat() if attempt.paid_at is not None else None,
        }
        if attempt.customer_email is not None:
            record["customer_email"] = attempt.customer_email
        return record

    @staticmethod
    def _from_record(row: dict[str, Any]) -> PaymentAttempt:
        try:
            metadata = row.get("provider_metadata") or {}
            if not isinstance(metadata, dict):
                raise ValueError("Provider metadata must be an object.")
            method_value = row.get("payment_method")
            return PaymentAttempt(
                delivery_request_id=str(row["delivery_request_id"]),
                provider_reference=str(row["provider_reference"]),
                amount=Decimal(str(row["amount"])),
                payment_method=PaymentMethod(method_value) if method_value else None,
                currency=str(row["currency"]),
                status=PaymentStatus(row["status"]),
                provider_transaction_id=row.get("provider_transaction_id"),
                checkout_url=row.get("checkout_url"),
                provider_metadata=metadata,
                id=str(row["id"]) if row.get("id") is not None else None,
                paid_at=_parse_datetime(row.get("paid_at")),
                created_at=_parse_datetime(row.get("created_at")),
                updated_at=_parse_datetime(row.get("updated_at")),
                customer_email=row.get("customer_email"),
            )
        except (KeyError, ValueError, TypeError, InvalidOperation) as exc:
            raise PaymentRepositoryError(
                "Supabase returned an incomplete or invalid payment attempt."
            ) from exc

    async def create(self, attempt: PaymentAttempt) -> str:
        try:
            rows = await self._request_rows(
                "payments",
                "POST",
                payload=self._to_record(attempt),
            )
            if not rows or not rows[0].get("id"):
                raise PaymentRepositoryError(
                    "Supabase did not return a payment attempt identifier."
                )
            return str(rows[0]["id"])
        except PaymentCreationError:
            raise
        except PaymentRepositoryError as exc:
            raise PaymentCreationError(str(exc)) from exc

    async def get_by_reference(self, provider_reference: str) -> PaymentAttempt | None:
        try:
            rows = await self._request_rows(
                "payments",
                "GET",
                params={
                    "provider_reference": f"eq.{provider_reference}",
                    "select": "*",
                },
            )
            if not rows:
                return None
            if len(rows) != 1:
                raise PaymentRepositoryError(
                    "Supabase returned multiple attempts for a unique provider reference."
                )
            return self._from_record(rows[0])
        except PaymentRepositoryError as exc:
            raise PaymentRetrievalError(str(exc)) from exc

    async def update_status(
        self,
        provider_reference: str,
        status: PaymentStatus,
        *,
        payment_method: PaymentMethod | None = None,
        provider_transaction_id: str | None = None,
        provider_metadata: dict[str, Any] | None = None,
        checkout_url: str | None = None,
        paid_at: datetime | None = None,
    ) -> PaymentAttempt | None:
        if not isinstance(status, PaymentStatus):
            raise PaymentStatusUpdateError("A valid payment status is required.")
        payload: dict[str, Any] = {
            "status": status.value,
            "updated_at": _utc_now().isoformat(),
        }
        if payment_method is not None:
            if not isinstance(payment_method, PaymentMethod):
                raise PaymentStatusUpdateError("A valid payment method is required.")
            payload["payment_method"] = payment_method.value
        if provider_transaction_id is not None:
            payload["provider_transaction_id"] = provider_transaction_id
        if provider_metadata is not None:
            payload["provider_metadata"] = provider_metadata
        if checkout_url is not None:
            payload["checkout_url"] = checkout_url
        if status is PaymentStatus.SUCCESS:
            payload["paid_at"] = (paid_at or _utc_now()).isoformat()
        elif paid_at is not None:
            payload["paid_at"] = paid_at.isoformat()

        try:
            rows = await self._request_rows(
                "payments",
                "PATCH",
                params={
                    "provider_reference": f"eq.{provider_reference}",
                    "select": "*",
                },
                payload=payload,
            )
            if not rows:
                return None
            if len(rows) != 1:
                raise PaymentRepositoryError(
                    "Supabase updated multiple attempts for a unique provider reference."
                )
            return self._from_record(rows[0])
        except PaymentRepositoryError as exc:
            raise PaymentStatusUpdateError(str(exc)) from exc

    async def record_processed_event(self, event: PaymentEvent) -> str:
        if not event.event_type.strip():
            raise PaymentEventRecordingError("A provider event type is required.")

        try:
            payment_id = event.payment_id
            if event.payment_reference is not None:
                payments = await self._request_rows(
                    "payments",
                    "GET",
                    params={
                        "provider_reference": f"eq.{event.payment_reference}",
                        "select": "id",
                    },
                )
                if len(payments) > 1:
                    raise PaymentRepositoryError(
                        "Supabase returned multiple payments for a unique provider reference."
                    )
                if payments:
                    payment_id = str(payments[0]["id"])

            now = _utc_now()
            payload: dict[str, Any] = {
                "payment_id": payment_id,
                "provider": "paystack",
                "provider_event_id": event.provider_event_id,
                "event_type": event.event_type,
                "payload": event.payload,
                "processing_status": PaymentEventProcessingStatus.PROCESSED.value,
                "received_at": (event.received_at or now).isoformat(),
                "processed_at": now.isoformat(),
            }
            try:
                rows = await self._request_rows(
                    "payment_events",
                    "POST",
                    payload=payload,
                )
            except PaymentRepositoryError as exc:
                if "HTTP 409" in str(exc):
                    raise PaymentEventAlreadyRecordedError(
                        "The provider event has already been recorded (HTTP 409)."
                    ) from exc
                raise
            if not rows or not rows[0].get("id"):
                raise PaymentRepositoryError(
                    "Supabase did not return a payment event identifier."
                )
            return str(rows[0]["id"])
        except PaymentEventAlreadyRecordedError:
            raise
        except PaymentEventRecordingError:
            raise
        except PaymentRepositoryError as exc:
            raise PaymentEventRecordingError(str(exc)) from exc
