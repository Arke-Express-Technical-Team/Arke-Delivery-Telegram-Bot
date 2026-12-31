"""Durable Paystack webhook queue and Telegram notification outbox."""

from typing import Any

import aiohttp

from services.contracts import PaymentRepositoryError


class SupabaseWebhookRepository:
    """PostgREST RPC adapter for the durable webhook queue and notification outbox."""

    def __init__(self, supabase_url: str, service_role_key: str) -> None:
        self._rpc_root = f"{supabase_url.rstrip('/')}/rest/v1/rpc"
        self._service_role_key = service_role_key

    def _headers(self) -> dict[str, str]:
        return {
            "apikey": self._service_role_key,
            "Authorization": f"Bearer {self._service_role_key}",
            "Content-Type": "application/json",
        }

    async def _rpc(self, function: str, payload: dict[str, Any]) -> Any:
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
        except (aiohttp.ClientError, TimeoutError, ValueError, TypeError) as exc:
            raise PaymentRepositoryError(
                f"Unable to execute Supabase RPC {function}."
            ) from exc

    async def enqueue_event(
        self,
        *,
        provider_event_id: str,
        event_type: str,
        payment_reference: str | None,
        payload: dict[str, Any],
    ) -> dict[str, Any]:
        result = await self._rpc(
            "enqueue_paystack_webhook_event",
            {
                "p_provider_event_id": provider_event_id,
                "p_event_type": event_type,
                "p_payment_reference": payment_reference,
                "p_payload": payload,
            },
        )
        if not isinstance(result, dict) or not result.get("id"):
            raise PaymentRepositoryError("Supabase did not return the queued webhook event.")
        return result

    async def claim_events(self, limit: int = 10) -> list[dict[str, Any]]:
        result = await self._rpc("claim_paystack_webhook_events", {"p_limit": limit})
        if not isinstance(result, list) or any(not isinstance(row, dict) for row in result):
            raise PaymentRepositoryError("Supabase returned an invalid webhook queue batch.")
        return result

    async def complete_event(
        self,
        *,
        event_id: str,
        payment_reference: str | None,
        successful: bool,
        provider_transaction_id: str | None = None,
        payment_method: str | None = None,
        provider_metadata: dict[str, Any] | None = None,
        admin_telegram_user_ids: tuple[int, ...] = (),
    ) -> dict[str, Any]:
        result = await self._rpc(
            "complete_paystack_webhook_event",
            {
                "p_event_id": event_id,
                "p_payment_reference": payment_reference,
                "p_successful": successful,
                "p_provider_transaction_id": provider_transaction_id,
                "p_payment_method": payment_method,
                "p_provider_metadata": provider_metadata or {},
                "p_admin_telegram_user_ids": list(admin_telegram_user_ids),
            },
        )
        if not isinstance(result, dict):
            raise PaymentRepositoryError("Supabase returned an invalid webhook completion result.")
        return result

    async def retry_event(self, event_id: str, error: str) -> None:
        await self._rpc(
            "retry_paystack_webhook_event",
            {"p_event_id": event_id, "p_error": error[:1000]},
        )

    async def claim_notifications(self, limit: int = 20) -> list[dict[str, Any]]:
        result = await self._rpc(
            "claim_payment_notification_outbox",
            {"p_limit": limit},
        )
        if not isinstance(result, list) or any(not isinstance(row, dict) for row in result):
            raise PaymentRepositoryError("Supabase returned an invalid notification batch.")
        return result

    async def mark_notification_sent(self, notification_id: str) -> None:
        await self._rpc(
            "mark_payment_notification_sent",
            {"p_notification_id": notification_id},
        )

    async def retry_notification(self, notification_id: str, error: str) -> None:
        await self._rpc(
            "retry_payment_notification",
            {"p_notification_id": notification_id, "p_error": error[:1000]},
        )
