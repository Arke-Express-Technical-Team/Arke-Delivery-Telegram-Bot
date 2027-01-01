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



class AdminStates(StatesGroup):
    """Short admin interactions for dispatch reassignment."""

    awaiting_reassignment_reason = State()
    awaiting_reassignment_courier = State()
    awaiting_exception_resolution = State()


class CourierStates(StatesGroup):
    """Short courier interactions for delivery exceptions."""

    awaiting_inability_reason = State()


class CustomerDeliveryStates(StatesGroup):
    """Short customer interactions for reporting delivery problems."""

    awaiting_problem_reason = State()
