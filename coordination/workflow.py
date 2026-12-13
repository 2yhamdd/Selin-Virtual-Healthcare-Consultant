"""Connect Selin's patient journey state to the coordination ticket service.

This module creates internal tickets only. It does not send WhatsApp messages,
book hospital appointments, retrieve files, or claim that a human has received
or reviewed a case.
"""
from __future__ import annotations

import logging
from typing import Any, Dict, Optional

from .graph_bridge import (
    create_appointment_ticket_from_state,
    create_medical_review_ticket_from_state,
    ensure_patient_and_conversation,
)
from .models import TicketType
from .service import TicketService

logger = logging.getLogger(__name__)


class CoordinationWorkflow:
    """Create idempotent coordination tickets from a LangGraph state snapshot."""

    def __init__(self, service: TicketService):
        self.service = service
        self.repository = service.repository

    @staticmethod
    def _has_text(value: Any) -> bool:
        return isinstance(value, str) and bool(value.strip())

    @staticmethod
    def _thread_id(state: Dict[str, Any], external_thread_id: Optional[str]) -> Optional[str]:
        value = external_thread_id or state.get("thread_id")
        return str(value).strip() if value and str(value).strip() else None

    def _context(self, state: Dict[str, Any], external_thread_id: Optional[str]):
        thread_id = self._thread_id(state, external_thread_id)
        if not thread_id:
            raise ValueError("A stable conversation thread_id is required for ticket creation.")
        patient_id, conversation_id = ensure_patient_and_conversation(
            self.repository, state, thread_id
        )
        return patient_id, conversation_id, thread_id

    def _ticket_payload_update(self, ticket_id: str, payload: Dict[str, Any]) -> None:
        """Keep an existing open ticket current when the patient corrects details."""
        existing = self.service.get_ticket(ticket_id)
        if not existing or existing.payload == payload:
            return
        if existing.status in {"closed", "cancelled", "confirmed", "response_available"}:
            return
        self.service.update_payload(
            ticket_id,
            payload,
            actor_type="selin",
            actor_id="conversation_update",
            details={"source": "latest_patient_information"},
        )

    def process_state(
        self,
        state: Dict[str, Any],
        external_thread_id: Optional[str] = None,
        force_type: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Persist patient/conversation context and create/update the right ticket.

        Ticket readiness:
        - Appointment: explicit appointment intent + appointment journey + name,
          a reachable contact method and a specialty.
        - Medical review: explicit report-review preference + name, a reachable
          contact method and a specialty. Documents may arrive later.
        - Human/emergency tickets: a stable conversation ID is sufficient.
        """
        update: Dict[str, Any] = {}
        selected_type = force_type
        try:
            patient_id, conversation_id, thread_id = self._context(
                state, external_thread_id
            )
            update.update({
                "coordination_patient_id": patient_id,
                "coordination_conversation_id": conversation_id,
            })

            if selected_type is None:
                if state.get("emergency_flag"):
                    selected_type = TicketType.EMERGENCY_ESCALATION.value
                elif state.get("handover_reason") == "patient_request":
                    selected_type = TicketType.HUMAN_INTERVENTION.value
                elif (
                    state.get("patient_journey") == "report_review"
                    and state.get("report_review_intent") is True
                ):
                    selected_type = TicketType.MEDICAL_REVIEW.value
                elif (
                    state.get("patient_journey") == "appointment"
                    and state.get("appointment_intent") is True
                ):
                    selected_type = TicketType.APPOINTMENT.value

            if selected_type == TicketType.EMERGENCY_ESCALATION.value:
                current_id = state.get("emergency_escalation_ticket_id")
                if not current_id:
                    ticket = self.service.create_emergency_escalation(
                        patient_id,
                        conversation_id,
                        {
                            "reason": state.get("emergency_reason") or "Emergency safety escalation",
                            "urgency_level": state.get("urgency_level") or "emergency",
                            "case_summary": state.get("primary_concern") or state.get("symptoms"),
                        },
                        f"{thread_id}:emergency_escalation",
                    )
                    update["emergency_escalation_ticket_id"] = ticket.ticket_id
                    update["emergency_ticket_status"] = "created"
                return update

            if selected_type == TicketType.HUMAN_INTERVENTION.value:
                current_id = state.get("human_intervention_ticket_id")
                if not current_id:
                    ticket = self.service.create_human_intervention_ticket(
                        patient_id,
                        conversation_id,
                        {
                            "reason": state.get("handover_reason") or "patient_request",
                            "case_summary": state.get("primary_concern") or state.get("symptoms"),
                            "language": state.get("language") or state.get("preferred_language"),
                        },
                        f"{thread_id}:human_intervention",
                    )
                    update["human_intervention_ticket_id"] = ticket.ticket_id
                    update["human_intervention_ticket_status"] = "created"
                return update

            if selected_type == TicketType.APPOINTMENT.value:
                specialty = state.get("appointment_specialty") or state.get("recommended_department")
                missing = []
                if not self._has_text(state.get("patient_name")):
                    missing.append("patient_name")
                if not (self._has_text(state.get("contact")) or self._has_text(state.get("email"))):
                    missing.append("contact")
                if not self._has_text(specialty):
                    missing.append("specialty")
                if missing:
                    update["appointment_ticket_status"] = "awaiting_details"
                    update["appointment_ticket_missing_fields"] = missing
                    return update

                from .graph_bridge import appointment_payload_from_state
                payload = appointment_payload_from_state(state)
                current_id = state.get("appointment_request_id")
                if current_id:
                    self._ticket_payload_update(current_id, payload)
                    update["appointment_ticket_status"] = "created"
                    return update

                ticket = create_appointment_ticket_from_state(
                    self.service,
                    patient_id,
                    conversation_id,
                    state,
                    f"{thread_id}:appointment_request",
                )
                update["appointment_request_id"] = ticket.ticket_id
                update["appointment_status"] = "request_pending"
                update["appointment_ticket_status"] = "created"
                return update

            if selected_type == TicketType.MEDICAL_REVIEW.value:
                specialty = state.get("recommended_department") or state.get("appointment_specialty")
                missing = []
                if not self._has_text(state.get("patient_name")):
                    missing.append("patient_name")
                if not (self._has_text(state.get("contact")) or self._has_text(state.get("email"))):
                    missing.append("contact")
                if not self._has_text(specialty):
                    missing.append("specialty")
                if missing:
                    update["medical_review_ticket_status"] = "awaiting_details"
                    update["medical_review_ticket_missing_fields"] = missing
                    return update

                from .graph_bridge import medical_review_payload_from_state
                payload = medical_review_payload_from_state(state)
                current_id = state.get("medical_review_ticket_id")
                if current_id:
                    self._ticket_payload_update(current_id, payload)
                    update["medical_review_ticket_status"] = "created"
                    return update

                ticket = create_medical_review_ticket_from_state(
                    self.service,
                    patient_id,
                    conversation_id,
                    state,
                    f"{thread_id}:medical_review",
                    documents_already_stored=False,
                )
                update["medical_review_ticket_id"] = ticket.ticket_id
                update["medical_review_ticket_status"] = "awaiting_documents"
                return update

            return update
        except Exception as exc:
            logger.exception("Coordination workflow failed")
            update["coordination_last_error"] = type(exc).__name__
            if selected_type == TicketType.APPOINTMENT.value:
                update["appointment_ticket_status"] = "failed"
            elif selected_type == TicketType.MEDICAL_REVIEW.value:
                update["medical_review_ticket_status"] = "failed"
            elif selected_type == TicketType.HUMAN_INTERVENTION.value:
                update["human_intervention_ticket_status"] = "failed"
            elif selected_type == TicketType.EMERGENCY_ESCALATION.value:
                update["emergency_ticket_status"] = "failed"
            return update
