"""Tests for the complete provider-backed Telegram delivery conversation."""

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock
from urllib.parse import parse_qs, urlsplit

import pytest
from aiogram.types import Message

from bot.handlers.delivery import (
    change_dropoff_handler,
    change_pickup_handler,
    confirm_delivery_handler,
    select_dropoff_handler,
    select_pickup_handler,
    start_delivery_handler,
)
from bot.keyboards.delivery import (
    build_other_pickup_keyboard,
    build_pickup_keyboard,
)
from bot.messages import (
    DELIVERY_REQUEST_SAVE_FAILURE_MESSAGE,
    DROPOFF_PROMPT,
    INVALID_LOCATION_MESSAGE,
    NO_PRICED_DROPOFFS_MESSAGE,
    OTHER_PICKUP_CONTACT_DRAFT_MESSAGE,
    OTHER_PICKUP_MESSAGE_TEMPLATE,
    SAME_LOCATION_MESSAGE,
    SAVE_SUCCESS_MESSAGE,
    STALE_SELECTION_MESSAGE,
)
from bot.states.delivery import DeliveryRequestStates
from models.delivery import SavedDeliveryRequest
from services.contracts import DeliveryRequestSaveError
from services.delivery_service import DeliveryService
from services.location_service import LocationService
from services.pricing_service import PricingService


def make_callback(data: str) -> SimpleNamespace:
    message = MagicMock(spec=Message)
    message.message_id = 700
    message.chat = SimpleNamespace(id=987654321)
    message.answer = AsyncMock()
    return SimpleNamespace(
        data=data,
        message=message,
        answer=AsyncMock(),
        from_user=SimpleNamespace(id=123456789, username="test_customer"),
    )


def make_state(
    current_state: str | None,
    data: dict[str, str] | None = None,
) -> SimpleNamespace:
    return SimpleNamespace(
        get_state=AsyncMock(return_value=current_state),
        get_data=AsyncMock(return_value=data or {}),
        set_state=AsyncMock(),
        update_data=AsyncMock(),
        clear=AsyncMock(),
    )


@pytest.fixture
def location_provider() -> LocationService:
    return LocationService()


@pytest.fixture
def delivery_service() -> DeliveryService:
    return DeliveryService(PricingService())


@pytest.mark.asyncio
async def test_pickup_keyboard_contains_every_provider_location(
    location_provider: LocationService,
) -> None:
    locations = await location_provider.list_locations()

    keyboard = build_pickup_keyboard(locations)
    buttons = [button for row in keyboard.inline_keyboard for button in row]

    assert len(buttons) == len(locations) == 15
    assert {button.callback_data for button in buttons} == {
        f"pickup:{location.id}" for location in locations
    }
    assert {button.text for button in buttons} == {
        location.name for location in locations
    }
    assert "Female hall" not in {button.text for button in buttons}
    assert "Male hall" not in {button.text for button in buttons}
    assert {"Cafe 1", "Cafe 2"} <= {button.text for button in buttons}



@pytest.mark.asyncio
async def test_start_handler_renders_all_provider_pickup_options(
    location_provider: LocationService,
) -> None:
    callback = make_callback("delivery:start")
    state = make_state(None)

    await start_delivery_handler(callback, state, location_provider)

    state.clear.assert_awaited_once()
    state.set_state.assert_awaited_once_with(DeliveryRequestStates.awaiting_pickup)
    keyboard = callback.message.answer.await_args.kwargs["reply_markup"]
    assert sum(len(row) for row in keyboard.inline_keyboard) == 15
    callback.answer.assert_awaited_once()


@pytest.mark.asyncio
async def test_selecting_other_shows_handoff_and_clears_state(
    location_provider: LocationService,
    delivery_service: DeliveryService,
) -> None:
    callback = make_callback("pickup:other")
    state = make_state(DeliveryRequestStates.awaiting_pickup.state)

    await select_pickup_handler(
        callback,
        state,
        location_provider,
        delivery_service,
        "tr_ea_su_re",
    )

    callback.message.answer.assert_awaited_once()
    assert callback.message.answer.await_args.args == (
        OTHER_PICKUP_MESSAGE_TEMPLATE.format(
            owner_telegram_username="tr_ea_su_re",
        ),
    )
    keyboard = callback.message.answer.await_args.kwargs["reply_markup"]
    buttons = [button for row in keyboard.inline_keyboard for button in row]
    assert len(buttons) == 1
    assert buttons[0].text == "Message @tr_ea_su_re"
    contact_link = urlsplit(buttons[0].url)
    assert contact_link.scheme == "https"
    assert contact_link.netloc == "t.me"
    assert contact_link.path == "/tr_ea_su_re"
    assert parse_qs(contact_link.query)["text"] == [
        OTHER_PICKUP_CONTACT_DRAFT_MESSAGE
    ]
    state.clear.assert_awaited_once()
    callback.answer.assert_awaited_once()


def test_other_pickup_keyboard_targets_owner_with_a_prefilled_message() -> None:
    keyboard = build_other_pickup_keyboard("tr_ea_su_re")

    button = keyboard.inline_keyboard[0][0]
    assert button.text == "Message @tr_ea_su_re"
    assert button.url is not None
    assert parse_qs(urlsplit(button.url).query)["text"] == [
        OTHER_PICKUP_CONTACT_DRAFT_MESSAGE
    ]


@pytest.mark.asyncio
async def test_pickup_selection_shows_only_priced_dropoff_destinations(
    location_provider: LocationService,
    delivery_service: DeliveryService,
) -> None:
    callback = make_callback("pickup:chapel")
    state = make_state(DeliveryRequestStates.awaiting_pickup.state)

    await select_pickup_handler(
        callback,
        state,
        location_provider,
        delivery_service,
        "tr_ea_su_re",
    )

    state.update_data.assert_awaited_once_with(pickup_id="chapel", dropoff_id=None)
    state.set_state.assert_awaited_once_with(DeliveryRequestStates.awaiting_dropoff)
    callback.message.answer.assert_awaited_once()
    assert callback.message.answer.await_args.args[0] == (
        f"{DROPOFF_PROMPT}\n\nPickup location: Chapel"
    )

    keyboard = callback.message.answer.await_args.kwargs["reply_markup"]
    buttons = [button for row in keyboard.inline_keyboard for button in row]
    assert len(buttons) == 10
    assert {
        button.callback_data: button.text for button in buttons
    } == {
        "dropoff:deborah": "Deborah — NGN 800.00",
        "dropoff:lydia": "Lydia — NGN 800.00",
        "dropoff:dorcas": "Dorcas — NGN 850.00",
        "dropoff:mary": "Mary — NGN 800.00",
        "dropoff:joshua": "Joshua — NGN 900.00",
        "dropoff:john": "John — NGN 900.00",
        "dropoff:peter": "Peter — NGN 900.00",
        "dropoff:daniel": "Daniel — NGN 950.00",
        "dropoff:paul": "Paul — NGN 900.00",
        "dropoff:joseph": "Joseph — NGN 900.00",
    }


@pytest.mark.asyncio
async def test_cmss_pickup_has_no_priced_dropoff_options(
    location_provider: LocationService,
    delivery_service: DeliveryService,
) -> None:
    callback = make_callback("pickup:cmss")
    state = make_state(DeliveryRequestStates.awaiting_pickup.state)

    await select_pickup_handler(
        callback,
        state,
        location_provider,
        delivery_service,
        "tr_ea_su_re",
    )

    callback.message.answer.assert_awaited_once_with(NO_PRICED_DROPOFFS_MESSAGE)
    state.clear.assert_awaited_once()


@pytest.mark.parametrize(
    ("pickup_id", "expected_buttons"),
    [
        (
            "cafe_1",
            {
                "dropoff:chapel": "Chapel — NGN 900.00",
                "dropoff:deborah": "Deborah — NGN 850.00",
                "dropoff:lydia": "Lydia — NGN 850.00",
                "dropoff:dorcas": "Dorcas — NGN 850.00",
                "dropoff:mary": "Mary — NGN 850.00",
                "dropoff:joshua": "Joshua — NGN 800.00",
                "dropoff:peter": "Peter — NGN 800.00",
                "dropoff:daniel": "Daniel — NGN 800.00",
                "dropoff:paul": "Paul — NGN 800.00",
                "dropoff:joseph": "Joseph — NGN 800.00",
            },
        ),
        (
            "cafe_2",
            {
                "dropoff:chapel": "Chapel — NGN 900.00",
                "dropoff:deborah": "Deborah — NGN 900.00",
                "dropoff:lydia": "Lydia — NGN 900.00",
                "dropoff:dorcas": "Dorcas — NGN 900.00",
                "dropoff:mary": "Mary — NGN 900.00",
                "dropoff:joshua": "Joshua — NGN 900.00",
                "dropoff:peter": "Peter — NGN 1,000.00",
                "dropoff:daniel": "Daniel — NGN 1,050.00",
                "dropoff:paul": "Paul — NGN 1,000.00",
                "dropoff:joseph": "Joseph — NGN 1,000.00",
            },
        ),
    ],
)
@pytest.mark.asyncio
async def test_cafe_pickup_displays_its_confirmed_dropoff_prices(
    location_provider: LocationService,
    delivery_service: DeliveryService,
    pickup_id: str,
    expected_buttons: dict[str, str],
) -> None:
    callback = make_callback(f"pickup:{pickup_id}")
    state = make_state(DeliveryRequestStates.awaiting_pickup.state)

    await select_pickup_handler(
        callback,
        state,
        location_provider,
        delivery_service,
        "tr_ea_su_re",
    )

    state.update_data.assert_awaited_once_with(pickup_id=pickup_id, dropoff_id=None)
    state.set_state.assert_awaited_once_with(DeliveryRequestStates.awaiting_dropoff)
    state.clear.assert_not_awaited()
    callback.message.answer.assert_awaited_once()
    assert callback.message.answer.await_args.args[0] == (
        f"{DROPOFF_PROMPT}\n\nPickup location: "
        f"{'Cafe 1' if pickup_id == 'cafe_1' else 'Cafe 2'}"
    )

    keyboard = callback.message.answer.await_args.kwargs["reply_markup"]
    buttons = [button for row in keyboard.inline_keyboard for button in row]
    assert len(buttons) == 10
    assert {
        button.callback_data: button.text for button in buttons
    } == expected_buttons


@pytest.mark.asyncio
async def test_dropoff_selection_uses_exact_chapel_price_and_shows_review(
    location_provider: LocationService,
    delivery_service: DeliveryService,
) -> None:
    callback = make_callback("dropoff:deborah")
    state = make_state(
        DeliveryRequestStates.awaiting_dropoff.state,
        {"pickup_id": "chapel"},
    )

    await select_dropoff_handler(callback, state, location_provider, delivery_service)

    state.update_data.assert_awaited_once_with(dropoff_id="deborah")
    state.set_state.assert_awaited_once_with(DeliveryRequestStates.awaiting_confirmation)
    summary = callback.message.answer.await_args.args[0]
    assert "Pickup: Chapel" in summary
    assert "Drop-off: Deborah" in summary
    assert "Delivery fee: NGN 800.00" in summary
    assert callback.message.answer.await_args.kwargs["reply_markup"] is not None


@pytest.mark.asyncio
async def test_dropoff_selection_uses_existing_hall_category_pricing(
    location_provider: LocationService,
    delivery_service: DeliveryService,
) -> None:
    callback = make_callback("dropoff:joshua")
    state = make_state(
        DeliveryRequestStates.awaiting_dropoff.state,
        {"pickup_id": "deborah"},
    )

    await select_dropoff_handler(callback, state, location_provider, delivery_service)

    summary = callback.message.answer.await_args.args[0]
    assert "Pickup: Deborah" in summary
    assert "Drop-off: Joshua" in summary
    assert "Delivery fee: NGN 850.00" in summary


@pytest.mark.asyncio
async def test_priced_dropoffs_are_derived_from_delivery_service(
    location_provider: LocationService,
    delivery_service: DeliveryService,
) -> None:
    pickup = await location_provider.get_location("chapel")
    assert pickup is not None

    dropoffs = await delivery_service.get_priced_dropoffs(
        pickup,
        await location_provider.list_locations(),
    )

    assert {request.dropoff.id for request in dropoffs} == {
        "deborah", "lydia", "dorcas", "mary",
        "joshua", "john", "peter", "daniel", "paul", "joseph",
    }
    assert {
        request.dropoff.id: str(request.price.amount) for request in dropoffs
    } == {
        "deborah": "800",
        "lydia": "800",
        "dorcas": "850",
        "mary": "800",
        "joshua": "900",
        "john": "900",
        "peter": "900",
        "daniel": "950",
        "paul": "900",
        "joseph": "900",
    }
    assert all(
        not request.dropoff.requires_manual_arrangement for request in dropoffs
    )



@pytest.mark.asyncio
async def test_hall_pickup_displays_existing_category_prices(
    location_provider: LocationService,
    delivery_service: DeliveryService,
) -> None:
    callback = make_callback("pickup:deborah")
    state = make_state(DeliveryRequestStates.awaiting_pickup.state)

    await select_pickup_handler(
        callback,
        state,
        location_provider,
        delivery_service,
        "tr_ea_su_re",
    )

    keyboard = callback.message.answer.await_args.kwargs["reply_markup"]
    buttons = [button for row in keyboard.inline_keyboard for button in row]
    assert len(buttons) == 9
    assert {
        button.callback_data: button.text for button in buttons
    } == {
        "dropoff:lydia": "Lydia — NGN 700.00",
        "dropoff:dorcas": "Dorcas — NGN 700.00",
        "dropoff:mary": "Mary — NGN 700.00",
        "dropoff:joshua": "Joshua — NGN 850.00",
        "dropoff:john": "John — NGN 850.00",
        "dropoff:peter": "Peter — NGN 850.00",
        "dropoff:daniel": "Daniel — NGN 850.00",
        "dropoff:paul": "Paul — NGN 850.00",
        "dropoff:joseph": "Joseph — NGN 850.00",
    }


@pytest.mark.asyncio
async def test_changing_pickup_returns_to_pickup_selection_and_clears_destination(
    location_provider: LocationService,
) -> None:
    callback = make_callback("delivery:change_pickup")
    state = make_state(
        DeliveryRequestStates.awaiting_confirmation.state,
        {"pickup_id": "chapel", "dropoff_id": "deborah"},
    )

    await change_pickup_handler(callback, state, location_provider)

    state.update_data.assert_awaited_once_with(pickup_id=None, dropoff_id=None)
    state.set_state.assert_awaited_once_with(DeliveryRequestStates.awaiting_pickup)
    keyboard = callback.message.answer.await_args.kwargs["reply_markup"]
    assert sum(len(row) for row in keyboard.inline_keyboard) == 15


@pytest.mark.asyncio
async def test_changing_dropoff_rebuilds_priced_options_for_current_pickup(
    location_provider: LocationService,
    delivery_service: DeliveryService,
) -> None:
    callback = make_callback("delivery:change_dropoff")
    state = make_state(
        DeliveryRequestStates.awaiting_confirmation.state,
        {"pickup_id": "chapel", "dropoff_id": "deborah"},
    )

    await change_dropoff_handler(
        callback,
        state,
        location_provider,
        delivery_service,
    )

    state.update_data.assert_awaited_once_with(dropoff_id=None)
    state.set_state.assert_awaited_once_with(DeliveryRequestStates.awaiting_dropoff)
    assert callback.message.answer.await_args.args[0] == (
        f"{DROPOFF_PROMPT}\n\nPickup location: Chapel"
    )
    keyboard = callback.message.answer.await_args.kwargs["reply_markup"]
    assert sum(len(row) for row in keyboard.inline_keyboard) == 10



@pytest.mark.asyncio
async def test_hall_pickup_does_not_offer_itself_as_dropoff(
    location_provider: LocationService,
    delivery_service: DeliveryService,
) -> None:
    pickup = await location_provider.get_location("deborah")
    assert pickup is not None

    dropoffs = await delivery_service.get_priced_dropoffs(
        pickup,
        await location_provider.list_locations(),
    )

    assert len(dropoffs) == 9
    assert "deborah" not in {request.dropoff.id for request in dropoffs}


@pytest.mark.asyncio
async def test_same_location_dropoff_is_rejected(
    location_provider: LocationService,
    delivery_service: DeliveryService,
) -> None:
    callback = make_callback("dropoff:deborah")
    state = make_state(
        DeliveryRequestStates.awaiting_dropoff.state,
        {"pickup_id": "deborah"},
    )

    await select_dropoff_handler(callback, state, location_provider, delivery_service)

    callback.answer.assert_awaited_once_with(SAME_LOCATION_MESSAGE, show_alert=True)
    callback.message.answer.assert_not_awaited()
    state.update_data.assert_not_awaited()


@pytest.mark.asyncio
async def test_confirmed_price_table_and_hall_category_mapping(
    location_provider: LocationService,
    delivery_service: DeliveryService,
) -> None:
    chapel_prices = {
        "deborah": "800",
        "lydia": "800",
        "mary": "800",
        "dorcas": "850",
        "john": "900",
        "peter": "900",
        "joseph": "900",
        "joshua": "900",
        "paul": "900",
        "daniel": "950",
    }
    chapel = await location_provider.get_location("chapel")
    assert chapel is not None

    for dropoff_id, expected in chapel_prices.items():
        dropoff = await location_provider.get_location(dropoff_id)
        assert dropoff is not None
        request = await delivery_service.prepare_request(chapel, dropoff)
        assert request is not None
        assert str(request.price.amount) == expected

    hall_routes = [
        ("deborah", "mary", "700"),
        ("joshua", "john", "800"),
        ("deborah", "joshua", "850"),
        ("joshua", "deborah", "850"),
    ]
    for pickup_id, dropoff_id, expected in hall_routes:
        pickup = await location_provider.get_location(pickup_id)
        dropoff = await location_provider.get_location(dropoff_id)
        assert pickup is not None
        assert dropoff is not None
        request = await delivery_service.prepare_request(pickup, dropoff)
        assert request is not None
        assert str(request.price.amount) == expected


@pytest.mark.asyncio
async def test_confirmation_saves_only_after_explicit_confirmation(
    location_provider: LocationService,
    delivery_service: DeliveryService,
) -> None:
    callback = make_callback("delivery:confirm")
    state = make_state(
        DeliveryRequestStates.awaiting_confirmation.state,
        {"pickup_id": "chapel", "dropoff_id": "deborah"},
    )
    repository = SimpleNamespace(
        create=AsyncMock(
            return_value=SavedDeliveryRequest("request-123", "ARK-7K3F")
        )
    )

    await confirm_delivery_handler(
        callback,
        state,
        location_provider,
        delivery_service,
        repository,
    )

    repository.create.assert_awaited_once()
    request = repository.create.await_args.args[0]
    assert request.pickup.id == "chapel"
    assert request.dropoff.id == "deborah"
    assert str(request.price.amount) == "800"
    assert request.customer_telegram_id == 123456789
    assert request.customer_telegram_username == "test_customer"
    assert request.status.value == "pending_payment"
    assert callback.message.answer.await_args.args == (
        SAVE_SUCCESS_MESSAGE.format(request_code="ARK-7K3F"),
    )
    state.update_data.assert_awaited_once_with(
        delivery_request_id="request-123",
        request_code="ARK-7K3F",
    )
    keyboard = callback.message.answer.await_args.kwargs["reply_markup"]
    buttons = [button for row in keyboard.inline_keyboard for button in row]
    assert [(button.text, button.callback_data) for button in buttons] == [
        ("Pay now", "payment:pay:request-123"),
        ("Cancel request", "payment:cancel:request-123"),
    ]
    state.set_state.assert_awaited_once_with(
        DeliveryRequestStates.awaiting_payment_choice
    )
    state.clear.assert_awaited_once()



@pytest.mark.asyncio
async def test_confirmation_rejects_same_location_without_saving(
    location_provider: LocationService,
    delivery_service: DeliveryService,
) -> None:
    callback = make_callback("delivery:confirm")
    state = make_state(
        DeliveryRequestStates.awaiting_confirmation.state,
        {"pickup_id": "deborah", "dropoff_id": "deborah"},
    )
    repository = SimpleNamespace(create=AsyncMock(return_value="should-not-save"))

    await confirm_delivery_handler(
        callback,
        state,
        location_provider,
        delivery_service,
        repository,
    )

    callback.message.answer.assert_awaited_once_with(SAME_LOCATION_MESSAGE)
    repository.create.assert_not_awaited()
    state.clear.assert_awaited_once()


@pytest.mark.asyncio
async def test_confirmation_does_not_claim_success_when_repository_fails(
    location_provider: LocationService,
    delivery_service: DeliveryService,
) -> None:
    callback = make_callback("delivery:confirm")
    state = make_state(
        DeliveryRequestStates.awaiting_confirmation.state,
        {"pickup_id": "chapel", "dropoff_id": "deborah"},
    )
    repository = SimpleNamespace(
        create=AsyncMock(side_effect=DeliveryRequestSaveError("storage unavailable"))
    )

    await confirm_delivery_handler(
        callback,
        state,
        location_provider,
        delivery_service,
        repository,
    )

    callback.message.answer.assert_awaited_once_with(DELIVERY_REQUEST_SAVE_FAILURE_MESSAGE)
    state.clear.assert_not_awaited()


@pytest.mark.asyncio
async def test_invalid_dropoff_callback_is_rejected_without_saving(
    location_provider: LocationService,
    delivery_service: DeliveryService,
) -> None:
    callback = make_callback("dropoff:not-approved")
    state = make_state(
        DeliveryRequestStates.awaiting_dropoff.state,
        {"pickup_id": "chapel"},
    )

    await select_dropoff_handler(callback, state, location_provider, delivery_service)

    callback.answer.assert_awaited_once_with(INVALID_LOCATION_MESSAGE, show_alert=True)
    callback.message.answer.assert_not_awaited()


@pytest.mark.asyncio
async def test_stale_dropoff_callback_is_rejected() -> None:
    callback = make_callback("dropoff:deborah")
    state = make_state(DeliveryRequestStates.awaiting_pickup.state)

    await select_dropoff_handler(
        callback,
        state,
        LocationService(),
        DeliveryService(PricingService()),
    )

    callback.answer.assert_awaited_once_with(STALE_SELECTION_MESSAGE, show_alert=True)
