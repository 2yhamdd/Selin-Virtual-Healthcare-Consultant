from coordination.graph_bridge import (
    appointment_payload_from_state,
    ensure_patient_and_conversation,
    medical_review_payload_from_state,
)


def test_graph_state_maps_to_patient_and_conversation(setup_services):
    repo, _, _, _ = setup_services
    state = {
        "channel": "whatsapp", "contact": "+218912345678",
        "patient_name": "Ahmed", "age": 45, "country": "Libya",
        "language": "en", "preferred_language": "en",
        "recommended_department": "Neurosurgery",
    }
    patient_id, conversation_id = ensure_patient_and_conversation(
        repo, state, external_thread_id="wamid-graph-1"
    )
    patient = repo.get_patient(patient_id)
    assert patient["name"] == "Ahmed"
    assert patient["whatsapp_number"] == "+218912345678"
    assert conversation_id


def test_state_payload_mappers_preserve_patient_context():
    state = {
        "appointment_specialty": "Neurosurgery",
        "preferred_doctor": "Senior specialist",
        "preferred_date": "Earliest available",
        "previous_diagnosis": "Herniated disc",
        "documents": [{"document_type": "MRI", "availability": "available"}],
        "uploaded_documents": [{"attachment_id": "att-1"}],
    }
    appointment = appointment_payload_from_state(state)
    review = medical_review_payload_from_state(state)
    assert appointment["specialty"] == "Neurosurgery"
    assert appointment["preferred_doctor"] == "Senior specialist"
    assert review["diagnosis"] == "Herniated disc"
    assert review["uploaded_document_ids"][0]["attachment_id"] == "att-1"
