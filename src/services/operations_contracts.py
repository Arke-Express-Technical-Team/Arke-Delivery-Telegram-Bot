"""Contracts for customer support and administrator operations views."""

from typing import Any, Protocol


class OperationsRepositoryError(Exception):
    """Base failure for support and operational visibility persistence."""


class OperationsRepository(Protocol):
    async def create_customer_delivery_support_issue(
        self,
        request_id: str,
        customer_telegram_id: int,
        description: str,
        admin_telegram_user_ids: tuple[int, ...],
        *,
        idempotency_key: str,
    ) -> dict[str, Any] | None: ...

    async def get_customer_support_issue_reference(
        self, request_id: str, customer_telegram_id: int, idempotency_key: str
    ) -> dict[str, Any] | None: ...

    async def list_admin_delivery_exceptions(
        self, *, limit: int, offset: int
    ) -> dict[str, Any]: ...

    async def get_admin_delivery_support_issue(
        self, issue_id: str
    ) -> dict[str, Any] | None: ...

    async def resolve_delivery_support_issue(
        self,
        issue_id: str,
        admin_telegram_user_id: int,
        resolution: str,
        *,
        idempotency_key: str,
    ) -> bool: ...

    async def get_admin_operations_dashboard(
        self, status: str, *, limit: int, offset: int
    ) -> dict[str, Any]: ...

    async def enqueue_customer_confirmation_reminders(
        self, reminder_hours: int, admin_telegram_user_ids: tuple[int, ...]
    ) -> int: ...
