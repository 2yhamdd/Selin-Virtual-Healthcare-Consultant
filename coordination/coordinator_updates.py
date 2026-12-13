"""Safe parsing and authorization for future coordinator WhatsApp replies."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from .config import normalize_e164


@dataclass(frozen=True)
class CoordinatorUpdate:
    ticket_id: str
    status: str
    date: Optional[str] = None
    time: Optional[str] = None
    note: Optional[str] = None


def parse_coordinator_update(message: str) -> CoordinatorUpdate:
    """Parse a deliberately simple, auditable key/value ticket update."""
    fields = {}
    for raw_line in message.splitlines():
        if ":" not in raw_line:
            continue
        key, value = raw_line.split(":", 1)
        fields[key.strip().lower()] = value.strip()
    ticket_id = fields.get("ticket") or fields.get("ticket_id")
    status = fields.get("status")
    if not ticket_id or not status:
        raise ValueError("Coordinator update must include Ticket and STATUS fields.")
    return CoordinatorUpdate(
        ticket_id=ticket_id,
        status=status.lower(),
        date=fields.get("date"),
        time=fields.get("time"),
        note=fields.get("note"),
    )


def is_authorized_coordinator(sender: str, allowed_numbers: list[str]) -> bool:
    try:
        normalized_sender = normalize_e164(sender)
        allowed = {normalize_e164(number) for number in allowed_numbers}
    except ValueError:
        return False
    return normalized_sender in allowed
