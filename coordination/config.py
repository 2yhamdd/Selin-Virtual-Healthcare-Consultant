"""Configuration for ticketing and future WhatsApp notification delivery."""
from __future__ import annotations

import os
from dataclasses import dataclass

DEFAULT_COORDINATOR_WHATSAPP_NUMBER = "+905352591765"


def normalize_e164(value: str) -> str:
    """Normalize a phone number to a conservative E.164 representation."""
    cleaned = "".join(ch for ch in value.strip() if ch.isdigit() or ch == "+")
    if cleaned.startswith("00"):
        cleaned = "+" + cleaned[2:]
    if not cleaned.startswith("+"):
        raise ValueError("Phone number must include its international +country-code prefix.")
    digits = cleaned[1:]
    if not digits.isdigit() or not 8 <= len(digits) <= 15:
        raise ValueError("Phone number must contain 8 to 15 digits after the + prefix.")
    return cleaned


@dataclass(frozen=True)
class CoordinationSettings:
    coordinator_whatsapp_number: str = DEFAULT_COORDINATOR_WHATSAPP_NUMBER
    database_path: str = "./data/selin_coordination.sqlite3"
    notification_channel: str = "whatsapp"
    notification_enabled: bool = False

    @classmethod
    def from_env(cls) -> "CoordinationSettings":
        recipient = os.getenv(
            "COORDINATOR_WHATSAPP_NUMBER",
            DEFAULT_COORDINATOR_WHATSAPP_NUMBER,
        )
        return cls(
            coordinator_whatsapp_number=normalize_e164(recipient),
            database_path=os.getenv(
                "SELIN_COORDINATION_DB_PATH",
                "./data/selin_coordination.sqlite3",
            ),
            notification_channel="whatsapp",
            notification_enabled=os.getenv(
                "COORDINATOR_NOTIFICATIONS_ENABLED", "false"
            ).lower() in {"1", "true", "yes"},
        )
