"""Supabase adapter for support issues and administrator operations."""

from typing import Any

import aiohttp

from services.operations_contracts import OperationsRepository, OperationsRepositoryError


class SupabaseOperationsRepository(OperationsRepository):
    """Calls restricted RPCs; authorization and writes remain at the database boundary."""

    def __init__(self, supabase_url: str, service_role_key: str) -> None:
        self._rpc_url = f"{supabase_url.rstrip('/')}/rest/v1/rpc"
        self._service_role_key = service_role_key

    def _headers(self) -> dict[str, str]:
        return {
            "apikey": self._service_role_key,
            "Authorization": f"Bearer {self._service_role_key}",
            "Content-Type": "application/json",
            "Prefer": "return=representation",
        }

    async def _request_rpc(self, function: str, payload: dict[str, Any]) -> Any:
        try:
            timeout = aiohttp.ClientTimeout(total=15)
            async with aiohttp.ClientSession(timeout=timeout) as session:
                async with session.post(
                    f"{self._rpc_url}/{function}",
                    json=payload,
                    headers=self._headers(),
                ) as response:
                    if response.status != 200:
                        raise OperationsRepositoryError(
                            f"Supabase RPC {function} failed (HTTP {response.status})."
                        )
                    return await response.json()
        except OperationsRepositoryError:
            raise
        except (aiohttp.ClientError, TimeoutError, ValueError, TypeError, AttributeError) as exc:
            raise OperationsRepositoryError(
                f"Unable to execute Supabase RPC {function}."
            ) from exc

    async def create_customer_delivery_support_issue(
        self,
        request_id: str,
        customer_telegram_id: int,
        description: str,
        admin_telegram_user_ids: tuple[int, ...],
        *,
        idempotency_key: str,
    ) -> dict[str, Any] | None:
        normalized = description.strip()
        if (
            customer_telegram_id <= 0
            or not 3 <= len(normalized) <= 500
            or not idempotency_key.strip()
            or len(idempotency_key) > 128
            or any(user_id <= 0 for user_id in admin_telegram_user_ids)
        ):
            raise OperationsRepositoryError("Valid customer support report details are required.")
        result = await self._request_rpc(
            "create_customer_delivery_support_issue",
            {
                "p_request_id": request_id,
                "p_customer_telegram_id": customer_telegram_id,
                "p_description": normalized,
                "p_admin_telegram_user_ids": list(sorted(set(admin_telegram_user_ids))),
                "p_idempotency_key": idempotency_key,
            },
        )
        if result is None:
            return None
        if not isinstance(result, dict) or not isinstance(result.get("reference_code"), str):
            raise OperationsRepositoryError("Supabase returned an invalid support issue.")
        return result

    async def get_customer_support_issue_reference(
        self,
        request_id: str,
        customer_telegram_id: int,
        idempotency_key: str,
    ) -> dict[str, Any] | None:
        if customer_telegram_id <= 0 or not idempotency_key.strip():
            raise OperationsRepositoryError("Valid customer support lookup details are required.")
        result = await self._request_rpc(
            "get_customer_support_issue_reference",
            {
                "p_request_id": request_id,
                "p_customer_telegram_id": customer_telegram_id,
                "p_idempotency_key": idempotency_key,
            },
        )
        if result is None:
            return None
        if not isinstance(result, dict):
            raise OperationsRepositoryError("Supabase returned an invalid support issue reference.")
        return result

    async def list_admin_delivery_exceptions(
        self, *, limit: int, offset: int
    ) -> dict[str, Any]:
        result = await self._request_rpc(
            "list_admin_delivery_exceptions",
            {"p_limit": max(1, min(limit, 20)), "p_offset": max(0, offset)},
        )
        if (
            not isinstance(result, dict)
            or not isinstance(result.get("issues"), list)
            or isinstance(result.get("total"), bool)
            or not isinstance(result.get("total"), int)
            or result["total"] < 0
        ):
            raise OperationsRepositoryError("Supabase returned an invalid exceptions page.")
        return result

    async def get_admin_delivery_support_issue(
        self, issue_id: str
    ) -> dict[str, Any] | None:
        result = await self._request_rpc(
            "get_admin_delivery_support_issue", {"p_issue_id": issue_id}
        )
        if result is None:
            return None
        if not isinstance(result, dict):
            raise OperationsRepositoryError("Supabase returned invalid support issue details.")
        return result

    async def resolve_delivery_support_issue(
        self,
        issue_id: str,
        admin_telegram_user_id: int,
        resolution: str,
        *,
        idempotency_key: str,
    ) -> bool:
        normalized = resolution.strip()
        if (
            admin_telegram_user_id <= 0
            or not 3 <= len(normalized) <= 1000
            or not idempotency_key.strip()
            or len(idempotency_key) > 128
        ):
            raise OperationsRepositoryError("Valid support resolution details are required.")
        result = await self._request_rpc(
            "resolve_delivery_support_issue",
            {
                "p_issue_id": issue_id,
                "p_admin_telegram_user_id": admin_telegram_user_id,
                "p_resolution": normalized,
                "p_idempotency_key": idempotency_key,
            },
        )
        return result is True

    async def get_admin_operations_dashboard(
        self, status: str, *, limit: int, offset: int
    ) -> dict[str, Any]:
        result = await self._request_rpc(
            "get_admin_operations_dashboard",
            {
                "p_status": status,
                "p_limit": max(1, min(limit, 20)),
                "p_offset": max(0, offset),
            },
        )
        if (
            not isinstance(result, dict)
            or not isinstance(result.get("counts"), dict)
            or not isinstance(result.get("requests"), list)
            or not isinstance(result.get("recent_activity"), list)
            or isinstance(result.get("total"), bool)
            or not isinstance(result.get("total"), int)
        ):
            raise OperationsRepositoryError("Supabase returned an invalid operations dashboard.")
        return result

    async def enqueue_customer_confirmation_reminders(
        self,
        reminder_hours: int,
        admin_telegram_user_ids: tuple[int, ...],
    ) -> int:
        if not 1 <= reminder_hours <= 168 or any(
            user_id <= 0 for user_id in admin_telegram_user_ids
        ):
            raise OperationsRepositoryError("Valid reminder configuration is required.")
        result = await self._request_rpc(
            "enqueue_customer_confirmation_reminders",
            {
                "p_reminder_hours": reminder_hours,
                "p_admin_telegram_user_ids": list(sorted(set(admin_telegram_user_ids))),
            },
        )
        if isinstance(result, bool) or not isinstance(result, int) or result < 0:
            raise OperationsRepositoryError("Supabase returned an invalid reminder count.")
        return result
