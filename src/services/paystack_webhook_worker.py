"""Background processing for durable Paystack events and Telegram notifications."""

import asyncio
import logging
from collections.abc import Awaitable, Callable
from html import escape
from typing import Any

from aiogram import Bot

from bot.keyboards.admin import build_admin_notification_keyboard
from bot.keyboards.admin_dispatch import build_admin_dispatch_notification_keyboard
from bot.keyboards.admin_operations import build_admin_exception_notification_keyboard
from bot.keyboards.courier import build_courier_notification_keyboard
from bot.keyboards.customer_deliveries import build_customer_delivery_confirmation_keyboard
from bot.messages import (
    ADMIN_PAID_REQUEST_NOTIFICATION_MESSAGE,
    COURIER_ASSIGNED_NOTIFICATION,
    COURIER_REASSIGNED_PREVIOUS,
    COURIER_REPORTED_CUSTOMER,
    COURIER_UNABLE_ADMIN,
    CUSTOMER_CONFIRMATION_OVERDUE_ADMIN,
    CUSTOMER_CONFIRMATION_REMINDER_MESSAGE,
    CUSTOMER_DELIVERY_DISPATCHED,
    CUSTOMER_DELIVERY_PROBLEM_ADMIN,
    CUSTOMER_SUPPORT_ISSUE_ADMIN,
    DELIVERY_ACCEPTED_MESSAGE_TEMPLATE,
    DELIVERY_COMPLETED_ADMIN,
    DELIVERY_COMPLETED_COURIER,
    DELIVERY_COMPLETED_CUSTOMER,
    PAYMENT_SUCCESS_MESSAGE,
    SUPPORT_ISSUE_RESOLVED_CUSTOMER,
)
from models.delivery import PaymentAttempt, PaymentMethod
from repositories.webhook_repository import SupabaseWebhookRepository
from services.contracts import PaymentRepository
from services.paystack_service import PaystackPaymentService
from services.telegram_username_service import (
    USERNAME_UNAVAILABLE_LABEL,
    TelegramUsernameResolver,
)

logger = logging.getLogger(__name__)


class PaystackWebhookWorker:
    """Processes provider events and durable Telegram notifications independently."""

    def __init__(
        self,
        payment_service: PaystackPaymentService,
        payment_repository: PaymentRepository,
        webhook_repository: SupabaseWebhookRepository,
        bot: Bot,
        *,
        admin_telegram_user_ids: frozenset[int] = frozenset(),
        poll_interval: float = 1.0,
        pending_attempts: Callable[[str | None], Awaitable[list[PaymentAttempt]]] | None = None,
        telegram_username_resolver: TelegramUsernameResolver | None = None,
    ) -> None:
        self._payment_service = payment_service
        self._payments = payment_repository
        self._webhooks = webhook_repository
        self._bot = bot
        self._admin_telegram_user_ids = admin_telegram_user_ids
        self._poll_interval = poll_interval
        self._telegram_username_resolver = (
            telegram_username_resolver or TelegramUsernameResolver(bot)
        )
        self._pending_attempts = pending_attempts

    async def run_once(self) -> None:
        """Process one bounded batch; database leases coordinate multiple workers."""
        # Each queue can make progress when the other queue's RPC is unavailable.
        results = await asyncio.gather(
            self._process_events(), self._send_notifications(), return_exceptions=True
        )
        for result in results:
            if isinstance(result, asyncio.CancelledError):
                raise result
            if isinstance(result, Exception):
                logger.error("Paystack queue iteration failed", exc_info=result)

    async def _process_events(self) -> None:
        events = await self._webhooks.claim_events()
        for event in events:
            await self._process_event(event)

    async def _send_notifications(self) -> None:
        notifications = await self._webhooks.claim_notifications()
        for notification in notifications:
            await self._send_notification(notification)

    async def run_forever(self) -> None:
        """Poll durable work until the application cancels this task."""
        async with asyncio.TaskGroup() as tasks:
            if self._pending_attempts is not None:
                tasks.create_task(self._reconcile_forever())
            await self._poll_queues()

    async def _reconcile_forever(self) -> None:
        assert self._pending_attempts is not None
        while True:
            cursor: str | None = None
            try:
                while True:
                    attempts = await self._pending_attempts(cursor)
                    if not attempts:
                        break
                    for attempt in attempts:
                        try:
                            await self._payment_service.reconcile_pending_attempt(attempt)
                        except Exception:
                            logger.exception(
                                "Could not reconcile payment %s", attempt.provider_reference
                            )
                    cursor = attempts[-1].provider_reference
            except Exception:
                logger.exception("Could not scan pending payments")
            await asyncio.sleep(300)

    async def _poll_queues(self) -> None:
        while True:
            try:
                await self.run_once()
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.exception("Paystack webhook/outbox worker iteration failed")
            await asyncio.sleep(self._poll_interval)

    async def _process_event(self, event: dict[str, Any]) -> None:
        event_id = str(event["id"])
        event_type = str(event["event_type"])
        payload = event.get("payload")
        data = payload.get("data") if isinstance(payload, dict) else None
        reference_value = data.get("reference") if isinstance(data, dict) else None
        reference = reference_value if isinstance(reference_value, str) else None

        try:
            payment = (
                await self._payments.get_by_reference(reference)
                if reference is not None
                else None
            )
            successful = event_type == "charge.success" and payment is not None
            transaction_id: str | None = None
            payment_method: str | None = None
            metadata: dict[str, Any] = {}

            if successful and reference is not None and payment is not None:
                verified = await self._payment_service._verify_successful_transaction(
                    reference,
                    payment,
                )
                raw_transaction_id = verified.get("id")
                if raw_transaction_id is not None:
                    transaction_id = str(raw_transaction_id)
                channel = verified.get("channel")
                if isinstance(channel, str):
                    metadata = dict(payment.provider_metadata)
                    metadata["channel"] = channel
                    if channel == "card":
                        payment_method = PaymentMethod.CARD.value
                    elif channel in {"bank", "bank_transfer"}:
                        payment_method = PaymentMethod.BANK_TRANSFER.value

            await self._webhooks.complete_event(
                event_id=event_id,
                payment_reference=reference,
                successful=successful,
                provider_transaction_id=transaction_id,
                payment_method=payment_method,
                provider_metadata=metadata,
                admin_telegram_user_ids=tuple(sorted(self._admin_telegram_user_ids)),
            )
        except Exception as exc:
            logger.exception("Could not process Paystack event %s", event_id)
            await self._webhooks.retry_event(event_id, str(exc))

    async def _send_notification(self, notification: dict[str, Any]) -> None:
        notification_id = str(notification["id"])
        try:
            chat_id = int(notification["telegram_chat_id"])
            request_id = str(notification["delivery_request_id"])
            notification_type = notification.get("notification_type", "payment_success")

            if notification_type == "admin_paid_request":
                delivery = await self._payment_service.get_delivery_request_for_notification(
                    request_id
                )
                delivery_fee = (
                    f"{delivery.price.currency} {delivery.price.amount:,.2f}"
                )
                await self._bot.send_message(
                    chat_id,
                    ADMIN_PAID_REQUEST_NOTIFICATION_MESSAGE.format(
                        request_code=delivery.reference_code,
                        pickup_name=delivery.pickup.name,
                        dropoff_name=delivery.dropoff.name,
                        delivery_fee=delivery_fee,
                    ),
                    reply_markup=build_admin_notification_keyboard(request_id),
                )
            elif notification_type == "delivery_accepted":
                request_code = await self._payment_service.get_delivery_reference_code(
                    request_id
                )
                await self._bot.send_message(
                    chat_id,
                    DELIVERY_ACCEPTED_MESSAGE_TEMPLATE.format(
                        request_code=escape(request_code)
                    ),
                    parse_mode="HTML",
                )
            elif notification_type == "payment_success":
                request_code = await self._payment_service.get_delivery_reference_code(
                    request_id
                )
                await self._bot.send_message(
                    chat_id,
                    PAYMENT_SUCCESS_MESSAGE.format(request_code=request_code),
                )
            elif notification_type in {
                "delivery_dispatched_customer",
                "delivery_assigned_courier",
                "delivery_reassigned_courier",
                "delivery_reported_customer",
                "delivery_completed_customer",
                "delivery_completed_courier",
                "delivery_completed_admin",
                "courier_unable_to_deliver_admin",
                "customer_delivery_problem_admin",
                "customer_support_issue_admin",
                "support_issue_resolved_customer",
                "customer_confirmation_reminder_customer",
                "customer_confirmation_overdue_admin",
            }:
                delivery = await self._payment_service.get_delivery_request_for_notification(
                    request_id
                )
                request_code = escape(delivery.reference_code or request_id)
                payload = notification.get("notification_payload")
                payload = payload if isinstance(payload, dict) else {}
                if notification_type == "delivery_dispatched_customer":
                    await self._bot.send_message(
                        chat_id,
                        CUSTOMER_DELIVERY_DISPATCHED.format(request_code=request_code),
                        parse_mode="HTML",
                    )
                elif notification_type == "delivery_assigned_courier":
                    await self._bot.send_message(
                        chat_id,
                        COURIER_ASSIGNED_NOTIFICATION.format(
                            request_code=request_code,
                            pickup_name=escape(delivery.pickup.name),
                            dropoff_name=escape(delivery.dropoff.name),
                            currency=escape(delivery.price.currency),
                            amount=delivery.price.amount,
                        ),
                        reply_markup=build_courier_notification_keyboard(),
                        parse_mode="HTML",
                    )
                elif notification_type == "delivery_reassigned_courier":
                    is_previous = payload.get("role") == "previous"
                    await self._bot.send_message(
                        chat_id,
                        (
                            COURIER_REASSIGNED_PREVIOUS.format(request_code=request_code)
                            if is_previous
                            else COURIER_ASSIGNED_NOTIFICATION.format(
                                request_code=request_code,
                                pickup_name=escape(delivery.pickup.name),
                                dropoff_name=escape(delivery.dropoff.name),
                                currency=escape(delivery.price.currency),
                                amount=delivery.price.amount,
                            )
                        ),
                        reply_markup=(
                            None if is_previous else build_courier_notification_keyboard()
                        ),
                        parse_mode="HTML" if not is_previous else None,
                    )
                elif notification_type == "delivery_reported_customer":
                    await self._bot.send_message(
                        chat_id,
                        COURIER_REPORTED_CUSTOMER.format(request_code=request_code),
                        reply_markup=build_customer_delivery_confirmation_keyboard(request_id),
                        parse_mode="HTML",
                    )
                elif notification_type == "delivery_completed_customer":
                    await self._bot.send_message(
                        chat_id,
                        DELIVERY_COMPLETED_CUSTOMER.format(request_code=request_code),
                        parse_mode="HTML",
                    )
                elif notification_type == "delivery_completed_courier":
                    await self._bot.send_message(
                        chat_id,
                        DELIVERY_COMPLETED_COURIER.format(request_code=request_code),
                    )
                elif notification_type == "delivery_completed_admin":
                    await self._bot.send_message(
                        chat_id,
                        DELIVERY_COMPLETED_ADMIN.format(request_code=request_code),
                    )
                elif notification_type == "courier_unable_to_deliver_admin":
                    raw_courier_id = payload.get("courier_id")
                    courier_id = (
                        raw_courier_id
                        if isinstance(raw_courier_id, int)
                        and not isinstance(raw_courier_id, bool)
                        else None
                    )
                    courier_username = (
                        await self._telegram_username_resolver.resolve_display_username(
                            courier_id
                        )
                        if courier_id is not None and courier_id > 0
                        else USERNAME_UNAVAILABLE_LABEL
                    )
                    await self._bot.send_message(
                        chat_id,
                        COURIER_UNABLE_ADMIN.format(
                            request_code=request_code,
                            courier_username=escape(courier_username),
                            reason=escape(str(payload.get("reason", "No reason supplied"))),
                        ),
                        reply_markup=build_admin_dispatch_notification_keyboard(request_id),
                        parse_mode="HTML",
                    )
                elif notification_type == "customer_support_issue_admin":
                    customer_username = (
                        await self._telegram_username_resolver.resolve_display_username(
                            delivery.customer_telegram_id,
                        )
                        if delivery.customer_telegram_id is not None
                        else USERNAME_UNAVAILABLE_LABEL
                    )
                    await self._bot.send_message(
                        chat_id,
                        CUSTOMER_SUPPORT_ISSUE_ADMIN.format(
                            issue_reference=escape(
                                str(payload.get("issue_reference", "Support issue"))
                            ),
                            request_code=request_code,
                            customer_username=escape(customer_username),
                            reason=escape(str(payload.get("reason", "No details supplied"))),
                        ),
                        reply_markup=build_admin_exception_notification_keyboard(),
                        parse_mode="HTML",
                    )
                elif notification_type == "support_issue_resolved_customer":
                    await self._bot.send_message(
                        chat_id,
                        SUPPORT_ISSUE_RESOLVED_CUSTOMER.format(
                            issue_reference=escape(
                                str(payload.get("issue_reference", "Support issue"))
                            ),
                            request_code=request_code,
                            resolution=escape(
                                str(
                                    payload.get(
                                        "resolution",
                                        "The support team reviewed your report.",
                                    )
                                )
                            ),
                        ),
                        parse_mode="HTML",
                    )
                elif notification_type == "customer_confirmation_reminder_customer":
                    await self._bot.send_message(
                        chat_id,
                        CUSTOMER_CONFIRMATION_REMINDER_MESSAGE.format(
                            request_code=request_code
                        ),
                        reply_markup=build_customer_delivery_confirmation_keyboard(request_id),
                        parse_mode="HTML",
                    )
                elif notification_type == "customer_confirmation_overdue_admin":
                    await self._bot.send_message(
                        chat_id,
                        CUSTOMER_CONFIRMATION_OVERDUE_ADMIN.format(
                            request_code=request_code,
                            issue_reference=escape(
                                str(payload.get("issue_reference", "Support issue"))
                            ),
                        ),
                        reply_markup=build_admin_dispatch_notification_keyboard(request_id),
                        parse_mode="HTML",
                    )
                elif notification_type == "customer_delivery_problem_admin":
                    customer_username = (
                        await self._telegram_username_resolver.resolve_display_username(
                            delivery.customer_telegram_id,
                        )
                        if delivery.customer_telegram_id is not None
                        else USERNAME_UNAVAILABLE_LABEL
                    )
                    await self._bot.send_message(
                        chat_id,
                        CUSTOMER_DELIVERY_PROBLEM_ADMIN.format(
                            request_code=request_code,
                            customer_username=escape(customer_username),
                            reason=escape(str(payload.get("reason", "No reason supplied"))),
                        ),
                        reply_markup=build_admin_dispatch_notification_keyboard(request_id),
                        parse_mode="HTML",
                    )
            else:
                raise ValueError("The notification type is not supported.")

            await self._webhooks.mark_notification_sent(notification_id)
        except Exception as exc:
            logger.exception("Could not deliver Telegram notification %s", notification_id)
            await self._webhooks.retry_notification(notification_id, str(exc))
