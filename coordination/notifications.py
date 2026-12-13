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
    """Render a minimum-necessary alert without patient or clinical details."""
    ticket_id = payload.get("ticket_id", "Ticket")
    ticket_type = payload.get("ticket_type", payload.get("event", "coordination_update"))
    action = payload.get(
        "action_required",
        "Open the authenticated coordination system to review this update.",
    )
    return "\n".join([
        "TIPWAY | COORDINATION ALERT",
        f"Ticket: {ticket_id}",
        f"Type: {ticket_type}",
        f"Action: {action}",
        "Patient details are available only in the secure coordination system.",
    ])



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
