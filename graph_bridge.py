"""Adapters that translate Selin's LangGraph state into coordination records.

These helpers are intentionally not wired into graph.py yet. They provide a
small, testable boundary for the later workflow integration.
"""
from __future__ import annotations

from typing import Any, Dict

from .models import ConversationInput, PatientInput
from .repository import SQLiteCoordinationRepository
from .service import TicketService


def _plain(value: Any) -> Any:
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    if isinstance(value, list):
        return [_plain(item) for item in value]
    if isinstance(value, dict):
        return {str(k): _plain(v) for k, v in value.items()}
    if hasattr(value, "model_dump"):
        return _plain(value.model_dump(exclude_none=True))
    return str(value)


def ensure_patient_and_conversation(
    repository: SQLiteCoordinationRepository,
    state: Dict[str, Any],
    external_thread_id: str,
):
    """Create/update patient and conversation rows from a Selin state snapshot."""
    contact = state.get("contact")
    channel = state.get("channel") or "web"
    whatsapp_number = contact if channel == "whatsapp" and isinstance(contact, str) else None
    patient_id = repository.upsert_patient(PatientInput(
        name=state.get("patient_name"),
        age=state.get("age"),
        country=state.get("country"),
        city=state.get("city"),
        whatsapp_number=whatsapp_number,
        email=state.get("email"),
        preferred_language=state.get("preferred_language") or state.get("language"),
        profile={
            "gender": state.get("gender"),
            "preferred_contact_method": state.get("preferred_contact_method"),
            "lead_source": state.get("lead_source"),
        },
    ))
    conversation_id = repository.get_or_create_conversation(
        patient_id,
        ConversationInput(
            channel=channel,
            external_thread_id=external_thread_id,
            status=state.get("conversation_status") or "active",
        ),
    )
    return patient_id, conversation_id


def appointment_payload_from_state(state: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "specialty": state.get("appointment_specialty") or state.get("recommended_department"),
        "hospital": state.get("preferred_hospital") or "Medipol",
        "preferred_doctor": state.get("preferred_doctor"),
        "preferred_date": state.get("preferred_date"),
        "preferred_time": state.get("preferred_time"),
        "preferred_timezone": state.get("preferred_timezone"),
        "case_summary": state.get("primary_concern") or state.get("symptoms"),
        "diagnosis": state.get("previous_diagnosis"),
        "medical_history": _plain(state.get("medical_history")),
        "previous_investigations": _plain(state.get("previous_investigations")),
    }


def medical_review_payload_from_state(state: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "specialty": state.get("recommended_department"),
        "case_summary": state.get("primary_concern") or state.get("symptoms"),
        "diagnosis": state.get("previous_diagnosis"),
        "diagnosis_status": state.get("diagnosis_status"),
        "previous_treatments": _plain(state.get("previous_treatments")),
        "previous_investigations": _plain(state.get("previous_investigations")),
        "patient_questions": _plain(state.get("patient_questions")),
        "reported_documents": _plain(state.get("documents") or []),
        "uploaded_document_ids": _plain(state.get("uploaded_documents") or []),
    }


def create_appointment_ticket_from_state(
    service: TicketService,
    patient_id: str,
    conversation_id: str,
    state: Dict[str, Any],
    idempotency_key: str,
):
    return service.create_appointment_request(
        patient_id, conversation_id, appointment_payload_from_state(state), idempotency_key
    )


def create_medical_review_ticket_from_state(
    service: TicketService,
    patient_id: str,
    conversation_id: str,
    state: Dict[str, Any],
    idempotency_key: str,
    documents_already_stored: bool = False,
):
    return service.create_medical_review_request(
        patient_id, conversation_id, medical_review_payload_from_state(state),
        idempotency_key, documents_already_stored=documents_already_stored,
    )
