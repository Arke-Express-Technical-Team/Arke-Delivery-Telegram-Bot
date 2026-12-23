"""Delivery request repository implementations."""
import uuid

import aiohttp

from models.delivery import DeliveryRequest
from services.contracts import DeliveryRequestRepository, DeliveryRequestSaveError


class InMemoryDeliveryRequestRepository(DeliveryRequestRepository):
    """In-memory repository for isolated unit tests and local service tests."""

    def __init__(self) -> None:
        self._storage: dict[str, DeliveryRequest] = {}

    async def create(self, request: DeliveryRequest) -> str:
        request_id = str(uuid.uuid4())
        try:
            self._storage[request_id] = request
        except Exception as exc:
            raise DeliveryRequestSaveError("Unable to save delivery request.") from exc
        return request_id


class SupabaseDeliveryRequestRepository(DeliveryRequestRepository):
    """Persist delivery requests through Supabase's server-side REST API.

    The service-role credential is accepted only by this backend repository and must
    never be exposed to Telegram clients or committed to source control.
    """

    def __init__(self, supabase_url: str, service_role_key: str) -> None:
        self._rest_url = f"{supabase_url.rstrip('/')}/rest/v1/delivery_requests"
        self._service_role_key = service_role_key

    async def create(self, request: DeliveryRequest) -> str:
        payload = {
            "customer_telegram_id": request.customer_telegram_id,
            "customer_telegram_username": request.customer_telegram_username,
            "pickup_location_id": request.pickup.id,
            "pickup_location_name": request.pickup.name,
            "dropoff_location_id": request.dropoff.id,
            "dropoff_location_name": request.dropoff.name,
            "amount": str(request.price.amount),
            "currency": request.price.currency,
        }
        headers = {
            "apikey": self._service_role_key,
            "Authorization": f"Bearer {self._service_role_key}",
            "Content-Type": "application/json",
            "Prefer": "return=representation",
        }
        try:
            timeout = aiohttp.ClientTimeout(total=15)
            async with aiohttp.ClientSession(timeout=timeout) as session:
                async with session.post(self._rest_url, json=payload, headers=headers) as response:
                    if response.status not in (200, 201):
                        raise DeliveryRequestSaveError(
                            "Supabase rejected delivery request persistence "
                            f"(HTTP {response.status})."
                        )
                    rows = await response.json()
                    if not isinstance(rows, list) or not rows or not rows[0].get("id"):
                        raise DeliveryRequestSaveError(
                            "Supabase did not return a delivery request identifier."
                        )
                    return str(rows[0]["id"])
        except DeliveryRequestSaveError:
            raise
        except (aiohttp.ClientError, TimeoutError, ValueError, TypeError, AttributeError) as exc:
            raise DeliveryRequestSaveError("Unable to save delivery request.") from exc
