
"""Patient intake validation and specialty navigation.

Required fields guide the initial patient intake.
Helpful fields provide additional context for the specialist.

Missing information does not prevent a patient from proceeding
to human coordination.

Department mappings and intake requirements are drafts and must
be reviewed by TipWay's clinical team before production use.
"""

from typing import Any, Dict, List, Optional

from safety import normalize_text


# Minimum information expected during initial intake.
CORE_REQUIRED = [
    "patient_name",
    "age",
    "symptoms",
    "symptom_duration",
    "country",
]

SPECIALTY_INTAKE: Dict[str, Dict[str, Any]] = {
    "back_spine": {
        "department": "Neurosurgery or Orthopedics (spine)",
        "required": [
            "pain_location",
            "pain_severity",
            "associated_symptoms",
        ],
        "helpful": [
            "previous_investigations",
            "previous_diagnosis",
        ],
    },
    "kidney_urology": {
        "department": "Nephrology or Urology",
        "required": [
            "associated_symptoms",
            "previous_investigations",
        ],
        "helpful": [
            "previous_diagnosis",
            "current_medications",
        ],
    },
    "cardiac": {
        "department": "Cardiology or Cardiovascular Surgery",
        "required": [
            "associated_symptoms",
            "previous_diagnosis",
            "current_medications",
        ],
        "helpful": [
            "previous_investigations",
        ],
    },
    "oncology": {
        "department": "Oncology",
        "required": [
            "previous_diagnosis",
            "previous_investigations",
        ],
        "helpful": [
            "diagnosis_status",
            "specialty_details",
            "documents",
        ],
    },
    "ivf_fertility": {
        "department": "IVF / Reproductive Medicine",
        "required": [
            "medical_history",
            "previous_investigations",
        ],
        "helpful": [
            "current_medications",
        ],
    },
    "orthopedic": {
        "department": "Orthopedics",
        "required": [
            "pain_location",
            "associated_symptoms",
        ],
        "helpful": [
            "previous_investigations",
        ],
    },
    "neurological": {
        "department": "Neurology or Neurosurgery",
        "required": [
            "associated_symptoms",
            "previous_investigations",
        ],
        "helpful": [
            "previous_diagnosis",
            "current_medications",
        ],
    },
    "other": {
        "department": None,
        "required": [],
        "helpful": [],
    },
}

CATEGORIES = list(SPECIALTY_INTAKE.keys())

_BACK_KEYWORDS = (
    "back pain",
    "ألم الظهر",
    "الم الظهر",
    "وجع الظهر",
    "bel agri",
    "sirt agri",
)


def _has_value(value: Any) -> bool:
    """Check whether a field contains meaningful information."""

    if value is None:
        return False

    if isinstance(value, str):
        return bool(value.strip()) and value.strip().lower() != "unknown"

    if isinstance(value, (list, dict)):
        return bool(value)

    return True


def infer_category(
    patient_data: Dict[str, Any],
) -> Optional[str]:
    """Identify the specialty category."""

    category = patient_data.get("symptom_category")

    if category in SPECIALTY_INTAKE:
        return category

    text = " ".join(
        str(patient_data.get(field) or "")
        for field in ("symptoms", "primary_concern")
    )

    normalized_text = normalize_text(text)

    if any(
        normalize_text(keyword) in normalized_text
        for keyword in _BACK_KEYWORDS
    ):
        return "back_spine"

    return None


def validate_patient_information(
    patient_data: Dict[str, Any],
) -> Dict[str, Any]:
    """
    Validate patient information.

    missing_information:
        Required information that has not been collected.

    helpful_information:
        Optional details that may improve case preparation.

    intake_complete:
        True only when all configured required information
        has been collected.

    Optional documents and specialty details do not block intake.
    """

    missing: List[str] = [
        field
        for field in CORE_REQUIRED
        if not _has_value(patient_data.get(field))
    ]

    category = infer_category(patient_data)
    config = SPECIALTY_INTAKE.get(category or "", {})

    if config:
        for field in config.get("required", []):
            if (
                not _has_value(patient_data.get(field))
                and field not in missing
            ):
                missing.append(field)

    helpful: List[str] = []

    if config:
        for field in config.get("helpful", []):
            if not _has_value(patient_data.get(field)):
                helpful.append(field)

    result: Dict[str, Any] = {
        "missing_information": missing,
        "helpful_information": helpful,
        "intake_complete": len(missing) == 0,
    }

    if config.get("department"):
        result["recommended_department"] = config["department"]

    return result
