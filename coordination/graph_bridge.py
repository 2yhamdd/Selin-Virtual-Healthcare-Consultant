"""Adapters that translate Selin's LangGraph state into coordination records.

These helpers are intentionally not wired into graph.py yet. They provide a
small, testable boundary for the later workflow integration.
"""
from __future__ import annotations

from typing import Any, Dict

from .models import ConversationInput, PatientInput
from .repository import SQLiteCoordinationRepository
from .service import TicketService
from .config import normalize_e164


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
    external_user_id: str | None = None,
):
    """Create/update patient and conversation using a stable channel identity.

    When external_user_id is supplied, it is the identity key for that channel.
    Cross-channel linking is never inferred from a name or unverified email.
    """
    contact = state.get("contact")
    channel = state.get("channel") or "web"
    whatsapp_number = None
    if channel == "whatsapp" and isinstance(contact, str) and contact.strip():
        try:
            whatsapp_number = normalize_e164(contact)
        except ValueError:
            # A malformed or non-E.164 contact must not become a WhatsApp identity.
            whatsapp_number = None

    if channel == "whatsapp" and external_user_id:
        try:
            whatsapp_number = normalize_e164(external_user_id)
        except ValueError as exc:
            raise ValueError("WhatsApp external_user_id must be a verified E.164 sender number") from exc

    patient_input = PatientInput(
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
            "contact": contact if not whatsapp_number else None,
            "lead_source": state.get("lead_source"),
        },
    )

    if external_user_id:
        patient_id = repository.get_or_create_patient_for_identity(
            channel, external_user_id, patient_input
        )
        existing_thread = repository.get_conversation_by_external_thread(
            channel, external_thread_id
        )
        if existing_thread and existing_thread["patient_id"] != patient_id:
            raise ValueError(
                "Conversation thread is already associated with a different channel identity."
            )
        conversation_id = repository.get_or_create_conversation(
            patient_id,
            ConversationInput(
                channel=channel,
                external_thread_id=external_thread_id,
                status=state.get("conversation_status") or "active",
            ),
        )
        return patient_id, conversation_id

    existing_conversation = repository.get_conversation_by_external_thread(
        channel, external_thread_id
    )
    if existing_conversation:
        current_patient_id = existing_conversation["patient_id"]
        if whatsapp_number:
            matched_patient = repository.get_patient_by_whatsapp_number(whatsapp_number)
        else:
            matched_patient = None
        if matched_patient and matched_patient["patient_id"] != current_patient_id:
            # A phone-matched record already exists; reuse that canonical patient.
            patient_id = matched_patient["patient_id"]
            repository.update_patient(patient_id, patient_input)
        else:
            patient_id = current_patient_id
            repository.update_patient(patient_id, patient_input)
    else:
        patient_id = repository.upsert_patient(patient_input)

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
