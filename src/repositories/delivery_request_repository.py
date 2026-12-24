"""In-memory and Supabase-backed delivery request repositories."""
import uuid
from dataclasses import replace
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
from typing import Any

import aiohttp

from models.delivery import (
    DeliveryRequest,
    Location,
    LocationCategory,
    PricingResult,
    DeliveryRequestStatus,
)
from services.contracts import (
    DeliveryRequestRepository,
    DeliveryRequestRepositoryError,
    DeliveryRequestRetrievalError,
    DeliveryRequestSaveError,
    DeliveryDeliveryRequestStatusUpdateError,
)


def _validate_customer_identity(request: DeliveryRequest) -> None:
    if request.customer_telegram_id is None or request.customer_telegram_id <= 0:
        raise DeliveryRequestSaveError(
            "A valid Telegram customer ID is required to save a delivery request."
        )


class InMemoryDeliveryRequestRepository(DeliveryRequestRepository):
    """In-memory implementation for unit tests; data is not durable."""

    def __init__(self) -> None:
        self._storage: dict[str, DeliveryRequest] = {}

    async def create(self, request: DeliveryRequest) -> str:
        _validate_customer_identity(request)
        request_id = str(uuid.uuid4())
        self._storage[request_id] = request
        return request_id

    async def get(self, request_id: str) -> DeliveryRequest | None:
        return self._storage.get(request_id)

    async def update_status(
        self,
        request_id: str,
        status: DeliveryRequestStatus,
    ) -> DeliveryRequest | None:
        request = await self.get(request_id)
        if request is None:
            return None
        updated_request = replace(request, status=status)
        self._storage[request_id] = updated_request
        return updated_request


class SupabaseDeliveryRequestRepository(DeliveryRequestRepository):
    """Persist delivery requests through Supabase's server-side REST API.

    The service-role credential is accepted only by this backend repository and must
    never be exposed to Telegram clients or committed to source control.
    """

    def __init__(self, supabase_url: str, service_role_key: str) -> None:
        self._rest_url = f"{supabase_url.rstrip('/')}/rest/v1/delivery_requests"
        self._service_role_key = service_role_key

    def _headers(self) -> dict[str, str]:
        return {
            "apikey": self._service_role_key,
            "Authorization": f"Bearer {self._service_role_key}",
            "Content-Type": "application/json",
            "Prefer": "return=representation",
        }

    async def _request_rows(
        self,
        method: str,
        *,
        params: dict[str, str] | None = None,
        payload: dict[str, Any] | None = None,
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
                    headers=self._headers(),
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

    @staticmethod
    def _to_record(request: DeliveryRequest) -> dict[str, Any]:
        _validate_customer_identity(request)
        return {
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
                customer_telegram_id=int(row["customer_telegram_id"]),
                customer_telegram_username=row.get("customer_telegram_username"),
                status=DeliveryRequestStatus(row["status"]),
            )
        except (KeyError, ValueError, TypeError, InvalidOperation) as exc:
            raise DeliveryRequestRepositoryError(
                "Supabase returned an incomplete or invalid delivery request."
            ) from exc

    async def create(self, request: DeliveryRequest) -> str:
        """Insert a delivery request and return its database-generated UUID."""
        payload = self._to_record(request)
        try:
            rows = await self._request_rows("POST", payload=payload)
            if not rows or not rows[0].get("id"):
                raise DeliveryRequestRepositoryError(
                    "Supabase did not return a delivery request identifier."
                )
            return str(rows[0]["id"])
        except DeliveryRequestRepositoryError as exc:
            raise DeliveryRequestSaveError(str(exc)) from exc

    async def get(self, request_id: str) -> DeliveryRequest | None:
        """Retrieve one delivery request by its UUID."""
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

    async def update_status(
        self,
        request_id: str,
        status: DeliveryRequestStatus,
    ) -> DeliveryRequest | None:
        """Update one delivery request's lifecycle status."""
        payload = {
            "status": status.value,
            "updated_at": datetime.now(UTC).isoformat(),
        }
        try:
            rows = await self._request_rows(
                "PATCH",
                params={"id": f"eq.{request_id}", "select": "*"},
                payload=payload,
            )
            if not rows:
                return None
            if len(rows) != 1:
                raise DeliveryRequestRepositoryError(
                    "Supabase updated more than one request for a unique identifier."
                )
            return self._from_record(rows[0])
        except DeliveryRequestRepositoryError as exc:
            raise DeliveryDeliveryRequestStatusUpdateError(str(exc)) from exc
