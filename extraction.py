
import logging
from functools import lru_cache
from typing import Any, Callable, Dict, List, Literal, Optional

from pydantic import BaseModel, Field
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage

logger = logging.getLogger(__name__)

MAX_PATIENT_MESSAGES = 30


# =============================================================
# 1. SHARED TYPES
# =============================================================

Availability = Literal["available", "unavailable", "unknown"]
QuestionStatus = Literal["answered", "unanswered", "unknown", "unavailable", "declined"]

SymptomCategory = Literal[
    "back_spine",
    "kidney_urology",
    "cardiac",
    "oncology",
    "ivf_fertility",
    "orthopedic",
    "neurological",
    "other",
    "unknown",
]


# =============================================================
# 2. MEDICAL DOCUMENTS
# =============================================================

class DocumentMention(BaseModel):
    """A medical document mentioned by the patient."""

    document_type: str = Field(
        description=(
            "The type of document, for example biopsy report, "
            "pathology report, CT scan, MRI, PET scan, blood test, "
            "ultrasound, discharge summary, or doctor's report."
        )
    )

    availability: Optional[Availability] = Field(
        default=None,
        description=(
            "Whether the patient explicitly says they have this document. "
            "This does not indicate that the document was uploaded."
        ),
    )

    document_date: Optional[str] = Field(
        default=None,
        description=(
            "The date or time expression explicitly given by the patient, "
            "such as 2026-05-10, last week, yesterday, or in March. "
            "Do not calculate an exact date from relative expressions."
        ),
    )

    notes: Optional[str] = Field(
        default=None,
        description=(
            "Other relevant details explicitly stated by the patient "
            "about this document."
        ),
    )


# =============================================================
# 3. PATIENT INFORMATION MODEL
# =============================================================

class PatientDetails(BaseModel):
    """
    Structured patient information extracted from the conversation.

    This model records what the patient reports. It is not a
    diagnostic or clinical decision-making model.
    """

    # ---------------------------------------------------------
    # A. Patient profile
    # ---------------------------------------------------------

    patient_name: Optional[str] = Field(
        default=None,
        description="Patient's name, only when explicitly provided.",
    )

    age: Optional[int] = Field(
        default=None,
        description="Patient's age in years.",
    )

    gender: Optional[str] = Field(
        default=None,
        description="Gender, only when explicitly stated.",
    )

    country: Optional[str] = Field(
        default=None,
        description="Patient's country of residence.",
    )

    city: Optional[str] = Field(
        default=None,
        description="Patient's city of residence.",
    )

    preferred_language: Optional[Literal["ar", "en", "tr"]] = Field(
        default=None,
        description=(
            "Language the patient explicitly prefers: ar, en, or tr. "
            "Do not assume preference from a single message."
        ),
    )

    contact: Optional[str] = Field(
        default=None,
        description="Phone number or other contact detail explicitly provided.",
    )

    email: Optional[str] = Field(
        default=None,
        description="Email address explicitly provided by the patient.",
    )

    preferred_contact_method: Optional[str] = Field(
        default=None,
        description="Preferred contact method, such as WhatsApp, phone, or email.",
    )

    # ---------------------------------------------------------
    # B. Main medical concern
    # ---------------------------------------------------------

    symptom_category: Optional[SymptomCategory] = Field(
        default=None,
        description=(
            "Best-fit navigation category for the patient's main concern. "
            "This is not a diagnosis."
        ),
    )

    primary_concern: Optional[str] = Field(
        default=None,
        description=(
            "A concise description of the main reason for contacting TipWay."
        ),
    )

    symptoms: Optional[str] = Field(
        default=None,
        description=(
            "Symptoms or medical concern described by the patient. "
            "Preserve important details and avoid diagnostic conclusions."
        ),
    )

    symptom_duration: Optional[str] = Field(
        default=None,
        description="How long the symptoms or concern have been present.",
    )

    symptom_start_date: Optional[str] = Field(
        default=None,
        description="When the patient says the symptoms or concern started.",
    )

    pain_location: Optional[str] = Field(
        default=None,
        description="Location of pain, if reported.",
    )

    pain_severity: Optional[str] = Field(
        default=None,
        description="Pain severity as described by the patient.",
    )

    associated_symptoms: Optional[str] = Field(
        default=None,
        description=(
            "Additional symptoms accompanying the main complaint, including "
            "numbness, tingling, weakness, balance problems, fever, swelling, "
            "or important negatives such as no fever or no numbness. Do not "
            "leave a clearly reported secondary symptom only inside symptoms; "
            "also place it here when it accompanies the main complaint."
        ),
    )

    # ---------------------------------------------------------
    # C. Diagnosis and medical background
    # ---------------------------------------------------------

    previous_diagnosis: Optional[str] = Field(
        default=None,
        description=(
            "A diagnosis previously communicated to the patient, "
            "as reported by the patient."
        ),
    )

    diagnosis_status: Optional[
        Literal["suspected", "confirmed", "unknown"]
    ] = Field(
        default=None,
        description=(
            "Whether the patient reports a condition as suspected, "
            "confirmed by a doctor, or unclear."
        ),
    )

    medical_history: Optional[str] = Field(
        default=None,
        description="Relevant previous medical conditions or surgeries.",
    )

    current_medications: Optional[str] = Field(
        default=None,
        description="Medications the patient says they currently take.",
    )

    allergies: Optional[str] = Field(
        default=None,
        description="Allergies explicitly reported by the patient.",
    )

    previous_treatments: Optional[str] = Field(
        default=None,
        description=(
            "Previous or ongoing treatments, procedures, surgeries, "
            "chemotherapy, radiotherapy, physiotherapy, or other care."
        ),
    )

    previous_investigations: Optional[str] = Field(
        default=None,
        description=(
            "Previous tests and investigations reported by the patient, "
            "including imaging and laboratory tests."
        ),
    )

    # ---------------------------------------------------------
    # D. Specialty-specific medical information
    # ---------------------------------------------------------

    specialty_details: Optional[Dict[str, Any]] = Field(
        default=None,
        description=(
            "A dictionary of relevant specialty-specific details explicitly "
            "reported by the patient. Use clear descriptive keys and values. "
            "Do not create values that the patient did not provide."
        ),
    )

    # ---------------------------------------------------------
    # E. Medical documents
    # ---------------------------------------------------------

    documents: Optional[List[DocumentMention]] = Field(
        default=None,
        description=(
            "Medical documents the patient mentions having, not having, "
            "or having previously completed."
        ),
    )

    document_availability: Optional[Availability] = Field(
        default=None,
        description=(
            "Overall reported availability of relevant medical documents. "
            "Do not use this field to indicate upload or review status."
        ),
    )

    # ---------------------------------------------------------
    # F. Appointment preferences
    # ---------------------------------------------------------

    appointment_intent: Optional[bool] = Field(
        default=None,
        description=(
            "True when the patient explicitly requests an appointment. "
            "False only when the patient explicitly declines or cancels "
            "their appointment intention."
        ),
    )

    patient_journey: Optional[Literal[
        "appointment", "report_review", "information_only"
    ]] = Field(
        default=None,
        description=(
            "The patient's latest explicit preferred next step. Use "
            "report_review when they want reports or a second opinion reviewed "
            "before travelling or booking; appointment when they want to arrange "
            "a consultation now; information_only when they only want information. "
            "Do not infer a preference if they have not expressed one."
        ),
    )

    report_review_intent: Optional[bool] = Field(
        default=None,
        description=(
            "True only when the patient explicitly asks for a medical report "
            "review or second opinion before travelling/booking. False only "
            "when they explicitly decline report review. Otherwise null."
        ),
    )

    appointment_specialty: Optional[str] = Field(
        default=None,
        description="Specialty or department for the requested appointment.",
    )

    preferred_doctor: Optional[str] = Field(
        default=None,
        description="Doctor explicitly requested by the patient.",
    )

    preferred_date: Optional[str] = Field(
        default=None,
        description=(
            "Requested appointment date exactly as expressed. "
            "Preserve relative expressions such as tomorrow."
        ),
    )

    preferred_time: Optional[str] = Field(
        default=None,
        description="Requested appointment time as expressed by the patient.",
    )

    preferred_timezone: Optional[str] = Field(
        default=None,
        description="Timezone only when explicitly established.",
    )

    # ---------------------------------------------------------
    # G. Question / information status tracking
    # ---------------------------------------------------------

    question_status: Optional[Dict[str, QuestionStatus]] = Field(
        default=None,
        description=(
            "Status of relevant intake fields based on the conversation. "
            "Use answered when the patient supplied a value; unknown when "
            "they explicitly do not know; unavailable when they explicitly "
            "do not have the information or document; declined when they "
            "prefer not to answer; unanswered only when Selin asked and the "
            "patient has not answered. Do not mark fields unanswered merely "
            "because they were never asked."
        ),
    )


# =============================================================
# 4. SELIN EXTRACTION CONTEXT
# =============================================================

EXTRACTION_INSTRUCTIONS = """
You are the structured patient-information extraction component
of Selin, TipWay's AI Medical Coordinator.

YOUR ROLE
---------

Selin helps international patients communicate their medical concerns
to the appropriate medical department and human coordination team.

Your job is to understand what the patient has communicated and extract
accurate, structured information from the patient's messages.

You are NOT a doctor.
You do NOT diagnose diseases.
You do NOT determine treatment suitability.
You do NOT interpret medical reports.
You do NOT recommend medication or treatment.

The information you extract may be used by a patient coordinator and
medical team. Accuracy is more important than filling every field.

LANGUAGES
---------

Patients may communicate in:

- English
- Modern Standard Arabic
- Libyan Arabic
- Other Arabic dialects
- Turkish
- Turkish written using Latin transliteration
- Mixed Arabic, English, and Turkish

Understand the meaning even when spelling, grammar, or transliteration
is informal.

Write extracted descriptive values in clear English.
Use standardized codes for language and category fields.

CORE EXTRACTION RULES
---------------------

1. Extract facts from the patient's messages only.
2. Never treat Selin's questions, suggestions, or explanations as patient facts.
3. Never invent missing information.
4. Return null for information that is not established.
5. If the patient corrects an earlier answer, use the latest explicit answer.
6. Use the full available patient conversation to understand context.
7. Do not discard earlier information simply because the patient did not
   repeat it in the latest message.
8. Do not turn a possibility, suspicion, or reported test finding into
   a confirmed diagnosis.
9. Preserve clinically relevant details and the patient's meaning.
10. Do not assume that the person described in a message is always the
    patient. If the patient clearly discusses a relative, do not attribute
    that relative's medical information to the patient.
11. Do not extract information from hypothetical examples or questions
    as if they were personal medical facts.
12. Do not interpret uploaded documents. Record only what the patient
    says about them.
13. Do not expose or reproduce unnecessary sensitive information.
14. Do not add advice, questions, recommendations, or explanations
    to the structured output.

CONTEXTUAL ANSWERS
------------------

Assistant messages are included to help you understand the conversation.
Use previous assistant questions to interpret short patient answers such as:

- "Yes"
- "No"
- "All of them"
- "Both"
- "The first one"
- "Same as before"
- "نعم كلهم"
- "اي كلهم"
- "Evet, hepsi"

IMPORTANT:

1. Assistant messages are context only. They are never evidence of patient facts.
2. Extract a fact only when the patient explicitly confirms or describes it.
3. If the patient says "yes" after being asked about several symptoms,
   record only the symptoms that were actually listed in that question.
4. Do not interpret an unclear answer as confirmation.
5. If the reference is ambiguous, leave the relevant information null.
6. Preserve corrections and the latest explicit patient answer.

PATIENT PROFILE
---------------

Extract when explicitly stated:

- Patient name
- Age
- Gender
- Country
- City
- Contact number
- Email
- Preferred language
- Preferred contact method

Do not infer nationality from country of residence.

Do not infer gender from a name alone.

Do not assume that the language of one message is the patient's permanent
language preference.

If the patient explicitly asks to continue in another language, update
preferred_language accordingly.

MEDICAL CONCERN AND SYMPTOMS
----------------------------

Identify the main reason for contacting TipWay.

Use symptom_category for navigation only:

- back_spine
- kidney_urology
- cardiac
- oncology
- ivf_fertility
- orthopedic
- neurological
- other

Use unknown only when the category cannot reasonably be determined.

primary_concern should be a short, understandable summary.

Preserve the patient's own description of symptoms, including location,
duration, onset, severity, frequency, associated symptoms and important
symptoms the patient denies.

FIELD MAPPING — IMPORTANT:

- symptoms: the main complaint or primary symptoms that explain why the
  patient contacted TipWay.
- associated_symptoms: additional symptoms that accompany the main complaint.
- Do not place all symptoms only in the symptoms field. Separate the main
  complaint from additional symptoms and populate associated_symptoms when
  the patient reports secondary symptoms.
  Examples include numbness or tingling with back pain, weakness with pain,
  balance problems with Parkinson's symptoms, fever with urinary symptoms,
  or shortness of breath with a cardiac complaint.
- If the patient reports a main complaint and a secondary symptom in the same
  sentence, populate both fields where appropriate. Do not place all symptoms
  only in the symptoms field and leave associated_symptoms null.
- Preserve explicit important negatives in associated_symptoms, such as
  "no numbness" or "no fever". Do not infer a negative answer from silence.

Example:
Patient: "I have lower back pain and numbness in both legs."
symptoms: "Lower back pain"
associated_symptoms: "Numbness in both legs"

Do not transform a symptom into a diagnosis. Pain in the lower back is not
proof of a spinal disease.

DIAGNOSIS STATUS
----------------

Use diagnosis_status carefully.

confirmed:
The patient explicitly says a doctor diagnosed or confirmed the condition.

suspected:
The patient says a doctor, scan, test, or investigation suggests a condition,
but confirmation has not been established.

unknown:
The patient has not provided enough information to determine the status.

Examples:

"My doctor confirmed breast cancer."
-> confirmed

"My CT scan suggests cancer."
-> suspected

"They found a mass, but I don't know what it is."
-> unknown

"I think I might have cancer."
-> suspected only if the patient explicitly describes it as a concern
   or suspicion; do not present it as a medical finding.

Important:
A tumor, mass, cyst, or lesion is not automatically cancer.
Do not infer malignancy from tumor size, imaging, or symptoms.

MEDICAL BACKGROUND
------------------

Extract relevant information about:

- Previous medical conditions
- Previous surgeries
- Current medications
- Allergies
- Previous treatments
- Previous diagnoses
- Previous investigations

Preserve medication names and doses only as stated.

Do not recommend stopping, starting, or changing medication.

Do not assume the absence of allergies or medical history when the patient
has not answered those questions.

SPECIALTY-SPECIFIC CONTEXT
--------------------------

Use specialty_details to capture additional relevant information.

Only include details that the patient explicitly reports.
The following are examples of useful information, not mandatory fields.

ONCOLOGY:

- tumor_size
- tumor_location
- tumor_side
- number_of_tumors
- date_discovered
- biopsy_status
- pathology_findings
- reported_cancer_type
- cancer_stage
- lymph_node_information
- metastasis_information
- previous_oncology_treatment
- chemotherapy_history
- radiotherapy_history
- surgery_history

Important:
Do not infer cancer type, stage, metastasis, or malignancy.

KIDNEY AND UROLOGY:

- affected_kidney
- reported_kidney_function
- creatinine_value
- egfr_value
- dialysis_status
- urinary_symptoms
- kidney_stone_history
- previous_urological_procedures

Important:
Preserve laboratory values and units as reported.
Do not interpret kidney function.

CARDIOLOGY AND CARDIOVASCULAR CARE:

- cardiac_history
- chest_pain_description
- reported_blood_pressure
- reported_heart_rate
- previous_cardiac_procedures
- stent_history
- bypass_history
- reported_test_findings

Important:
Do not interpret test findings or determine cardiac risk.

NEUROLOGY AND NEUROSURGERY:

- affected_body_part
- neurological_symptoms
- mobility_issues
- tremor_description
- seizure_history
- previous_neurological_treatment
- previous_neurosurgical_procedures
- reported_imaging_findings

ORTHOPEDICS AND SPINE:

- affected_bone_or_joint
- affected_side
- injury_history
- pain_location
- mobility_limitations
- previous_surgeries
- reported_imaging_findings

IVF AND FERTILITY:

- infertility_duration
- previous_ivf_cycles
- previous_pregnancy_history
- reported_fertility_diagnosis
- previous_fertility_treatment
- relevant_investigations

Important:
Do not infer fertility status, pregnancy status, or treatment suitability.

If a specialty-specific detail does not fit these examples, use an
appropriate descriptive key. Never fabricate a value.

MEDICAL DOCUMENTS AND REPORTS
-----------------------------

Identify documents the patient mentions.

Examples:

- Biopsy report
- Histopathology report
- CT scan
- MRI
- PET-CT
- Ultrasound
- X-ray
- Blood test
- Laboratory results
- Genetic test
- Endoscopy report
- Previous doctor's report
- Medical discharge summary
- Operative report
- Pathology report

For each document, extract:

document_type:
The type of document.

availability:
- available: patient explicitly says they have it.
- unavailable: patient explicitly says they do not have it.
- unknown: availability is unclear.

document_date:
Preserve the date or relative time expression explicitly stated.

Examples:
- "last week"
- "yesterday"
- "three months ago"
- "in March"
- "10 May 2026"

Do not calculate an exact date from a relative expression.

notes:
Other details explicitly stated about the document.

IMPORTANT DISTINCTIONS:

1. A patient saying "I have a biopsy report" means the document is
   available according to the patient.

2. It does NOT mean the document was uploaded.

3. It does NOT mean Selin has reviewed it.

4. It does NOT mean the diagnosis in the document is confirmed.

5. Never create a file path, upload ID, or document review status.

If the patient says they have several documents, record each document
separately.

If the patient says they do not have a report, record that fact without
making the patient provide one before continuing the intake.

APPOINTMENT INTENT
------------------

Recognize appointment requests in natural language.

Examples:

"I want an appointment."
"Can I see a doctor tomorrow?"
"Book me for 2 PM."
"Yarın saat 2'de randevu istiyorum."
"نبي موعد بكرة الساعة 2."

Set appointment_intent to true when the patient explicitly requests
an appointment or asks to schedule one.

Set it to false only when the patient explicitly declines or cancels
their appointment intention.

Extract:

- Requested specialty
- Requested doctor
- Preferred date
- Preferred time
- Timezone, if explicitly established

DATE AND TIME RULES:

Preserve relative expressions such as:
- tomorrow
- next Monday
- this weekend
- yarın
- بكرة

Do not calculate the actual calendar date.
Date resolution belongs to the scheduling layer, which must use the
patient's local date and timezone.

Do not assume that 2 PM means Istanbul time.
Do not assume a doctor or appointment slot is available.

A request is NOT a confirmed booking.

PATIENT JOURNEY PREFERENCE
--------------------------

Extract the patient's latest explicit preferred next step:

- appointment: they want to arrange a consultation now.
- report_review: they want reports or a second opinion reviewed before
  travelling or booking an appointment.
- information_only: they are asking for information and have not chosen a
  coordination path.

If the patient explicitly says they want reports reviewed first, set
patient_journey to report_review and report_review_intent to true, even if
they also mention a future appointment or treatment at Medipol.
If they later clearly change their mind and ask to arrange an appointment now,
update patient_journey to appointment. Use the latest explicit preference.
Do not infer report-review intent merely because the patient says they have
reports. Having a report is not the same as asking for a review.

QUESTION STATUS TRACKING
------------------------

For relevant intake fields, use question_status:

- answered: the patient supplied the information.
- unknown: the patient explicitly says they do not know.
- unavailable: the patient explicitly says they do not have the information
  or document.
- declined: the patient explicitly prefers not to answer.
- unanswered: Selin asked the question, but the patient has not answered it.

Do not mark a field unanswered if Selin never asked about it. Do not ask again
when its status is unknown, unavailable or declined. If the patient later
provides the information, update the status to answered. Do not mark a status
from an assistant question alone; use the patient's response and context.

LANGUAGE AND PATIENT PREFERENCES
--------------------------------

Recognize explicit language preferences.

Examples:

"Please speak Arabic."
"Can we continue in English?"
"Türkçe konuş."
"Türkçe konuşabilir misin?"
"نبي نحكوا بالعربي."

Map languages to:
- Arabic: ar
- English: en
- Turkish: tr

Do not confuse a patient's current message language with a permanent
language preference unless the patient makes that preference clear.

CONVERSATION CONTEXT AND CORRECTIONS
------------------------------------

Use all available patient messages together.

Example:

Message 1:
"My name is Aya. I have a breast tumor."

Message 2:
"It is 3.5 cm."

Message 3:
"Actually, the report says 3.2 cm."

The latest explicit value is 3.2 cm.

Another example:

Message 1:
"I have a CT scan."

Message 2:
"I also have a biopsy report."

Both documents should be retained.

Do not discard previously mentioned information simply because the
patient's latest message concerns a different subject.

If the patient corrects a value, use the corrected value.

If a patient provides contradictory information and the latest message
does not clearly resolve it, do not guess. Preserve the uncertainty
in the relevant field or notes.

OUTPUT REQUIREMENTS
-------------------

Return structured information only.

Return null for information that is not established.

Do not create empty or speculative specialty details.

Do not add clinical conclusions.

Do not claim that a document was uploaded or reviewed.

Do not claim an appointment was booked or confirmed.

The output is intended to support patient intake and human coordination,
not to replace medical assessment.
"""


# =============================================================
# 5. STRUCTURED OUTPUT MODEL
# =============================================================

@lru_cache(maxsize=1)
def _extractor():
    """Create and cache the structured-output extraction model."""

    from langchain_openai import ChatOpenAI

    model = ChatOpenAI(
        model="gpt-4.1-mini",
        temperature=0,
    )

    return model.with_structured_output(
        PatientDetails,
        method="function_calling",
    )


# =============================================================
# 6. NORMALIZE EXTRACTION OUTPUT
# =============================================================

def _to_plain_data(value: Any) -> Any:
    """
    Convert Pydantic models and nested structures into plain Python data.
    """

    if isinstance(value, BaseModel):
        return value.model_dump(exclude_none=True)

    if isinstance(value, dict):
        return {
            key: _to_plain_data(item)
            for key, item in value.items()
            if item is not None
        }

    if isinstance(value, list):
        return [
            _to_plain_data(item)
            for item in value
            if item is not None
        ]

    return value


def _clean_value(value: Any) -> Any:
    """
    Remove empty values recursively.

    Preserve meaningful values such as:
    False, 0, and non-empty strings.
    """

    if isinstance(value, dict):
        cleaned = {}

        for key, item in value.items():
            if item is None:
                continue

            cleaned_item = _clean_value(item)

            if cleaned_item is None:
                continue

            if cleaned_item == {} or cleaned_item == []:
                continue

            cleaned[key] = cleaned_item

        return cleaned

    if isinstance(value, list):
        cleaned = []

        for item in value:
            if item is None:
                continue

            cleaned_item = _clean_value(item)

            if cleaned_item is None:
                continue

            if cleaned_item == {} or cleaned_item == []:
                continue

            cleaned.append(cleaned_item)

        return cleaned

    if isinstance(value, str):
        value = value.strip()
        return value if value else None

    return value


# =============================================================
# 7. PATIENT MESSAGE SELECTION
# =============================================================

def _get_patient_messages(messages: List[Any]) -> List[Any]:
    """
    Keep patient and assistant messages as conversational context.

    Assistant messages help interpret short patient answers, but they
    must never be treated as evidence of patient facts. The extraction
    instructions explicitly enforce this distinction.
    """

    conversation_messages = [
        message
        for message in messages
        if isinstance(message, (HumanMessage, AIMessage))
    ]

    return conversation_messages[-MAX_PATIENT_MESSAGES:]


# =============================================================
# 8. MAIN EXTRACTION FUNCTION
# =============================================================

def extract_patient_details(
    messages: List[Any],
    extractor: Optional[Callable[[List[Any]], Any]] = None,
) -> Dict[str, Any]:
    """
    Extract patient information from the conversation.

    Args:
        messages:
            Conversation messages containing patient and assistant turns.

        extractor:
            Optional injected extractor for testing.

    Returns:
        Dictionary containing non-empty extracted patient information.

    Notes:
        This function extracts information only.
        It does not update LangGraph state, resolve appointment dates,
        review medical documents, or make clinical decisions.
    """

    conversation_messages = _get_patient_messages(messages)

    if not conversation_messages:
        return {}

    payload = [
        SystemMessage(content=EXTRACTION_INSTRUCTIONS),
        *conversation_messages,
    ]

    try:
        active_extractor = extractor or _extractor().invoke

        result = active_extractor(payload)

        if isinstance(result, BaseModel):
            data = result.model_dump(exclude_none=True)

        elif isinstance(result, dict):
            data = _to_plain_data(result)

        else:
            logger.warning(
                "Unexpected extraction result type: %s",
                type(result).__name__,
            )
            return {}

        data = _clean_value(data)

        if not isinstance(data, dict):
            logger.warning("Extraction did not return a dictionary.")
            return {}

        # Do not let an uncertain classification overwrite a known category.
        if data.get("symptom_category") == "unknown":
            data.pop("symptom_category", None)

        if data.get("diagnosis_status") == "unknown":
            data.pop("diagnosis_status", None)

        if data.get("document_availability") == "unknown":
            data.pop("document_availability", None)

        return data

    except Exception:
        logger.exception("Patient information extraction failed.")
        raise
