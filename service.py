"""Business logic for appointment, medical-review and human-intervention tickets."""
from __future__ import annotations

from typing import Any, Dict, Optional

from .config import CoordinationSettings
from .models import (
    AttachmentInput,
    TicketCreateInput,
    TicketStatus,
    TicketType,
)
from .repository import SQLiteCoordinationRepository


ALLOWED_TRANSITIONS = {
    TicketType.APPOINTMENT.value: {
        "submitted": {"under_review", "pending_patient", "confirmed", "cancelled", "closed"},
        "under_review": {"pending_patient", "confirmed", "cancelled", "closed"},
        "pending_patient": {"under_review", "confirmed", "cancelled", "closed"},
        "confirmed": {"closed", "cancelled"},
    },
    TicketType.MEDICAL_REVIEW.value: {
        "awaiting_documents": {"documents_received", "cancelled", "closed"},
        "documents_received": {"submitted", "under_review", "cancelled", "closed"},
        "submitted": {"under_review", "pending_patient", "response_available", "cancelled", "closed"},
        "under_review": {"pending_patient", "response_available", "cancelled", "closed"},
        "pending_patient": {"documents_received", "under_review", "cancelled", "closed"},
        "response_available": {"closed"},
    },
    TicketType.HUMAN_INTERVENTION.value: {
        "submitted": {"under_review", "pending_patient", "closed", "cancelled"},
        "under_review": {"pending_patient", "closed", "cancelled"},
        "pending_patient": {"under_review", "closed", "cancelled"},
    },
    TicketType.EMERGENCY_ESCALATION.value: {
        "submitted": {"under_review", "closed"},
        "under_review": {"closed"},
    },
}


class TicketService:
    def __init__(
        self,
        repository: SQLiteCoordinationRepository,
        settings: Optional[CoordinationSettings] = None,
    ):
        self.repository = repository
        self.settings = settings or CoordinationSettings.from_env()

    def _notification_payload(
        self, ticket_type: TicketType, ticket_id: str, patient_id: str,
        payload: Dict[str, Any],
    ) -> Dict[str, Any]:
        patient = self.repository.get_patient(patient_id) or {}
        # Keep WhatsApp notifications concise. Do not attach medical files or
        # transmit full clinical histories in the notification message.
        return {
            "ticket_id": ticket_id,
            "ticket_type": ticket_type.value,
            "patient_name": patient.get("name") or "Not provided",
            "patient_age": patient.get("age"),
            "patient_country": patient.get("country") or "Not provided",
            "patient_whatsapp": patient.get("whatsapp_number") or "Not provided",
            "specialty": payload.get("specialty") or payload.get("appointment_specialty"),
            "hospital": payload.get("hospital"),
            "preferred_doctor": payload.get("preferred_doctor"),
            "preferred_date": payload.get("preferred_date"),
            "preferred_time": payload.get("preferred_time"),
            "case_summary": payload.get("case_summary") or payload.get("primary_concern"),
            "document_count": int(payload.get("document_count", 0) or 0),
            "action_required": "Review ticket and update its status.",
        }

    def create_appointment_request(
        self,
        patient_id: str,
        conversation_id: str,
        payload: Dict[str, Any],
        idempotency_key: str,
        priority: str = "normal",
    ):
        item = TicketCreateInput(
            ticket_type=TicketType.APPOINTMENT,
            patient_id=patient_id,
            conversation_id=conversation_id,
            payload=payload,
            idempotency_key=idempotency_key,
            priority=priority,
        )
        notification = self._notification_payload(
            TicketType.APPOINTMENT, "pending-ticket-id", patient_id, payload
        )
        # Repository replaces the temporary ticket reference in the outbox
        # payload after ticket creation below; the actual ticket ID is in the
        # notification envelope metadata and is always authoritative.
        return self.repository.create_ticket_with_notification(
            item=item,
            initial_status=TicketStatus.SUBMITTED.value,
            recipient=self.settings.coordinator_whatsapp_number,
            notification_payload=notification,
            event_details={"source": "selin", "request_type": "appointment"},
        )

    def create_medical_review_request(
        self,
        patient_id: str,
        conversation_id: str,
        payload: Dict[str, Any],
        idempotency_key: str,
        documents_already_stored: bool = False,
        priority: str = "normal",
    ):
        status = (
            TicketStatus.DOCUMENTS_RECEIVED.value
            if documents_already_stored
            else TicketStatus.AWAITING_DOCUMENTS.value
        )
        item = TicketCreateInput(
            ticket_type=TicketType.MEDICAL_REVIEW,
            patient_id=patient_id,
            conversation_id=conversation_id,
            payload=payload,
            idempotency_key=idempotency_key,
            priority=priority,
        )
        notification = self._notification_payload(
            TicketType.MEDICAL_REVIEW, "pending-ticket-id", patient_id, payload
        )
        notification["action_required"] = (
            "Review received documents and coordinate medical evaluation."
            if documents_already_stored
            else "Await patient documents; follow up when files are received."
        )
        return self.repository.create_ticket_with_notification(
            item=item,
            initial_status=status,
            recipient=self.settings.coordinator_whatsapp_number,
            notification_payload=notification,
            event_details={"source": "selin", "request_type": "medical_review"},
        )

    def create_human_intervention_ticket(
        self,
        patient_id: str,
        conversation_id: str,
        payload: Dict[str, Any],
        idempotency_key: str,
    ):
        item = TicketCreateInput(
            ticket_type=TicketType.HUMAN_INTERVENTION,
            patient_id=patient_id,
            conversation_id=conversation_id,
            payload=payload,
            idempotency_key=idempotency_key,
            priority="high",
        )
        notification = self._notification_payload(
            TicketType.HUMAN_INTERVENTION, "pending-ticket-id", patient_id, payload
        )
        notification["action_required"] = "Human intervention requested; review conversation and contact patient."
        return self.repository.create_ticket_with_notification(
            item=item,
            initial_status=TicketStatus.SUBMITTED.value,
            recipient=self.settings.coordinator_whatsapp_number,
            notification_payload=notification,
            event_details={"source": "selin", "request_type": "human_intervention"},
        )

    def create_emergency_escalation(
        self,
        patient_id: str,
        conversation_id: str,
        payload: Dict[str, Any],
        idempotency_key: str,
    ):
        """Create a high-priority human alert without replacing emergency advice."""
        item = TicketCreateInput(
            ticket_type=TicketType.EMERGENCY_ESCALATION,
            patient_id=patient_id,
            conversation_id=conversation_id,
            payload=payload,
            idempotency_key=idempotency_key,
            priority="critical",
        )
        notification = self._notification_payload(
            TicketType.EMERGENCY_ESCALATION, "pending-ticket-id", patient_id, payload
        )
        notification["action_required"] = (
            "URGENT: Review this safety escalation immediately. Do not delay the patient's "
            "instruction to contact local emergency services."
        )
        return self.repository.create_ticket_with_notification(
            item=item,
            initial_status=TicketStatus.SUBMITTED.value,
            recipient=self.settings.coordinator_whatsapp_number,
            notification_payload=notification,
            event_details={"source": "safety_engine", "request_type": "emergency_escalation"},
        )

    def register_received_attachment(self, attachment: AttachmentInput) -> str:
        attachment_id = self.repository.register_attachment(attachment)
        if attachment.ticket_id and attachment.processing_status == "stored":
            ticket = self.repository.get_ticket(attachment.ticket_id)
            if ticket and ticket.ticket_type == TicketType.MEDICAL_REVIEW.value:
                if ticket.status in {"awaiting_documents", "pending_patient"}:
                    self.repository.update_ticket_status(
                        ticket.ticket_id,
                        TicketStatus.DOCUMENTS_RECEIVED.value,
                        actor_type="system",
                        actor_id="attachment_service",
                        details={"attachment_id": attachment_id, "filename": attachment.original_filename},
                    )
                self.repository.enqueue_notification(
                    ticket_id=ticket.ticket_id,
                    recipient=self.settings.coordinator_whatsapp_number,
                    event_type=f"attachment_received:{attachment_id}",
                    payload={
                        "ticket_id": ticket.ticket_id,
                        "event": "medical_document_received",
                        "filename": attachment.original_filename,
                        "mime_type": attachment.mime_type,
                        "action_required": "Review the newly received document in the protected case store.",
                    },
                )
        return attachment_id

    def update_status(
        self,
        ticket_id: str,
        new_status: str,
        actor_type: str,
        actor_id: Optional[str] = None,
        details: Optional[Dict[str, Any]] = None,
    ):
        ticket = self.repository.get_ticket(ticket_id)
        if not ticket:
            raise KeyError(f"Ticket not found: {ticket_id}")
        allowed = ALLOWED_TRANSITIONS.get(ticket.ticket_type, {}).get(ticket.status, set())
        if new_status not in allowed:
            raise ValueError(
                f"Invalid ticket transition for {ticket.ticket_type}: "
                f"{ticket.status} -> {new_status}"
            )
        if new_status == TicketStatus.CONFIRMED.value and ticket.ticket_type != TicketType.APPOINTMENT.value:
            raise ValueError("Only appointment tickets can be marked confirmed.")
        return self.repository.update_ticket_status(
            ticket_id, new_status, actor_type, actor_id, details
        )

    def get_ticket(self, ticket_id: str):
        return self.repository.get_ticket(ticket_id)

    def list_events(self, ticket_id: str):
        return self.repository.list_ticket_events(ticket_id)
