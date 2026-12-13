
from typing import Annotated, Any, Dict, List, Optional, TypedDict

from langchain_core.messages import AnyMessage
from langgraph.graph.message import add_messages


class PatientIntakeState(TypedDict, total=False):
    """
    Central state for one Selin patient conversation.

    This state is shared between LangGraph nodes.

    It stores:
    - Conversation history
    - Patient profile
    - Medical case information
    - Specialty-specific details
    - Medical document information
    - Intake progress
    - Safety screening
    - Appointment requests
    - Human coordination
    - Lead journey information

    IMPORTANT:
    Keep field names compatible with:
    extraction.py, validation.py, safety.py,
    prompts.py, graph.py and other LangGraph nodes.

    total=False allows fields to be added progressively.
    Nodes should initialize operational defaults when needed.
    """

    # =========================================================
    # 1. CONVERSATION AND CHANNEL
    # =========================================================

    messages: Annotated[List[AnyMessage], add_messages]

    thread_id: Optional[str]
    channel: Optional[str]             # web, whatsapp, etc.

    language: Optional[str]            # Current detected language: ar, en, tr
    preferred_language: Optional[str]  # Patient's preferred language

    conversation_status: Optional[str] # active, waiting, completed, handed_over

    consent_status: Optional[str]      # unknown, granted, declined
    consent_timestamp: Optional[str]

    # =========================================================
    # 2. PATIENT PROFILE
    # =========================================================

    patient_name: Optional[str]
    age: Optional[int]
    gender: Optional[str]

    country: Optional[str]
    city: Optional[str]

    contact: Optional[str]
    email: Optional[str]
    preferred_contact_method: Optional[str]

    # =========================================================
    # 3. GENERAL MEDICAL CASE
    # =========================================================

    # Main concern and specialty navigation

    symptom_category: Optional[str]
    primary_concern: Optional[str]
    recommended_department: Optional[str]
    department_confidence: Optional[float]

    # Symptoms

    symptoms: Optional[str]
    symptom_duration: Optional[str]
    symptom_start_date: Optional[str]

    pain_location: Optional[str]
    pain_severity: Optional[str]
    associated_symptoms: Optional[str]

    # Medical background

    previous_diagnosis: Optional[str]
    diagnosis_status: Optional[str]  # suspected, confirmed, unknown

    medical_history: Optional[str]
    current_medications: Optional[str]
    allergies: Optional[str]

    previous_treatments: Optional[str]
    previous_investigations: Optional[str]

    # =========================================================
    # 4. SPECIALTY-SPECIFIC MEDICAL INFORMATION
    # =========================================================

    # Flexible structure for specialty-specific details.
    #
    # Oncology example:
    # {
    #     "tumor_size": "3.5 cm",
    #     "tumor_location": "breast",
    #     "tumor_side": "left",
    #     "biopsy_status": "available"
    # }
    #
    # Kidney example:
    # {
    #     "affected_kidney": "right",
    #     "creatinine_value": "2.1",
    #     "dialysis_status": "not reported"
    # }
    #
    # These details are patient-reported information,
    # not clinical conclusions.

    specialty_details: Dict[str, Any]

    # =========================================================
    # 5. MEDICAL DOCUMENTS
    # =========================================================

    # Each document is represented as a dictionary.
    #
    # Example:
    # {
    #     "document_type": "biopsy report",
    #     "availability": "available",
    #     "document_date": "last week",
    #     "notes": None
    # }
    #
    # IMPORTANT:
    # Availability means the patient reports having the document.
    # It does not mean the document has been uploaded or reviewed.

    documents: List[Dict[str, Any]]

    document_availability: Optional[str]
    # available, unavailable, unknown

    document_review_status: Optional[str]
    # not_started, pending, completed

    # Future upload integration fields.
    # These must be populated only by the document-upload system.

    uploaded_documents: List[Dict[str, Any]]

    # =========================================================
    # 6. INTAKE PROGRESS
    # =========================================================

    missing_information: List[str]
    helpful_information: List[str]

    # Per-field patient response status: answered, unanswered, unknown,
    # unavailable or declined. Prevents repeated questions after a clear reply.
    question_status: Dict[str, str]

    intake_complete: bool
    intake_stage: Optional[str]

    next_question_topic: Optional[str]

    medical_review_required: bool

    # Patient-selected coordination journey. This records the patient's
    # preference; it does not itself create a ticket or submit a request.
    patient_journey: Optional[str]  # appointment, report_review, information_only
    report_review_intent: bool

    # Possible intake stages:
    # initial_contact
    # patient_profile
    # medical_information
    # specialty_intake
    # document_collection
    # appointment_request
    # completed
    # human_handover

    # =========================================================
    # 7. SAFETY SCREENING
    # =========================================================

    screening_status: Optional[str]

    symptom_context: Optional[str]
    clarification_required: bool

    matched_signs: List[Dict[str, Any]]
    screening_source: Optional[str]

    urgency_level: Optional[str]
    # routine, urgent_review, emergency

    emergency_flag: bool
    emergency_reason: Optional[str]
    emergency_message_sent: bool

    # Emergency episode tracking. Patient-reported changes are not clinical
    # clearance. Only an authorized clinician/coordinator workflow may set
    # emergency_clearance_status to "cleared_by_clinician".
    emergency_episode_status: Optional[str]  # inactive, active, cleared_by_clinician
    emergency_patient_reported_status: Optional[str]  # unknown, ongoing, reported_resolved
    emergency_care_contact_status: Optional[str]  # unknown, contacted
    emergency_reassurance_received: bool
    emergency_last_patient_update: Optional[str]
    emergency_followup_count: int
    emergency_clearance_status: Optional[str]  # not_cleared, cleared_by_clinician

    # Sticky human escalation state.
    # It must not be cleared automatically by the AI.

    human_handover: bool
    handover_reason: Optional[str]
    handover_message_sent: bool

    handover_summary: Optional[Dict[str, Any]]
    notified_reason: Optional[str]

    # =========================================================
    # 8. APPOINTMENT REQUEST
    # =========================================================

    appointment_intent: bool

    appointment_specialty: Optional[str]
    preferred_doctor: Optional[str]

    preferred_date: Optional[str]
    preferred_time: Optional[str]
    preferred_timezone: Optional[str]

    appointment_status: Optional[str]

    appointment_request_id: Optional[str]

    # Only populated after confirmation from the real
    # hospital or appointment-booking system.

    confirmed_appointment_id: Optional[str]
    confirmed_appointment_datetime: Optional[str]

    # Appointment status examples:
    #
    # not_requested
    # details_needed
    # request_pending
    # under_review
    # confirmed
    # rejected
    # cancelled

    # =========================================================
    # 9. HUMAN COORDINATION
    # =========================================================

    handover_status: Optional[str]

    assigned_coordinator: Optional[str]

    coordinator_notification_status: Optional[str]
    coordinator_notification_reference: Optional[str]

    # Notification examples:
    # not_sent, pending, sent, failed

    # =========================================================
    # 10. LEAD AND PATIENT JOURNEY
    # =========================================================

    lead_status: Optional[str]

    lead_source: Optional[str]

    last_patient_activity: Optional[str]

    follow_up_status: Optional[str]
    follow_up_count: int

    # Suggested lead statuses:
    #
    # new_lead
    # intake_in_progress
    # medical_review_required
    # appointment_request_pending
    # appointment_confirmed
    # human_handover_requested
    # inactive_lead
    # recovery_follow_up
    # closed
