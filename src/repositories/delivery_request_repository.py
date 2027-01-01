"""In-memory and Supabase-backed delivery request repositories."""

import asyncio
import uuid
from dataclasses import replace
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
from typing import Any

import aiohttp

from models.delivery import (
    ALLOWED_DELIVERY_STATUS_TRANSITIONS,
    AdminDeliveryRequest,
    AdminDeliveryRequestPage,
    CourierDeliveryRequest,
    CourierDeliveryRequestPage,
    CustomerDeliveryRequest,
    CustomerDeliveryRequestPage,
    DeliveryRequest,
    DeliveryRequestStatus,
    Location,
    LocationCategory,
    PaidDeliveryRequestPage,
    PaymentStatus,
    PricingResult,
    SavedDeliveryRequest,
)
from services.contracts import (
    DeliveryRequestRepository,
    DeliveryRequestRepositoryError,
    DeliveryRequestRetrievalError,
    DeliveryRequestSaveError,
    DeliveryRequestStatusUpdateError,
)
from utils.request_reference import generate_request_reference


def _validate_customer_identity(request: DeliveryRequest) -> None:
    if request.customer_telegram_id is None or request.customer_telegram_id <= 0:
        raise DeliveryRequestSaveError(
            "A valid Telegram customer ID is required to save a delivery request."
        )


def _validate_idempotency_key(idempotency_key: str | None) -> None:
    if idempotency_key is not None and (
        not idempotency_key.strip() or len(idempotency_key) > 128
    ):
        raise DeliveryRequestSaveError("A valid delivery confirmation key is required.")


def _validate_operation_key(idempotency_key: str) -> None:
    if (
        not isinstance(idempotency_key, str)
        or not idempotency_key.strip()
        or len(idempotency_key) > 128
    ):
        raise DeliveryRequestStatusUpdateError("A valid operation idempotency key is required.")


def _validate_operation_reason(reason: str) -> str:
    if not isinstance(reason, str) or not 3 <= len(reason.strip()) <= 500:
        raise DeliveryRequestStatusUpdateError("A reason between 3 and 500 characters is required.")
    return reason.strip()


def _parse_datetime(value: Any) -> datetime:
    if isinstance(value, datetime):
        return value
    if not isinstance(value, str):
        raise ValueError("A request creation timestamp is required.")
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def _parse_optional_datetime(value: Any) -> datetime | None:
    if value is None:
        return None
    return _parse_datetime(value)


class InMemoryDeliveryRequestRepository(DeliveryRequestRepository):
    """In-memory implementation for isolated tests; data is not durable."""

    def __init__(self) -> None:
        self._storage: dict[str, DeliveryRequest] = {}
        self._created_at: dict[str, datetime] = {}
        self._accepted_by: dict[str, int] = {}
        self._payment_status: dict[str, PaymentStatus] = {}
        self._status_lock = asyncio.Lock()
        self._idempotency_keys: dict[str, str] = {}
        self._operation_idempotency: dict[str, tuple[str, str, int, int | None]] = {}
        self._operation_events: list[dict[str, Any]] = []

    async def create(
        self,
        request: DeliveryRequest,
        *,
        idempotency_key: str | None = None,
    ) -> SavedDeliveryRequest:
        _validate_customer_identity(request)
        _validate_idempotency_key(idempotency_key)
        if idempotency_key is not None:
            existing_id = self._idempotency_keys.get(idempotency_key)
            if existing_id is not None:
                existing_request = replace(
                    self._storage[existing_id],
                    status=request.status,
                    customer_telegram_username=request.customer_telegram_username,
                    reference_code=request.reference_code,
                    created_at=request.created_at,
                    paid_at=request.paid_at,
                    accepted_at=request.accepted_at,
                    in_progress_at=request.in_progress_at,
                    assigned_courier_telegram_id=request.assigned_courier_telegram_id,
                    assigned_at=request.assigned_at,
                    delivery_reported_at=request.delivery_reported_at,
                    completed_at=request.completed_at,
                    cancelled_at=request.cancelled_at,
                )
                if existing_request != request:
                    raise DeliveryRequestSaveError(
                        "A confirmation key cannot be reused for a different request."
                    )
                reference_code = self._storage[existing_id].reference_code
                if reference_code is None:
                    raise DeliveryRequestSaveError(
                        "The saved delivery request is missing its reference code."
                    )
                return SavedDeliveryRequest(existing_id, reference_code)

        used_codes = {stored.reference_code for stored in self._storage.values()}
        reference_code = generate_request_reference()
        while reference_code in used_codes:
            reference_code = generate_request_reference()

        request_id = str(uuid.uuid4())
        created_at = datetime.now(UTC)
        self._storage[request_id] = replace(
            request,
            reference_code=reference_code,
            created_at=created_at,
        )
        self._created_at[request_id] = created_at
        self._payment_status[request_id] = PaymentStatus.PENDING
        if idempotency_key is not None:
            self._idempotency_keys[idempotency_key] = request_id
        return SavedDeliveryRequest(request_id, reference_code)

    async def get(self, request_id: str) -> DeliveryRequest | None:
        return self._storage.get(request_id)

    def _admin_request(self, request_id: str, request: DeliveryRequest) -> AdminDeliveryRequest:
        if request.customer_telegram_id is None or request.reference_code is None:
            raise DeliveryRequestRetrievalError(
                "The stored delivery request is missing administrator details."
            )
        return AdminDeliveryRequest(
            id=request_id,
            reference_code=request.reference_code,
            customer_telegram_id=request.customer_telegram_id,
            customer_telegram_username=request.customer_telegram_username,
            pickup=request.pickup,
            dropoff=request.dropoff,
            price=request.price,
            status=request.status,
            payment_status=self._payment_status.get(request_id, PaymentStatus.SUCCESS),
            created_at=self._created_at[request_id],
            accepted_at=request.accepted_at,
            assigned_courier_telegram_id=request.assigned_courier_telegram_id,
            assigned_at=request.assigned_at,
            in_progress_at=request.in_progress_at,
            delivery_reported_at=request.delivery_reported_at,
            completed_at=request.completed_at,
        )

    def _customer_request(
        self,
        request_id: str,
        request: DeliveryRequest,
    ) -> CustomerDeliveryRequest:
        if request.customer_telegram_id is None or request.reference_code is None:
            raise DeliveryRequestRetrievalError(
                "The stored delivery request is missing customer details."
            )
        return CustomerDeliveryRequest(
            id=request_id,
            reference_code=request.reference_code,
            pickup=request.pickup,
            dropoff=request.dropoff,
            price=request.price,
            status=request.status,
            payment_status=self._payment_status.get(request_id, PaymentStatus.PENDING),
            created_at=request.created_at or self._created_at[request_id],
            paid_at=request.paid_at,
            accepted_at=request.accepted_at,
            in_progress_at=request.in_progress_at,
            assigned_at=request.assigned_at,
            delivery_reported_at=request.delivery_reported_at,
            completed_at=request.completed_at,
            cancelled_at=request.cancelled_at,
        )

    async def _list_customer_requests(
        self,
        customer_telegram_id: int,
        *,
        limit: int,
        offset: int,
        history: bool,
    ) -> CustomerDeliveryRequestPage:
        bounded_limit = max(1, min(limit, 20))
        allowed_statuses = (
            {DeliveryRequestStatus.COMPLETED, DeliveryRequestStatus.CANCELLED}
            if history
            else {
                DeliveryRequestStatus.PENDING_PAYMENT,
                DeliveryRequestStatus.PAID,
                DeliveryRequestStatus.ACCEPTED,
                DeliveryRequestStatus.IN_PROGRESS,
                DeliveryRequestStatus.AWAITING_CUSTOMER_CONFIRMATION,
            }
        )
        matching = [
            (request_id, request)
            for request_id, request in self._storage.items()
            if request.customer_telegram_id == customer_telegram_id
            and request.status in allowed_statuses
        ]
        matching.sort(
            key=lambda item: (
                (
                    item[1].completed_at or item[1].cancelled_at or self._created_at[item[0]]
                )
                if history
                else self._created_at[item[0]],
                item[0],
            ),
            reverse=True,
        )
        total = len(matching)
        selected = matching[max(0, offset) : max(0, offset) + bounded_limit]
        return CustomerDeliveryRequestPage(
            requests=tuple(
                self._customer_request(request_id, request)
                for request_id, request in selected
            ),
            total=total,
            completed_count=sum(r.status is DeliveryRequestStatus.COMPLETED for _, r in matching),
            cancelled_count=sum(r.status is DeliveryRequestStatus.CANCELLED for _, r in matching),
        )

    async def list_active_for_customer(
        self,
        customer_telegram_id: int,
        *,
        limit: int,
        offset: int,
    ) -> CustomerDeliveryRequestPage:
        return await self._list_customer_requests(
            customer_telegram_id, limit=limit, offset=offset, history=False
        )

    async def list_history_for_customer(
        self,
        customer_telegram_id: int,
        *,
        limit: int,
        offset: int,
    ) -> CustomerDeliveryRequestPage:
        return await self._list_customer_requests(
            customer_telegram_id, limit=limit, offset=offset, history=True
        )

    async def get_for_customer(
        self,
        request_id: str,
        customer_telegram_id: int,
    ) -> CustomerDeliveryRequest | None:
        request = await self.get(request_id)
        if request is None or request.customer_telegram_id != customer_telegram_id:
            return None
        return self._customer_request(request_id, request)

    async def list_paid_for_review(
        self,
        *,
        limit: int,
        offset: int,
    ) -> PaidDeliveryRequestPage:
        """List only paid requests; paid is the in-memory test double's success marker."""
        bounded_limit = max(1, min(limit, 20))
        paid_requests = [
            (request_id, request)
            for request_id, request in self._storage.items()
            if request.status is DeliveryRequestStatus.PAID
        ]
        paid_requests.sort(key=lambda item: (self._created_at[item[0]], item[0]))
        total = len(paid_requests)
        selected = paid_requests[max(0, offset) : max(0, offset) + bounded_limit]
        return PaidDeliveryRequestPage(
            requests=tuple(
                self._admin_request(request_id, request)
                for request_id, request in selected
            ),
            total=total,
        )

    async def get_paid_for_review(self, request_id: str) -> AdminDeliveryRequest | None:
        request = await self.get(request_id)
        if request is None or request.status is not DeliveryRequestStatus.PAID:
            return None
        return self._admin_request(request_id, request)

    async def accept_paid_request(
        self,
        request_id: str,
        admin_telegram_user_id: int,
    ) -> AdminDeliveryRequest | None:
        """Perform the same paid-only transition as the production database RPC."""
        if admin_telegram_user_id <= 0:
            raise DeliveryRequestStatusUpdateError("A valid administrator ID is required.")

        # Mirror the atomic single-row transition used by the Supabase RPC.
        async with self._status_lock:
            request = self._storage.get(request_id)
            if request is None:
                return None

            accepted_by = self._accepted_by.get(request_id)
            if request.status is DeliveryRequestStatus.ACCEPTED:
                if accepted_by == admin_telegram_user_id:
                    # A retry from the winning admin is idempotent.
                    return self._admin_request(request_id, request)
                return None

            if request.status is not DeliveryRequestStatus.PAID:
                return None

            accepted_at = datetime.now(UTC)
            accepted = replace(
                request,
                status=DeliveryRequestStatus.ACCEPTED,
                accepted_at=accepted_at,
            )
            self._storage[request_id] = accepted
            self._accepted_by[request_id] = admin_telegram_user_id
            return self._admin_request(request_id, accepted)

    async def list_admin_dispatch_requests(
        self, request_group: str, *, limit: int, offset: int
    ) -> AdminDeliveryRequestPage:
        if request_group not in {"accepted", "in_progress"}:
            raise DeliveryRequestRetrievalError("A valid dispatch request group is required.")
        statuses = {
            "accepted": DeliveryRequestStatus.ACCEPTED,
            "in_progress": DeliveryRequestStatus.IN_PROGRESS,
        }
        matching_statuses = (
            {
                DeliveryRequestStatus.IN_PROGRESS,
                DeliveryRequestStatus.AWAITING_CUSTOMER_CONFIRMATION,
            }
            if request_group == "in_progress"
            else {statuses[request_group]}
        )
        matching = [
            (request_id, request)
            for request_id, request in self._storage.items()
            if request.status in matching_statuses
        ]
        matching.sort(key=lambda item: (self._created_at[item[0]], item[0]), reverse=True)
        selected = matching[max(0, offset):max(0, offset) + max(1, min(limit, 20))]
        return AdminDeliveryRequestPage(
            requests=tuple(
                self._admin_request(request_id, request)
                for request_id, request in selected
            ),
            total=len(matching),
        )

    async def get_admin_dispatch_request(
        self, request_id: str, request_group: str
    ) -> AdminDeliveryRequest | None:
        if request_group not in {"accepted", "in_progress"}:
            return None
        request = self._storage.get(request_id)
        if request is None:
            return None
        if request_group == "accepted":
            allowed_statuses = {DeliveryRequestStatus.ACCEPTED}
        else:
            allowed_statuses = {
                DeliveryRequestStatus.IN_PROGRESS,
                DeliveryRequestStatus.AWAITING_CUSTOMER_CONFIRMATION,
            }
        if request.status not in allowed_statuses:
            return None
        return self._admin_request(request_id, request)

    async def assign_courier(
        self,
        request_id: str,
        admin_telegram_user_id: int,
        courier_telegram_user_id: int,
        *,
        idempotency_key: str,
    ) -> AdminDeliveryRequest | None:
        _validate_operation_key(idempotency_key)
        if admin_telegram_user_id <= 0 or courier_telegram_user_id <= 0:
            raise DeliveryRequestStatusUpdateError(
                "Valid administrator and courier IDs are required."
            )
        async with self._status_lock:
            previous = self._operation_idempotency.get(idempotency_key)
            expected = (
                "courier_assigned",
                request_id,
                admin_telegram_user_id,
                courier_telegram_user_id,
            )
            if previous is not None:
                if previous != expected:
                    raise DeliveryRequestStatusUpdateError(
                        "An operation key was reused for another action."
                    )
                request = self._storage.get(request_id)
                return self._admin_request(request_id, request) if request else None
            request = self._storage.get(request_id)
            if (
                request is None
                or request.status is not DeliveryRequestStatus.ACCEPTED
                or request.assigned_courier_telegram_id is not None
            ):
                return None
            now = datetime.now(UTC)
            updated = replace(
                request,
                status=DeliveryRequestStatus.IN_PROGRESS,
                assigned_courier_telegram_id=courier_telegram_user_id,
                assigned_at=now,
                in_progress_at=request.in_progress_at or now,
            )
            self._storage[request_id] = updated
            self._operation_idempotency[idempotency_key] = expected
            self._operation_events.append({
                "event_type": "courier_assigned", "request_id": request_id,
                "actor_telegram_id": admin_telegram_user_id,
                "new_courier_telegram_id": courier_telegram_user_id, "created_at": now,
            })
            return self._admin_request(request_id, updated)

    async def reassign_courier(
        self,
        request_id: str,
        admin_telegram_user_id: int,
        expected_courier_telegram_user_id: int,
        new_courier_telegram_user_id: int,
        reason: str,
        *,
        idempotency_key: str,
    ) -> AdminDeliveryRequest | None:
        _validate_operation_key(idempotency_key)
        normalized_reason = _validate_operation_reason(reason)
        if min(
            admin_telegram_user_id,
            expected_courier_telegram_user_id,
            new_courier_telegram_user_id,
        ) <= 0:
            raise DeliveryRequestStatusUpdateError(
                "Valid administrator and courier IDs are required."
            )
        if expected_courier_telegram_user_id == new_courier_telegram_user_id:
            raise DeliveryRequestStatusUpdateError(
                "The new courier must differ from the current courier."
            )
        async with self._status_lock:
            previous = self._operation_idempotency.get(idempotency_key)
            expected = (
                "courier_reassigned",
                request_id,
                admin_telegram_user_id,
                new_courier_telegram_user_id,
            )
            if previous is not None:
                if previous != expected:
                    raise DeliveryRequestStatusUpdateError(
                        "An operation key was reused for another action."
                    )
                request = self._storage.get(request_id)
                return self._admin_request(request_id, request) if request else None
            request = self._storage.get(request_id)
            if (
                request is None
                or request.status is not DeliveryRequestStatus.IN_PROGRESS
                or request.assigned_courier_telegram_id != expected_courier_telegram_user_id
            ):
                return None
            now = datetime.now(UTC)
            updated = replace(
                request,
                assigned_courier_telegram_id=new_courier_telegram_user_id,
                assigned_at=now,
            )
            self._storage[request_id] = updated
            self._operation_idempotency[idempotency_key] = expected
            self._operation_events.append({
                "event_type": "courier_reassigned", "request_id": request_id,
                "actor_telegram_id": admin_telegram_user_id,
                "previous_courier_telegram_id": expected_courier_telegram_user_id,
                "new_courier_telegram_id": new_courier_telegram_user_id,
                "reason": normalized_reason, "created_at": now,
            })
            return self._admin_request(request_id, updated)

    @staticmethod
    def _courier_request(request_id: str, request: DeliveryRequest) -> CourierDeliveryRequest:
        if request.reference_code is None or request.created_at is None:
            raise DeliveryRequestRetrievalError(
                "The stored delivery request is missing courier details."
            )
        return CourierDeliveryRequest(
            id=request_id,
            reference_code=request.reference_code,
            pickup=request.pickup,
            dropoff=request.dropoff,
            price=request.price,
            status=request.status,
            created_at=request.created_at,
            assigned_at=request.assigned_at,
            in_progress_at=request.in_progress_at,
            delivery_reported_at=request.delivery_reported_at,
            completed_at=request.completed_at,
        )

    async def _list_courier_requests(
        self, courier_telegram_id: int, *, limit: int, offset: int, history: bool
    ) -> CourierDeliveryRequestPage:
        if courier_telegram_id <= 0:
            raise DeliveryRequestRetrievalError("A valid courier Telegram ID is required.")
        statuses = (
            {DeliveryRequestStatus.COMPLETED}
            if history else {
                DeliveryRequestStatus.IN_PROGRESS,
                DeliveryRequestStatus.AWAITING_CUSTOMER_CONFIRMATION,
            }
        )
        matching = [
            (request_id, request)
            for request_id, request in self._storage.items()
            if request.assigned_courier_telegram_id == courier_telegram_id
            and request.status in statuses
        ]
        matching.sort(key=lambda item: (self._created_at[item[0]], item[0]), reverse=True)
        selected = matching[max(0, offset):max(0, offset) + max(1, min(limit, 20))]
        return CourierDeliveryRequestPage(
            requests=tuple(
                self._courier_request(request_id, request)
                for request_id, request in selected
            ),
            total=len(matching),
        )

    async def list_active_for_courier(
        self, courier_telegram_id: int, *, limit: int, offset: int
    ) -> CourierDeliveryRequestPage:
        return await self._list_courier_requests(
            courier_telegram_id, limit=limit, offset=offset, history=False
        )

    async def list_history_for_courier(
        self, courier_telegram_id: int, *, limit: int, offset: int
    ) -> CourierDeliveryRequestPage:
        return await self._list_courier_requests(
            courier_telegram_id, limit=limit, offset=offset, history=True
        )

    async def get_for_courier(
        self, request_id: str, courier_telegram_id: int
    ) -> CourierDeliveryRequest | None:
        request = self._storage.get(request_id)
        if (
            request is None
            or request.assigned_courier_telegram_id != courier_telegram_id
            or request.status not in {
                DeliveryRequestStatus.IN_PROGRESS,
                DeliveryRequestStatus.AWAITING_CUSTOMER_CONFIRMATION,
                DeliveryRequestStatus.COMPLETED,
            }
        ):
            return None
        return self._courier_request(request_id, request)

    async def report_delivery(
        self, request_id: str, courier_telegram_id: int, *, idempotency_key: str
    ) -> CourierDeliveryRequest | None:
        _validate_operation_key(idempotency_key)
        async with self._status_lock:
            previous = self._operation_idempotency.get(idempotency_key)
            expected = ("delivery_reported", request_id, courier_telegram_id, None)
            if previous is not None:
                if previous != expected:
                    raise DeliveryRequestStatusUpdateError(
                        "An operation key was reused for another action."
                    )
                request = self._storage.get(request_id)
                return self._courier_request(request_id, request) if request else None
            request = self._storage.get(request_id)
            if (
                request is None
                or request.assigned_courier_telegram_id != courier_telegram_id
                or request.status is not DeliveryRequestStatus.IN_PROGRESS
            ):
                return None
            now = datetime.now(UTC)
            updated = replace(
                request,
                status=DeliveryRequestStatus.AWAITING_CUSTOMER_CONFIRMATION,
                delivery_reported_at=request.delivery_reported_at or now,
            )
            self._storage[request_id] = updated
            self._operation_idempotency[idempotency_key] = expected
            self._operation_events.append({
                "event_type": "delivery_reported", "request_id": request_id,
                "actor_telegram_id": courier_telegram_id, "created_at": now,
            })
            return self._courier_request(request_id, updated)

    async def confirm_delivery(
        self,
        request_id: str,
        customer_telegram_id: int,
        admin_telegram_user_ids: tuple[int, ...],
        *,
        idempotency_key: str,
    ) -> CustomerDeliveryRequest | None:
        _validate_operation_key(idempotency_key)
        async with self._status_lock:
            previous = self._operation_idempotency.get(idempotency_key)
            expected = ("delivery_confirmed", request_id, customer_telegram_id, None)
            if previous is not None:
                if previous != expected:
                    raise DeliveryRequestStatusUpdateError(
                        "An operation key was reused for another action."
                    )
                request = self._storage.get(request_id)
                return self._customer_request(request_id, request) if request else None
            request = self._storage.get(request_id)
            if request is None or request.customer_telegram_id != customer_telegram_id:
                return None
            if request.status is DeliveryRequestStatus.COMPLETED:
                return self._customer_request(request_id, request)
            if request.status is not DeliveryRequestStatus.AWAITING_CUSTOMER_CONFIRMATION:
                return None
            now = datetime.now(UTC)
            updated = replace(
                request,
                status=DeliveryRequestStatus.COMPLETED,
                completed_at=request.completed_at or now,
            )
            self._storage[request_id] = updated
            self._operation_idempotency[idempotency_key] = expected
            self._operation_events.append({
                "event_type": "delivery_confirmed", "request_id": request_id,
                "actor_telegram_id": customer_telegram_id,
                "admin_telegram_user_ids": tuple(sorted(set(admin_telegram_user_ids))),
                "created_at": now,
            })
            return self._customer_request(request_id, updated)

    async def report_courier_unable_to_deliver(
        self,
        request_id: str,
        courier_telegram_id: int,
        reason: str,
        admin_telegram_user_ids: tuple[int, ...],
        *,
        idempotency_key: str,
    ) -> bool:
        _validate_operation_key(idempotency_key)
        normalized_reason = _validate_operation_reason(reason)
        async with self._status_lock:
            previous = self._operation_idempotency.get(idempotency_key)
            expected = ("courier_unable_to_deliver", request_id, courier_telegram_id, None)
            if previous is not None:
                if previous != expected:
                    raise DeliveryRequestStatusUpdateError(
                        "An operation key was reused for another action."
                    )
                return True
            request = self._storage.get(request_id)
            if (
                request is None
                or request.assigned_courier_telegram_id != courier_telegram_id
                or request.status is not DeliveryRequestStatus.IN_PROGRESS
            ):
                return False
            now = datetime.now(UTC)
            self._operation_idempotency[idempotency_key] = expected
            self._operation_events.append({
                "event_type": "courier_unable_to_deliver", "request_id": request_id,
                "actor_telegram_id": courier_telegram_id, "reason": normalized_reason,
                "admin_telegram_user_ids": tuple(sorted(set(admin_telegram_user_ids))),
                "created_at": now,
            })
            return True

    async def report_customer_delivery_problem(
        self,
        request_id: str,
        customer_telegram_id: int,
        reason: str,
        admin_telegram_user_ids: tuple[int, ...],
        *,
        idempotency_key: str,
    ) -> bool:
        _validate_operation_key(idempotency_key)
        normalized_reason = _validate_operation_reason(reason)
        async with self._status_lock:
            previous = self._operation_idempotency.get(idempotency_key)
            expected = ("customer_delivery_problem", request_id, customer_telegram_id, None)
            if previous is not None:
                if previous != expected:
                    raise DeliveryRequestStatusUpdateError(
                        "An operation key was reused for another action."
                    )
                return True
            request = self._storage.get(request_id)
            if (
                request is None
                or request.customer_telegram_id != customer_telegram_id
                or request.status is not DeliveryRequestStatus.AWAITING_CUSTOMER_CONFIRMATION
            ):
                return False
            now = datetime.now(UTC)
            self._operation_idempotency[idempotency_key] = expected
            self._operation_events.append({
                "event_type": "customer_delivery_problem", "request_id": request_id,
                "actor_telegram_id": customer_telegram_id, "reason": normalized_reason,
                "admin_telegram_user_ids": tuple(sorted(set(admin_telegram_user_ids))),
                "created_at": now,
            })
            return True

    async def get_pending_for_customer(
        self,
        request_id: str,
        customer_telegram_id: int,
    ) -> DeliveryRequest | None:
        request = await self.get(request_id)
        if (
            request is None
            or request.customer_telegram_id != customer_telegram_id
            or request.status is not DeliveryRequestStatus.PENDING_PAYMENT
        ):
            return None
        return request

    async def cancel_pending_for_customer(
        self,
        request_id: str,
        customer_telegram_id: int,
    ) -> DeliveryRequest | None:
        request = await self.get_pending_for_customer(request_id, customer_telegram_id)
        if request is None:
            return None
        return await self.transition_status(
            request_id,
            DeliveryRequestStatus.PENDING_PAYMENT,
            DeliveryRequestStatus.CANCELLED,
        )

    async def get_latest_pending_for_customer(
        self,
        customer_telegram_id: int,
    ) -> tuple[str, DeliveryRequest] | None:
        for request_id, request in reversed(list(self._storage.items())):
            if (
                request.customer_telegram_id == customer_telegram_id
                and request.status is DeliveryRequestStatus.PENDING_PAYMENT
            ):
                return request_id, request
        return None

    async def transition_status(
        self,
        request_id: str,
        expected_status: DeliveryRequestStatus,
        target_status: DeliveryRequestStatus,
    ) -> DeliveryRequest | None:
        async with self._status_lock:
            request = self._storage.get(request_id)
            if request is None:
                return None
            if request.status is target_status:
                return request
            if request.status is not expected_status:
                return None
            if target_status not in ALLOWED_DELIVERY_STATUS_TRANSITIONS[expected_status]:
                return None
            if target_status is DeliveryRequestStatus.IN_PROGRESS and (
                request.assigned_courier_telegram_id is None or request.assigned_at is None
            ):
                return None

            now = datetime.now(UTC)
            updates: dict[str, Any] = {"status": target_status}
            if target_status is DeliveryRequestStatus.PAID:
                updates["paid_at"] = request.paid_at or now
                self._payment_status[request_id] = PaymentStatus.SUCCESS
            elif target_status is DeliveryRequestStatus.ACCEPTED:
                updates["accepted_at"] = request.accepted_at or now
            elif target_status is DeliveryRequestStatus.IN_PROGRESS:
                updates["in_progress_at"] = request.in_progress_at or now
            elif target_status is DeliveryRequestStatus.AWAITING_CUSTOMER_CONFIRMATION:
                updates["delivery_reported_at"] = request.delivery_reported_at or now
            elif target_status is DeliveryRequestStatus.COMPLETED:
                updates["completed_at"] = request.completed_at or now
            elif target_status is DeliveryRequestStatus.CANCELLED:
                updates["cancelled_at"] = request.cancelled_at or now

            updated_request = replace(request, **updates)
            self._storage[request_id] = updated_request
            return updated_request

    async def update_status(
        self,
        request_id: str,
        status: DeliveryRequestStatus,
    ) -> DeliveryRequest | None:
        request = await self.get(request_id)
        if request is None:
            return None
        return await self.transition_status(request_id, request.status, status)


class SupabaseDeliveryRequestRepository(DeliveryRequestRepository):
    """Persist delivery requests through Supabase's trusted server-side API."""

    def __init__(self, supabase_url: str, service_role_key: str) -> None:
        rest_root = f"{supabase_url.rstrip('/')}/rest/v1"
        self._rest_url = f"{rest_root}/delivery_requests"
        self._rpc_url = f"{rest_root}/rpc"
        self._service_role_key = service_role_key

    def _headers(self, prefer: str = "return=representation") -> dict[str, str]:
        return {
            "apikey": self._service_role_key,
            "Authorization": f"Bearer {self._service_role_key}",
            "Content-Type": "application/json",
            "Prefer": prefer,
        }

    async def _request_rows(
        self,
        method: str,
        *,
        params: dict[str, str] | None = None,
        payload: dict[str, Any] | None = None,
        prefer: str = "return=representation",
    ) -> list[dict[str, Any]]:
        """Send one PostgREST request and validate its representation."""
        try:
            timeout = aiohttp.ClientTimeout(total=15)
            async with aiohttp.ClientSession(timeout=timeout) as session:
                async with session.request(
                    method,
                    self._rest_url,
                    params=params,
                    json=payload,
                    headers=self._headers(prefer),
                ) as response:
                    if response.status not in (200, 201):
                        raise DeliveryRequestRepositoryError(
                            f"Supabase rejected the request (HTTP {response.status})."
                        )
                    rows = await response.json()
                    if not isinstance(rows, list) or any(
                        not isinstance(row, dict) for row in rows
                    ):
                        raise DeliveryRequestRepositoryError(
                            "Supabase returned an invalid delivery request response."
                        )
                    return rows
        except DeliveryRequestRepositoryError:
            raise
        except (aiohttp.ClientError, TimeoutError, ValueError, TypeError, AttributeError) as exc:
            raise DeliveryRequestRepositoryError(
                "Unable to communicate with Supabase."
            ) from exc

    async def _request_rpc(self, function: str, payload: dict[str, Any]) -> Any:
        """Call a restricted database RPC using the server-only service-role key."""
        try:
            timeout = aiohttp.ClientTimeout(total=15)
            async with aiohttp.ClientSession(timeout=timeout) as session:
                async with session.post(
                    f"{self._rpc_url}/{function}",
                    json=payload,
                    headers=self._headers(""),
                ) as response:
                    if response.status != 200:
                        raise DeliveryRequestRepositoryError(
                            f"Supabase RPC {function} failed (HTTP {response.status})."
                        )
                    return await response.json()
        except DeliveryRequestRepositoryError:
            raise
        except (aiohttp.ClientError, TimeoutError, ValueError, TypeError, AttributeError) as exc:
            raise DeliveryRequestRepositoryError(
                f"Unable to execute Supabase RPC {function}."
            ) from exc

    @staticmethod
    def _to_record(
        request: DeliveryRequest,
        idempotency_key: str | None = None,
    ) -> dict[str, Any]:
        _validate_customer_identity(request)
        _validate_idempotency_key(idempotency_key)
        record: dict[str, Any] = {
            "customer_telegram_id": request.customer_telegram_id,
            "customer_telegram_username": request.customer_telegram_username,
            "pickup_location_id": request.pickup.id,
            "pickup_location_name": request.pickup.name,
            "pickup_location_category": request.pickup.category.value,
            "dropoff_location_id": request.dropoff.id,
            "dropoff_location_name": request.dropoff.name,
            "dropoff_location_category": request.dropoff.category.value,
            "amount": str(request.price.amount),
            "currency": request.price.currency,
            "status": request.status.value,
        }
        if idempotency_key is not None:
            record["confirmation_idempotency_key"] = idempotency_key
        return record

    @staticmethod
    def _from_record(row: dict[str, Any]) -> DeliveryRequest:
        try:
            return DeliveryRequest(
                pickup=Location(
                    id=str(row["pickup_location_id"]),
                    name=str(row["pickup_location_name"]),
                    category=LocationCategory(row["pickup_location_category"]),
                ),
                dropoff=Location(
                    id=str(row["dropoff_location_id"]),
                    name=str(row["dropoff_location_name"]),
                    category=LocationCategory(row["dropoff_location_category"]),
                ),
                price=PricingResult(
                    amount=Decimal(str(row["amount"])),
                    currency=str(row["currency"]),
                ),
                customer_telegram_id=(
                    int(row["customer_telegram_id"])
                    if row.get("customer_telegram_id") is not None
                    else None
                ),
                customer_telegram_username=row.get("customer_telegram_username"),
                status=DeliveryRequestStatus(row["status"]),
                reference_code=str(row["reference_code"]),
                created_at=_parse_optional_datetime(row.get("created_at")),
                paid_at=_parse_optional_datetime(row.get("paid_at")),
                accepted_at=_parse_optional_datetime(row.get("accepted_at")),
                in_progress_at=_parse_optional_datetime(row.get("in_progress_at")),
                assigned_courier_telegram_id=(
                    int(row["assigned_courier_telegram_id"])
                    if row.get("assigned_courier_telegram_id") is not None
                    else None
                ),
                assigned_at=_parse_optional_datetime(row.get("assigned_at")),
                delivery_reported_at=_parse_optional_datetime(
                    row.get("delivery_reported_at")
                ),
                completed_at=_parse_optional_datetime(row.get("completed_at")),
                cancelled_at=_parse_optional_datetime(row.get("cancelled_at")),
            )
        except (KeyError, ValueError, TypeError, InvalidOperation) as exc:
            raise DeliveryRequestRepositoryError(
                "Supabase returned an incomplete or invalid delivery request."
            ) from exc

    @classmethod
    def _from_admin_record(cls, row: dict[str, Any]) -> AdminDeliveryRequest:
        try:
            request = cls._from_record(row)
            if request.customer_telegram_id is None or request.reference_code is None:
                raise ValueError("Administrator identity fields are missing.")
            return AdminDeliveryRequest(
                id=str(row["id"]),
                reference_code=request.reference_code,
                customer_telegram_id=request.customer_telegram_id,
                customer_telegram_username=request.customer_telegram_username,
                pickup=request.pickup,
                dropoff=request.dropoff,
                price=request.price,
                status=request.status,
                payment_status=PaymentStatus(row["payment_status"]),
                created_at=_parse_datetime(row["created_at"]),
                accepted_at=_parse_optional_datetime(row.get("accepted_at")),
                assigned_courier_telegram_id=(
                    int(row["assigned_courier_telegram_id"])
                    if row.get("assigned_courier_telegram_id") is not None
                    else None
                ),
                assigned_at=_parse_optional_datetime(row.get("assigned_at")),
                in_progress_at=_parse_optional_datetime(row.get("in_progress_at")),
                delivery_reported_at=_parse_optional_datetime(row.get("delivery_reported_at")),
                completed_at=_parse_optional_datetime(row.get("completed_at")),
            )
        except (KeyError, ValueError, TypeError, InvalidOperation) as exc:
            raise DeliveryRequestRepositoryError(
                "Supabase returned incomplete paid-request details."
            ) from exc

    @classmethod
    def _from_courier_record(cls, row: dict[str, Any]) -> CourierDeliveryRequest:
        request = cls._from_record(row)
        if request.reference_code is None or request.created_at is None:
            raise DeliveryRequestRepositoryError(
                "Supabase returned incomplete courier delivery details."
            )
        return CourierDeliveryRequest(
            id=str(row["id"]),
            reference_code=request.reference_code,
            pickup=request.pickup,
            dropoff=request.dropoff,
            price=request.price,
            status=request.status,
            created_at=request.created_at,
            assigned_at=request.assigned_at,
            in_progress_at=request.in_progress_at,
            delivery_reported_at=request.delivery_reported_at,
            completed_at=request.completed_at,
        )

    @classmethod
    def _from_customer_record(cls, row: dict[str, Any]) -> CustomerDeliveryRequest:
        request = cls._from_record(row)
        if request.reference_code is None or request.created_at is None:
            raise DeliveryRequestRepositoryError(
                "Supabase returned incomplete customer delivery details."
            )
        try:
            payment_status = PaymentStatus(row.get("payment_status", PaymentStatus.PENDING.value))
        except ValueError as exc:
            raise DeliveryRequestRepositoryError(
                "Supabase returned an invalid customer payment status."
            ) from exc
        return CustomerDeliveryRequest(
            id=str(row["id"]),
            reference_code=request.reference_code,
            pickup=request.pickup,
            dropoff=request.dropoff,
            price=request.price,
            status=request.status,
            payment_status=payment_status,
            created_at=request.created_at,
            paid_at=request.paid_at,
            accepted_at=request.accepted_at,
            in_progress_at=request.in_progress_at,
            assigned_at=request.assigned_at,
            delivery_reported_at=request.delivery_reported_at,
            completed_at=request.completed_at,
            cancelled_at=request.cancelled_at,
        )

    async def create(
        self,
        request: DeliveryRequest,
        *,
        idempotency_key: str | None = None,
    ) -> SavedDeliveryRequest:
        """Insert once per Telegram confirmation message and return both identifiers."""
        payload = self._to_record(request, idempotency_key)
        try:
            params: dict[str, str] | None = None
            prefer = "return=representation"
            if idempotency_key is not None:
                params = {"on_conflict": "confirmation_idempotency_key"}
                prefer = "resolution=ignore-duplicates,return=representation"

            rows = await self._request_rows(
                "POST",
                params=params,
                payload=payload,
                prefer=prefer,
            )
            if not rows and idempotency_key is not None:
                rows = await self._request_rows(
                    "GET",
                    params={
                        "confirmation_idempotency_key": f"eq.{idempotency_key}",
                        "select": "*",
                    },
                )
                if len(rows) != 1:
                    raise DeliveryRequestRepositoryError(
                        "Supabase did not return the existing confirmation request."
                    )
                stored_request = self._from_record(rows[0])
                stored_payload = replace(
                    stored_request,
                    status=request.status,
                    customer_telegram_username=request.customer_telegram_username,
                    reference_code=request.reference_code,
                )
                if stored_payload != request:
                    raise DeliveryRequestRepositoryError(
                        "A confirmation key cannot be reused for a different request."
                    )
            if not rows or not rows[0].get("id") or not rows[0].get("reference_code"):
                raise DeliveryRequestRepositoryError(
                    "Supabase did not return both delivery request identifiers."
                )
            return SavedDeliveryRequest(
                id=str(rows[0]["id"]),
                reference_code=str(rows[0]["reference_code"]),
            )
        except DeliveryRequestRepositoryError as exc:
            raise DeliveryRequestSaveError(str(exc)) from exc

    async def get(self, request_id: str) -> DeliveryRequest | None:
        try:
            rows = await self._request_rows(
                "GET",
                params={"id": f"eq.{request_id}", "select": "*"},
            )
            if not rows:
                return None
            if len(rows) != 1:
                raise DeliveryRequestRepositoryError(
                    "Supabase returned more than one request for a unique identifier."
                )
            return self._from_record(rows[0])
        except DeliveryRequestRepositoryError as exc:
            raise DeliveryRequestRetrievalError(str(exc)) from exc

    async def _list_customer_requests(
        self,
        customer_telegram_id: int,
        *,
        limit: int,
        offset: int,
        request_group: str,
    ) -> CustomerDeliveryRequestPage:
        try:
            result = await self._request_rpc(
                "list_customer_delivery_requests",
                {
                    "p_customer_telegram_id": customer_telegram_id,
                    "p_request_group": request_group,
                    "p_limit": max(1, min(limit, 20)),
                    "p_offset": max(0, offset),
                },
            )
            if not isinstance(result, dict):
                raise DeliveryRequestRepositoryError(
                    "Supabase returned an invalid customer delivery page."
                )
            requests = result.get("requests")
            total = result.get("total")
            if (
                not isinstance(requests, list)
                or any(not isinstance(row, dict) for row in requests)
                or isinstance(total, bool)
                or not isinstance(total, int)
                or total < 0
            ):
                raise DeliveryRequestRepositoryError(
                    "Supabase returned incomplete customer delivery pagination data."
                )
            return CustomerDeliveryRequestPage(
                requests=tuple(self._from_customer_record(row) for row in requests),
                total=total,
                completed_count=int(result.get("completed_count", 0)),
                cancelled_count=int(result.get("cancelled_count", 0)),
            )
        except DeliveryRequestRepositoryError as exc:
            raise DeliveryRequestRetrievalError(str(exc)) from exc

    async def list_active_for_customer(
        self,
        customer_telegram_id: int,
        *,
        limit: int,
        offset: int,
    ) -> CustomerDeliveryRequestPage:
        return await self._list_customer_requests(
            customer_telegram_id,
            limit=limit,
            offset=offset,
            request_group="active",
        )

    async def list_history_for_customer(
        self,
        customer_telegram_id: int,
        *,
        limit: int,
        offset: int,
    ) -> CustomerDeliveryRequestPage:
        return await self._list_customer_requests(
            customer_telegram_id,
            limit=limit,
            offset=offset,
            request_group="history",
        )

    async def get_for_customer(
        self,
        request_id: str,
        customer_telegram_id: int,
    ) -> CustomerDeliveryRequest | None:
        try:
            result = await self._request_rpc(
                "get_customer_delivery_request",
                {
                    "p_request_id": request_id,
                    "p_customer_telegram_id": customer_telegram_id,
                },
            )
            if result is None:
                return None
            if not isinstance(result, dict):
                raise DeliveryRequestRepositoryError(
                    "Supabase returned invalid customer delivery details."
                )
            return self._from_customer_record(result)
        except DeliveryRequestRepositoryError as exc:
            raise DeliveryRequestRetrievalError(str(exc)) from exc

    async def get_pending_for_customer(
        self,
        request_id: str,
        customer_telegram_id: int,
    ) -> DeliveryRequest | None:
        try:
            rows = await self._request_rows(
                "GET",
                params={
                    "id": f"eq.{request_id}",
                    "customer_telegram_id": f"eq.{customer_telegram_id}",
                    "status": "eq.pending_payment",
                    "select": "*",
                },
            )
            if not rows:
                return None
            if len(rows) != 1:
                raise DeliveryRequestRepositoryError(
                    "Supabase returned multiple requests for a unique identifier."
                )
            return self._from_record(rows[0])
        except DeliveryRequestRepositoryError as exc:
            raise DeliveryRequestRetrievalError(str(exc)) from exc

    async def cancel_pending_for_customer(
        self,
        request_id: str,
        customer_telegram_id: int,
    ) -> DeliveryRequest | None:
        payload = {
            "status": DeliveryRequestStatus.CANCELLED.value,
            "updated_at": datetime.now(UTC).isoformat(),
        }
        try:
            rows = await self._request_rows(
                "PATCH",
                params={
                    "id": f"eq.{request_id}",
                    "customer_telegram_id": f"eq.{customer_telegram_id}",
                    "status": f"eq.{DeliveryRequestStatus.PENDING_PAYMENT.value}",
                    "select": "*",
                },
                payload=payload,
            )
            if not rows:
                return None
            if len(rows) != 1:
                raise DeliveryRequestRepositoryError(
                    "Supabase cancelled more than one request for a unique identifier."
                )
            return self._from_record(rows[0])
        except DeliveryRequestRepositoryError as exc:
            raise DeliveryRequestStatusUpdateError(str(exc)) from exc

    async def get_latest_pending_for_customer(
        self,
        customer_telegram_id: int,
    ) -> tuple[str, DeliveryRequest] | None:
        try:
            rows = await self._request_rows(
                "GET",
                params={
                    "customer_telegram_id": f"eq.{customer_telegram_id}",
                    "status": "eq.pending_payment",
                    "select": "*",
                    "order": "created_at.desc,id.desc",
                    "limit": "1",
                },
            )
            if not rows:
                return None
            if not rows[0].get("id"):
                raise DeliveryRequestRepositoryError(
                    "Supabase returned a pending request without an identifier."
                )
            return str(rows[0]["id"]), self._from_record(rows[0])
        except DeliveryRequestRepositoryError as exc:
            raise DeliveryRequestRetrievalError(str(exc)) from exc

    async def list_paid_for_review(
        self,
        *,
        limit: int,
        offset: int,
    ) -> PaidDeliveryRequestPage:
        try:
            result = await self._request_rpc(
                "list_paid_delivery_requests",
                {
                    "p_limit": max(1, min(limit, 20)),
                    "p_offset": max(0, offset),
                },
            )
            if not isinstance(result, dict):
                raise DeliveryRequestRepositoryError(
                    "Supabase returned an invalid paid-request page."
                )
            requests = result.get("requests")
            total = result.get("total")
            if (
                not isinstance(requests, list)
                or any(not isinstance(row, dict) for row in requests)
                or isinstance(total, bool)
                or not isinstance(total, int)
                or total < 0
            ):
                raise DeliveryRequestRepositoryError(
                    "Supabase returned incomplete paid-request pagination data."
                )
            return PaidDeliveryRequestPage(
                requests=tuple(self._from_admin_record(row) for row in requests),
                total=total,
            )
        except DeliveryRequestRepositoryError as exc:
            raise DeliveryRequestRetrievalError(str(exc)) from exc

    async def get_paid_for_review(self, request_id: str) -> AdminDeliveryRequest | None:
        try:
            result = await self._request_rpc(
                "get_paid_delivery_request",
                {"p_request_id": request_id},
            )
            if result is None:
                return None
            if not isinstance(result, dict):
                raise DeliveryRequestRepositoryError(
                    "Supabase returned invalid paid-request details."
                )
            return self._from_admin_record(result)
        except DeliveryRequestRepositoryError as exc:
            raise DeliveryRequestRetrievalError(str(exc)) from exc

    async def accept_paid_request(
        self,
        request_id: str,
        admin_telegram_user_id: int,
    ) -> AdminDeliveryRequest | None:
        if admin_telegram_user_id <= 0:
            raise DeliveryRequestStatusUpdateError("A valid administrator ID is required.")
        try:
            result = await self._request_rpc(
                "accept_paid_delivery_request",
                {
                    "p_request_id": request_id,
                    "p_admin_telegram_user_id": admin_telegram_user_id,
                },
            )
            if result is None:
                return None
            if not isinstance(result, dict):
                raise DeliveryRequestRepositoryError(
                    "Supabase returned invalid request-acceptance details."
                )
            return self._from_admin_record(result)
        except DeliveryRequestRepositoryError as exc:
            raise DeliveryRequestStatusUpdateError(str(exc)) from exc

    async def _list_admin_dispatch_requests(
        self, request_group: str, *, limit: int, offset: int
    ) -> AdminDeliveryRequestPage:
        if request_group not in {"accepted", "in_progress"}:
            raise DeliveryRequestRetrievalError("A valid dispatch request group is required.")
        try:
            result = await self._request_rpc(
                "list_admin_dispatch_requests",
                {
                    "p_request_group": request_group,
                    "p_limit": max(1, min(limit, 20)),
                    "p_offset": max(0, offset),
                },
            )
            if not isinstance(result, dict):
                raise DeliveryRequestRepositoryError("Supabase returned an invalid dispatch page.")
            rows, total = result.get("requests"), result.get("total")
            if (
                not isinstance(rows, list)
                or any(not isinstance(row, dict) for row in rows)
                or not isinstance(total, int)
                or total < 0
            ):
                raise DeliveryRequestRepositoryError(
                    "Supabase returned incomplete dispatch pagination data."
                )
            return AdminDeliveryRequestPage(
                requests=tuple(self._from_admin_record(row) for row in rows),
                total=total,
            )
        except DeliveryRequestRepositoryError as exc:
            raise DeliveryRequestRetrievalError(str(exc)) from exc

    async def list_admin_dispatch_requests(
        self, request_group: str, *, limit: int, offset: int
    ) -> AdminDeliveryRequestPage:
        return await self._list_admin_dispatch_requests(
            request_group, limit=limit, offset=offset
        )

    async def get_admin_dispatch_request(
        self, request_id: str, request_group: str
    ) -> AdminDeliveryRequest | None:
        try:
            result = await self._request_rpc(
                "get_admin_dispatch_request",
                {"p_request_id": request_id, "p_request_group": request_group},
            )
            if result is None:
                return None
            if not isinstance(result, dict):
                raise DeliveryRequestRepositoryError("Supabase returned invalid dispatch details.")
            return self._from_admin_record(result)
        except DeliveryRequestRepositoryError as exc:
            raise DeliveryRequestRetrievalError(str(exc)) from exc

    async def assign_courier(
        self, request_id: str, admin_telegram_user_id: int,
        courier_telegram_user_id: int, *, idempotency_key: str
    ) -> AdminDeliveryRequest | None:
        _validate_operation_key(idempotency_key)
        if admin_telegram_user_id <= 0 or courier_telegram_user_id <= 0:
            raise DeliveryRequestStatusUpdateError(
                "Valid administrator and courier IDs are required."
            )
        try:
            result = await self._request_rpc(
                "assign_courier_to_delivery_request",
                {
                    "p_request_id": request_id,
                    "p_admin_telegram_user_id": admin_telegram_user_id,
                    "p_courier_telegram_user_id": courier_telegram_user_id,
                    "p_idempotency_key": idempotency_key,
                },
            )
            if result is None:
                return None
            if not isinstance(result, dict):
                raise DeliveryRequestRepositoryError(
                    "Supabase returned invalid courier assignment details."
                )
            return self._from_admin_record(result)
        except DeliveryRequestRepositoryError as exc:
            raise DeliveryRequestStatusUpdateError(str(exc)) from exc

    async def reassign_courier(
        self, request_id: str, admin_telegram_user_id: int,
        expected_courier_telegram_user_id: int, new_courier_telegram_user_id: int,
        reason: str, *, idempotency_key: str
    ) -> AdminDeliveryRequest | None:
        _validate_operation_key(idempotency_key)
        normalized_reason = _validate_operation_reason(reason)
        if min(
            admin_telegram_user_id,
            expected_courier_telegram_user_id,
            new_courier_telegram_user_id,
        ) <= 0:
            raise DeliveryRequestStatusUpdateError(
                "Valid administrator and courier IDs are required."
            )
        try:
            result = await self._request_rpc(
                "reassign_delivery_request_courier",
                {
                    "p_request_id": request_id,
                    "p_admin_telegram_user_id": admin_telegram_user_id,
                    "p_expected_courier_telegram_user_id": expected_courier_telegram_user_id,
                    "p_new_courier_telegram_user_id": new_courier_telegram_user_id,
                    "p_reason": normalized_reason,
                    "p_idempotency_key": idempotency_key,
                },
            )
            if result is None:
                return None
            if not isinstance(result, dict):
                raise DeliveryRequestRepositoryError(
                    "Supabase returned invalid courier reassignment details."
                )
            return self._from_admin_record(result)
        except DeliveryRequestRepositoryError as exc:
            raise DeliveryRequestStatusUpdateError(str(exc)) from exc

    async def _list_courier_requests(
        self, courier_telegram_id: int, *, limit: int, offset: int, request_group: str
    ) -> CourierDeliveryRequestPage:
        if courier_telegram_id <= 0:
            raise DeliveryRequestRetrievalError("A valid courier Telegram ID is required.")
        try:
            result = await self._request_rpc(
                "list_courier_delivery_requests",
                {
                    "p_courier_telegram_id": courier_telegram_id,
                    "p_request_group": request_group,
                    "p_limit": max(1, min(limit, 20)),
                    "p_offset": max(0, offset),
                },
            )
            if not isinstance(result, dict):
                raise DeliveryRequestRepositoryError("Supabase returned an invalid courier page.")
            rows, total = result.get("requests"), result.get("total")
            if (
                not isinstance(rows, list)
                or any(not isinstance(row, dict) for row in rows)
                or not isinstance(total, int)
                or total < 0
            ):
                raise DeliveryRequestRepositoryError(
                    "Supabase returned incomplete courier pagination data."
                )
            return CourierDeliveryRequestPage(
                requests=tuple(self._from_courier_record(row) for row in rows),
                total=total,
            )
        except DeliveryRequestRepositoryError as exc:
            raise DeliveryRequestRetrievalError(str(exc)) from exc

    async def list_active_for_courier(
        self, courier_telegram_id: int, *, limit: int, offset: int
    ) -> CourierDeliveryRequestPage:
        return await self._list_courier_requests(
            courier_telegram_id, limit=limit, offset=offset, request_group="active"
        )

    async def list_history_for_courier(
        self, courier_telegram_id: int, *, limit: int, offset: int
    ) -> CourierDeliveryRequestPage:
        return await self._list_courier_requests(
            courier_telegram_id, limit=limit, offset=offset, request_group="history"
        )

    async def get_for_courier(
        self, request_id: str, courier_telegram_id: int
    ) -> CourierDeliveryRequest | None:
        try:
            result = await self._request_rpc(
                "get_courier_delivery_request",
                {"p_request_id": request_id, "p_courier_telegram_id": courier_telegram_id},
            )
            if result is None:
                return None
            if not isinstance(result, dict):
                raise DeliveryRequestRepositoryError(
                    "Supabase returned invalid courier delivery details."
                )
            return self._from_courier_record(result)
        except DeliveryRequestRepositoryError as exc:
            raise DeliveryRequestRetrievalError(str(exc)) from exc

    async def report_delivery(
        self, request_id: str, courier_telegram_id: int, *, idempotency_key: str
    ) -> CourierDeliveryRequest | None:
        _validate_operation_key(idempotency_key)
        if courier_telegram_id <= 0:
            raise DeliveryRequestStatusUpdateError("A valid courier ID is required.")
        try:
            result = await self._request_rpc(
                "report_delivery_to_customer",
                {
                    "p_request_id": request_id,
                    "p_courier_telegram_id": courier_telegram_id,
                    "p_idempotency_key": idempotency_key,
                },
            )
            if result is None:
                return None
            if not isinstance(result, dict):
                raise DeliveryRequestRepositoryError(
                    "Supabase returned invalid delivery report details."
                )
            return self._from_courier_record(result)
        except DeliveryRequestRepositoryError as exc:
            raise DeliveryRequestStatusUpdateError(str(exc)) from exc

    async def confirm_delivery(
        self, request_id: str, customer_telegram_id: int,
        admin_telegram_user_ids: tuple[int, ...], *, idempotency_key: str
    ) -> CustomerDeliveryRequest | None:
        _validate_operation_key(idempotency_key)
        if customer_telegram_id <= 0 or any(user_id <= 0 for user_id in admin_telegram_user_ids):
            raise DeliveryRequestStatusUpdateError(
                "Valid customer and administrator IDs are required."
            )
        try:
            result = await self._request_rpc(
                "confirm_delivery_receipt",
                {
                    "p_request_id": request_id,
                    "p_customer_telegram_id": customer_telegram_id,
                    "p_admin_telegram_user_ids": list(admin_telegram_user_ids),
                    "p_idempotency_key": idempotency_key,
                },
            )
            if result is None:
                return None
            if not isinstance(result, dict):
                raise DeliveryRequestRepositoryError(
                    "Supabase returned invalid customer confirmation details."
                )
            return self._from_customer_record(result)
        except DeliveryRequestRepositoryError as exc:
            raise DeliveryRequestStatusUpdateError(str(exc)) from exc

    async def report_courier_unable_to_deliver(
        self, request_id: str, courier_telegram_id: int, reason: str,
        admin_telegram_user_ids: tuple[int, ...], *, idempotency_key: str
    ) -> bool:
        _validate_operation_key(idempotency_key)
        normalized_reason = _validate_operation_reason(reason)
        if courier_telegram_id <= 0 or any(user_id <= 0 for user_id in admin_telegram_user_ids):
            raise DeliveryRequestStatusUpdateError(
                "Valid courier and administrator IDs are required."
            )
        try:
            result = await self._request_rpc(
                "report_courier_unable_to_deliver",
                {
                    "p_request_id": request_id,
                    "p_courier_telegram_id": courier_telegram_id,
                    "p_reason": normalized_reason,
                    "p_admin_telegram_user_ids": list(admin_telegram_user_ids),
                    "p_idempotency_key": idempotency_key,
                },
            )
            return result is True
        except DeliveryRequestRepositoryError as exc:
            raise DeliveryRequestStatusUpdateError(str(exc)) from exc

    async def report_customer_delivery_problem(
        self, request_id: str, customer_telegram_id: int, reason: str,
        admin_telegram_user_ids: tuple[int, ...], *, idempotency_key: str
    ) -> bool:
        _validate_operation_key(idempotency_key)
        normalized_reason = _validate_operation_reason(reason)
        if customer_telegram_id <= 0 or any(user_id <= 0 for user_id in admin_telegram_user_ids):
            raise DeliveryRequestStatusUpdateError(
                "Valid customer and administrator IDs are required."
            )
        try:
            result = await self._request_rpc(
                "report_customer_delivery_problem",
                {
                    "p_request_id": request_id,
                    "p_customer_telegram_id": customer_telegram_id,
                    "p_reason": normalized_reason,
                    "p_admin_telegram_user_ids": list(admin_telegram_user_ids),
                    "p_idempotency_key": idempotency_key,
                },
            )
            return result is True
        except DeliveryRequestRepositoryError as exc:
            raise DeliveryRequestStatusUpdateError(str(exc)) from exc

    async def transition_status(
        self,
        request_id: str,
        expected_status: DeliveryRequestStatus,
        target_status: DeliveryRequestStatus,
    ) -> DeliveryRequest | None:
        try:
            if target_status not in ALLOWED_DELIVERY_STATUS_TRANSITIONS[expected_status]:
                current = await self.get(request_id)
                if current is not None and current.status is target_status:
                    return current
                return None
            result = await self._request_rpc(
                "transition_delivery_request_status",
                {
                    "p_request_id": request_id,
                    "p_expected_status": expected_status.value,
                    "p_target_status": target_status.value,
                },
            )
            if result is None:
                return None
            if not isinstance(result, dict):
                raise DeliveryRequestRepositoryError(
                    "Supabase returned invalid lifecycle transition details."
                )
            return self._from_record(result)
        except DeliveryRequestRepositoryError as exc:
            raise DeliveryRequestStatusUpdateError(str(exc)) from exc

    async def update_status(
        self,
        request_id: str,
        status: DeliveryRequestStatus,
    ) -> DeliveryRequest | None:
        try:
            current = await self.get(request_id)
            if current is None:
                return None
            return await self.transition_status(request_id, current.status, status)
        except DeliveryRequestRepositoryError as exc:
            raise DeliveryRequestStatusUpdateError(str(exc)) from exc
