"""Notification outbox and provider interface.

No WhatsApp API call is made in this milestone. A future Meta Cloud API adapter
will implement NotificationAdapter and use the existing outbox records.
"""
from __future__ import annotations

from typing import Protocol

from .repository import SQLiteCoordinationRepository


class NotificationAdapter(Protocol):
    def send_text(self, recipient: str, text: str) -> str:
        """Submit a message and return the provider's message ID."""
        ...


def render_ticket_notification(payload: dict) -> str:
    ticket_id = payload.get("ticket_id", "Ticket")
    lines = [
        "TIPWAY | NEW COORDINATION TICKET",
        f"Ticket: {ticket_id}",
        f"Type: {payload.get('ticket_type', 'Not specified')}",
        f"Patient: {payload.get('patient_name', 'Not provided')}",
        f"Age: {payload.get('patient_age') or 'Not provided'}",
        f"Country: {payload.get('patient_country', 'Not provided')}",
        f"WhatsApp: {payload.get('patient_whatsapp', 'Not provided')}",
    ]
    for key, label in (
        ("specialty", "Specialty"),
        ("hospital", "Hospital"),
        ("preferred_doctor", "Doctor preference"),
        ("preferred_date", "Preferred date"),
        ("preferred_time", "Preferred time"),
        ("case_summary", "Case summary"),
        ("document_count", "Documents received"),
    ):
        value = payload.get(key)
        if value not in (None, "", 0):
            lines.append(f"{label}: {value}")
    lines.extend(["", f"Action: {payload.get('action_required', 'Review ticket.')}"])
    return "\n".join(lines)


class NotificationDispatcher:
    """Dispatch pending outbox items without coupling ticket creation to WhatsApp."""

    def __init__(
        self,
        repository: SQLiteCoordinationRepository,
        adapter: NotificationAdapter | None = None,
        enabled: bool = False,
    ):
        self.repository = repository
        self.adapter = adapter
        self.enabled = enabled

    def dispatch_pending(self, limit: int = 50) -> dict:
        if self.adapter is None or not self.enabled:
            return {
                "submitted": 0,
                "pending": len(self.repository.list_pending_notifications(limit)),
                "message": "Notifications are disabled or no provider adapter is configured; outbox items remain pending.",
            }

        submitted = 0
        failed = 0
        for item in self.repository.list_pending_notifications(limit):
            try:
                text = render_ticket_notification(item.payload)
                provider_message_id = self.adapter.send_text(item.recipient, text)
                self.repository.mark_notification_submitted(
                    item.notification_id, provider_message_id
                )
                submitted += 1
            except Exception as exc:  # provider errors must not delete the ticket
                self.repository.mark_notification_failed(item.notification_id, str(exc))
                failed += 1
        return {"submitted": submitted, "failed": failed}
