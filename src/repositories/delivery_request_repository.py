"""Delivery request repository implementations.

This module provides repository implementations for the DeliveryRequestRepository
protocol defined in services/contracts.py.

NOTE: The InMemoryDeliveryRequestRepository is a TEMPORARY implementation
for development and testing only. It must be replaced with a persistent
database implementation once the storage technology is approved.
"""
import uuid

from models.delivery import DeliveryRequest
from services.contracts import DeliveryRequestRepository, DeliveryRequestSaveError


class InMemoryDeliveryRequestRepository(DeliveryRequestRepository):
    """In-memory implementation of DeliveryRequestRepository.

    TEMPORARY: This implementation stores requests in a local dictionary
    and will lose all data on process restart. It is intended ONLY for
    development, testing, and CI environments. A persistent database
    implementation must replace this before production use.

    The repository assigns a UUID to each saved request and returns it
    as the request ID.
    """

    def __init__(self) -> None:
        self._storage: dict[str, DeliveryRequest] = {}

    async def create(self, request: DeliveryRequest) -> str:
        """Save a delivery request and return its unique ID.

        Args:
            request: The delivery request to persist.

        Returns:
            str: A unique identifier for the saved request.

        Raises:
            DeliveryRequestSaveError: If the request cannot be saved.
        """
        request_id = str(uuid.uuid4())

        try:
            self._storage[request_id] = request
        except Exception as e:
            raise DeliveryRequestSaveError(
                "Unable to save delivery request."
            ) from e

        return request_id
