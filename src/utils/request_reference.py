"""Generation helpers for human-readable delivery request references."""

import secrets


REQUEST_REFERENCE_ALPHABET = "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789"


def generate_request_reference() -> str:
    """Return one random ARK-XXXX candidate; persistence enforces uniqueness."""
    suffix = "".join(secrets.choice(REQUEST_REFERENCE_ALPHABET) for _ in range(4))
    return f"ARK-{suffix}"
