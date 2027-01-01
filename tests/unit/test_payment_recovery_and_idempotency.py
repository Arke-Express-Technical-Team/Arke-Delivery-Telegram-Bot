"""Regression tests for payment recovery and idempotent delivery confirmation."""

import asyncio
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock
from urllib.parse import parse_qs, urlsplit

import pytest
from aiogram.enums import ParseMode
from aiogram.types import Message

from bot.handlers.delivery import confirm_delivery_handler
from bot.handlers.payment import (
    collect_payment_email_handler,
    retry_or_resume_payment_handler,
)
from bot.handlers.start import start_handler
from bot.states.delivery import DeliveryRequestStates
from models.delivery import (
    DeliveryRequest,
    DeliveryRequestStatus,
    Location,
    LocationCategory,
    PricingResult,
    SavedDeliveryRequest,
)
from repositories.delivery_request_repository import (
    InMemoryDeliveryRequestRepository,
    SupabaseDeliveryRequestRepository,
)
from services.contracts import DeliveryRequestSaveError
from services.delivery_service import DeliveryService
from services.location_service import LocationService
from services.paystack_service import PaystackInitializationError
from services.pricing_service import PricingService


def make_request(
    *,
    customer_id: int = 123456789,
    pickup_id: str = "chapel",
    dropoff_id: str = "deborah",
) -> DeliveryRequest:
    return DeliveryRequest(
        pickup=Location(pickup_id, pickup_id.title(), LocationCategory.OTHER),
        dropoff=Location(dropoff_id, dropoff_id.title(), LocationCategory.FEMALE_HALL),
        price=PricingResult(Decimal("700.00"), "NGN"),
        customer_telegram_id=customer_id,
        customer_telegram_username="test_customer",
        reference_code="ARK-7K3F",
    )


def make_state(data: dict | None = None) -> SimpleNamespace:
    return SimpleNamespace(
        get_data=AsyncMock(return_value=data or {}),
        get_state=AsyncMock(return_value=DeliveryRequestStates.awaiting_confirmation.state),
        clear=AsyncMock(),
        update_data=AsyncMock(),
        set_state=AsyncMock(),
    )


@pytest.mark.asyncio
async def test_confirmation_idempotency_key_returns_one_request_for_concurrent_saves():
    repository = InMemoryDeliveryRequestRepository()
    request = make_request()

    first, second = await asyncio.gather(
        repository.create(request, idempotency_key="telegram:123456789:700"),
        repository.create(request, idempotency_key="telegram:123456789:700"),
    )

    assert first.id == second.id
    assert first.reference_code == second.reference_code
    stored = await repository.get(first.id)
    assert stored is not None
    assert stored.reference_code == first.reference_code


@pytest.mark.asyncio
async def test_confirmation_replay_still_returns_id_after_request_lifecycle_changes():
    repository = InMemoryDeliveryRequestRepository()
    request = make_request()
    saved = await repository.create(
        request,
        idempotency_key="telegram:123456789:700",
    )
    await repository.update_status(saved.id, DeliveryRequestStatus.PAID)

    replayed = await repository.create(
        request,
        idempotency_key="telegram:123456789:700",
    )

    assert replayed.id == saved.id
    assert replayed.reference_code == saved.reference_code
    stored = await repository.get(saved.id)
    assert stored is not None
    assert stored.status is DeliveryRequestStatus.PAID


@pytest.mark.asyncio
async def test_confirmation_idempotency_key_cannot_be_reused_for_another_request():
    repository = InMemoryDeliveryRequestRepository()
    await repository.create(
        make_request(),
        idempotency_key="telegram:123456789:700",
    )

    with pytest.raises(DeliveryRequestSaveError, match="reused"):
        await repository.create(
            make_request(dropoff_id="joshua"),
            idempotency_key="telegram:123456789:700",
        )


@pytest.mark.asyncio
async def test_latest_pending_request_is_scoped_to_customer_and_excludes_paid_requests():
    repository = InMemoryDeliveryRequestRepository()
    first = await repository.create(make_request())
    second = await repository.create(make_request(dropoff_id="joshua"))

    latest = await repository.get_latest_pending_for_customer(123456789)
    other_customer = await repository.get_latest_pending_for_customer(999999)
    paid = await repository.update_status(first.id, DeliveryRequestStatus.PAID)

    assert latest is not None
    assert latest[0] == second.id
    assert latest[1].dropoff.id == "joshua"
    assert other_customer is None
    assert paid is not None
    assert await repository.get_pending_for_customer(first.id, 123456789) is None
    assert (
        await repository.get_pending_for_customer(second.id, 999999)
        is None
    )


@pytest.mark.asyncio
async def test_start_shows_resume_button_for_latest_pending_request():
    message = SimpleNamespace(
        from_user=SimpleNamespace(id=123456789),
        answer=AsyncMock(),
    )
    repository = SimpleNamespace(
        get_latest_pending_for_customer=AsyncMock(
            return_value=("pending-request-123", make_request())
        )
    )

    await start_handler(message, repository)

    keyboard = message.answer.await_args.kwargs["reply_markup"]
    buttons = [button for row in keyboard.inline_keyboard for button in row]
    assert [button.callback_data for button in buttons] == [
        "payment:resume:pending-request-123",
        "deliveries:open",
        "delivery:start",
        "support:help",
    ]


@pytest.mark.asyncio
async def test_resume_payment_reloads_only_the_calling_customers_pending_request():
    callback_message = MagicMock(spec=Message)
    callback_message.answer = AsyncMock()
    callback = SimpleNamespace(
        data="payment:resume:pending-request-123",
        from_user=SimpleNamespace(id=123456789),
        message=callback_message,
        answer=AsyncMock(),
    )
    state = make_state()
    repository = SimpleNamespace(
        get_pending_for_customer=AsyncMock(return_value=make_request())
    )

    await retry_or_resume_payment_handler(callback, state, repository)

    repository.get_pending_for_customer.assert_awaited_once_with(
        "pending-request-123",
        123456789,
    )
    state.clear.assert_awaited_once()
    state.update_data.assert_awaited_once_with(
        delivery_request_id="pending-request-123",
        request_code="ARK-7K3F",
    )
    state.set_state.assert_awaited_once_with(
        DeliveryRequestStates.awaiting_payment_email
    )
    callback_message.answer.assert_awaited_once()
    email_prompt = callback_message.answer.await_args.args[0]
    assert callback_message.answer.await_args.kwargs["parse_mode"] is ParseMode.HTML
    assert "<b>Delivery request:</b> ARK-7K3F" in email_prompt
    assert "<b>Pickup location:</b> Chapel" in email_prompt
    assert "<b>Drop-off location:</b> Deborah" in email_prompt
    assert "<b>Delivery fee:</b> NGN 700.00" in email_prompt
    assert "<b>Payment status:</b> Awaiting payment" in email_prompt
    email_keyboard = callback_message.answer.await_args.kwargs["reply_markup"]
    cancel_button = email_keyboard.inline_keyboard[0][0]
    assert cancel_button.text == "Cancel request"
    assert cancel_button.callback_data == "payment:cancel:pending-request-123"
    callback.answer.assert_awaited_once()


@pytest.mark.asyncio
async def test_resume_payment_rejects_a_request_owned_by_another_customer():
    callback = SimpleNamespace(
        data="payment:retry:someone-elses-request",
        from_user=SimpleNamespace(id=123456789),
        message=None,
        answer=AsyncMock(),
    )
    state = make_state()
    repository = SimpleNamespace(get_pending_for_customer=AsyncMock(return_value=None))

    await retry_or_resume_payment_handler(callback, state, repository)

    callback.answer.assert_awaited_once()
    assert callback.answer.await_args.kwargs["show_alert"] is True
    state.clear.assert_not_awaited()
    state.set_state.assert_not_awaited()


@pytest.mark.asyncio
async def test_checkout_initialization_failure_shows_retry_button_and_keeps_request_state():
    message = SimpleNamespace(
        text="customer@example.com",
        from_user=SimpleNamespace(id=123456789),
        answer=AsyncMock(),
    )
    state = make_state({"delivery_request_id": "delivery-123"})
    payment_service = SimpleNamespace(
        is_configured=True,
        start_checkout=AsyncMock(
            side_effect=PaystackInitializationError("gateway unavailable")
        ),
    )

    await collect_payment_email_handler(
        message,
        state,
        payment_service,
        SimpleNamespace(get_pending_for_customer=AsyncMock(return_value=make_request())),
        owner_telegram_username="tr_ea_su_re",
    )

    keyboard = message.answer.await_args.kwargs["reply_markup"]
    button = keyboard.inline_keyboard[0][0]
    assert button.text == "Retry payment"
    assert button.callback_data == "payment:retry:delivery-123"
    state.clear.assert_not_awaited()


@pytest.mark.asyncio
async def test_missing_payment_configuration_keeps_a_retry_path_for_saved_request():
    message = SimpleNamespace(
        text="customer@example.com",
        from_user=SimpleNamespace(id=123456789),
        answer=AsyncMock(),
    )
    state = make_state({"delivery_request_id": "delivery-456"})
    payment_service = SimpleNamespace(
        is_configured=False,
        start_checkout=AsyncMock(),
    )

    await collect_payment_email_handler(
        message,
        state,
        payment_service,
        SimpleNamespace(get_pending_for_customer=AsyncMock(return_value=make_request())),
        owner_telegram_username="tr_ea_su_re",
    )

    keyboard = message.answer.await_args.kwargs["reply_markup"]
    buttons = [button for row in keyboard.inline_keyboard for button in row]
    assert buttons[0].callback_data == "payment:retry:delivery-456"
    assert buttons[1].text == "Contact Arke Express owner"
    contact_url = urlsplit(buttons[1].url)
    assert contact_url.path == "/tr_ea_su_re"
    prefilled_message = parse_qs(contact_url.query)["text"][0]
    assert "Delivery Request: ARK-7K3F" in prefilled_message
    assert "online checkout" in prefilled_message
    assert prefilled_message.endswith("Thank you.")
    state.clear.assert_awaited_once()
    payment_service.start_checkout.assert_not_awaited()


@pytest.mark.asyncio
async def test_confirmation_passes_stable_telegram_message_id_as_idempotency_key():
    callback_message = MagicMock(spec=Message)
    callback_message.message_id = 700
    callback_message.chat = SimpleNamespace(id=987654321)
    callback_message.answer = AsyncMock()
    callback = SimpleNamespace(
        data="delivery:confirm",
        from_user=SimpleNamespace(id=123456789, username="test_customer"),
        message=callback_message,
        answer=AsyncMock(),
    )
    state = make_state({"pickup_id": "chapel", "dropoff_id": "deborah"})
    repository = SimpleNamespace(
        create=AsyncMock(
            return_value=SavedDeliveryRequest("delivery-123", "ARK-7K3F")
        )
    )

    await confirm_delivery_handler(
        callback,
        state,
        LocationService(),
        DeliveryService(PricingService()),
        repository,
    )

    repository.create.assert_awaited_once()
    assert repository.create.await_args.kwargs["idempotency_key"] == (
        "telegram:987654321:123456789:700"
    )
    state.clear.assert_awaited_once()


@pytest.mark.asyncio
async def test_supabase_duplicate_confirmation_uses_upsert_then_reads_existing_id(monkeypatch):
    request = make_request()
    responses = [
        (200, []),
        (
            200,
            [
                {
                    "id": "existing-delivery-id",
                    "reference_code": "ARK-7K3F",
                    "customer_telegram_id": 123456789,
                    "customer_telegram_username": "test_customer",
                    "pickup_location_id": "chapel",
                    "pickup_location_name": "Chapel",
                    "pickup_location_category": "other",
                    "dropoff_location_id": "deborah",
                    "dropoff_location_name": "Deborah",
                    "dropoff_location_category": "female_hall",
                    "amount": "700.00",
                    "currency": "NGN",
                    "status": "pending_payment",
                }
            ],
        ),
    ]

    class FakeResponse:
        def __init__(self, status: int, payload: object) -> None:
            self.status = status
            self.payload = payload

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args: object):
            return None

        async def json(self):
            return self.payload

    class FakeSession:
        def __init__(self) -> None:
            self.calls: list[dict] = []

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args: object):
            return None

        def request(self, method, url, *, params, json, headers):
            self.calls.append(
                {
                    "method": method,
                    "url": url,
                    "params": params,
                    "json": json,
                    "headers": headers,
                }
            )
            status, payload = responses.pop(0)
            return FakeResponse(status, payload)

    session = FakeSession()
    monkeypatch.setattr(
        "repositories.delivery_request_repository.aiohttp.ClientSession",
        lambda **kwargs: session,
    )
    repository = SupabaseDeliveryRequestRepository(
        "https://project.supabase.co",
        "service-role-secret",
    )

    saved_request = await repository.create(
        request,
        idempotency_key="telegram:123456789:700",
    )

    assert saved_request.id == "existing-delivery-id"
    assert saved_request.reference_code == "ARK-7K3F"
    assert len(session.calls) == 2
    insert_call, lookup_call = session.calls
    assert insert_call["method"] == "POST"
    assert insert_call["params"] == {
        "on_conflict": "confirmation_idempotency_key"
    }
    assert insert_call["headers"]["Prefer"] == (
        "resolution=ignore-duplicates,return=representation"
    )
    assert insert_call["json"]["confirmation_idempotency_key"] == (
        "telegram:123456789:700"
    )
    assert lookup_call["method"] == "GET"
    assert lookup_call["params"] == {
        "confirmation_idempotency_key": "eq.telegram:123456789:700",
        "select": "*",
    }


@pytest.mark.asyncio
async def test_supabase_rejects_confirmation_key_reuse_with_different_request(monkeypatch):
    request = make_request(dropoff_id="joshua")
    responses = [
        (200, []),
        (
            200,
            [
                {
                    "id": "existing-delivery-id",
                    "reference_code": "ARK-7K3F",
                    "customer_telegram_id": 123456789,
                    "customer_telegram_username": "test_customer",
                    "pickup_location_id": "chapel",
                    "pickup_location_name": "Chapel",
                    "pickup_location_category": "other",
                    "dropoff_location_id": "deborah",
                    "dropoff_location_name": "Deborah",
                    "dropoff_location_category": "female_hall",
                    "amount": "700.00",
                    "currency": "NGN",
                    "status": "pending_payment",
                }
            ],
        ),
    ]

    class FakeResponse:
        def __init__(self, status: int, payload: object) -> None:
            self.status = status
            self.payload = payload

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args: object):
            return None

        async def json(self):
            return self.payload

    class FakeSession:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *args: object):
            return None

        def request(self, method, url, *, params, json, headers):
            status, payload = responses.pop(0)
            return FakeResponse(status, payload)

    monkeypatch.setattr(
        "repositories.delivery_request_repository.aiohttp.ClientSession",
        lambda **kwargs: FakeSession(),
    )
    repository = SupabaseDeliveryRequestRepository(
        "https://project.supabase.co",
        "service-role-secret",
    )

    with pytest.raises(DeliveryRequestSaveError, match="reused"):
        await repository.create(
            request,
            idempotency_key="telegram:123456789:700",
        )
