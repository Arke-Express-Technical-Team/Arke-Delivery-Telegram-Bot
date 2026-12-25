"""Finite-state definitions for the Telegram delivery conversation."""

from aiogram.fsm.state import State, StatesGroup


class DeliveryRequestStates(StatesGroup):
    """Conversation states for a customer delivery request."""

    awaiting_pickup = State()
    awaiting_dropoff = State()
    awaiting_confirmation = State()
    awaiting_payment_choice = State()
    awaiting_payment_email = State()
    awaiting_payment_checkout = State()
