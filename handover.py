"""Human-request detection and coordinator case summaries for Selin."""

import logging
import re
from typing import Any, Dict, List

from safety import is_human_message, message_text, normalize_text

logger = logging.getLogger(__name__)

# Match requests for a person/team, not ordinary requests to see a doctor.
_HUMAN_REQUEST_PATTERNS = [
    # English: explicit person / agent / coordinator requests.
    r"\b(?:talk|speak|connect|transfer|chat|get|put me through)\b.{0,45}\b(?:human|real person|person|agent|representative|coordinator|someone|somebody|advisor|consultant|your team|staff member)\b",
    r"\b(?:connect|transfer|put)\s+me\s+(?:to|with)\s+(?:someone|somebody|a person|a human|an agent|your team|a coordinator)\b",
    r"\b(?:connect|transfer)\s+me(?:\s+please)?[?.!]*$",
    r"\bput\s+me\s+through(?:\s+please)?[?.!]*$",
    r"\b(?:can|could|would)\s+(?:someone|somebody|a person|a coordinator|your team)\s+(?:please\s+)?(?:call|contact|message|speak|talk)\s+me\b",
    r"\b(?:can|could|would)\s+(?:someone|somebody)\s+from\s+your\s+team\s+(?:please\s+)?(?:call|contact|message)\s+me\b",
    r"\b(?:i\s+)?(?:want|need|would like|prefer)\s+(?:to\s+)?(?:speak|talk|chat)\s+(?:to|with)\s+(?:someone|somebody|a person|a human|an agent|a coordinator|your team)\b",
    r"\b(?:i\s+)?(?:want|need|would like)\s+(?:a\s+)?(?:human|real person|live agent|representative|coordinator|staff member)\b",
    r"\b(?:human|live agent|real person|real human)\s+(?:please|now)\b",
    r"\b(?:please\s+)?have\s+(?:someone|a person|a coordinator|your team)\s+(?:contact|call|message)\s+me\b",
    # Arabic (including common Libyan phrasing).
    r"(?:اريد|أريد|ابي|ابغي|نبي|عايز|بدي|ممكن).{0,45}(?:موظف|شخص|انسان|إنسان|مندوب|منسق|ممثل|بشري|حد من الفريق)",
    r"(?:كلم|اكلم|أتكلم|اتكلم|نكلم|اتحدث|أتحول|حولني|حوّلني).{0,45}(?:موظف|شخص|انسان|إنسان|مندوب|منسق|ممثل|الفريق)",
    r"(?:خلي|خليني|خلونا).{0,35}(?:نكلم|نتكلم|نتواصل).{0,25}(?:موظف|شخص|حد|الفريق)",
    r"(?:موظف|شخص|انسان|إنسان)\s+حقيقي",
    # Turkish and common ASCII transliteration.
    r"\b(?:insan|gercek\s+bir\s+kisi|gercek\s+biri|temsilci|yetkili|danisman|koordinator|musteri temsilcisi)\w*\s+(?:ile|yle|la|le)?\s*(?:konus|gorus|iletisim kur)",
    r"\b(?:insanla|biriyle|temsilciyle|yetkiliyle|danismanla|koordinatorle)\s+(?:konus|gorus)",
    r"\b(?:beni|bana)\s+(?:bir\s+)?(?:yetkili|temsilci|koordinator|insan)\s+(?:arasın|arasin|baglasin|bağlasın)\b",
]

_COMPILED_HUMAN_REQUESTS = [
    re.compile(normalize_text(pattern), re.IGNORECASE)
    for pattern in _HUMAN_REQUEST_PATTERNS
]


def detect_human_request(text: str) -> bool:
    """Return True when the latest patient message requests human assistance."""
    normalized = normalize_text(text or "")
    return any(pattern.search(normalized) for pattern in _COMPILED_HUMAN_REQUESTS)


_FIELDS = [
    ("patient_name", "Name"), ("age", "Age"), ("gender", "Gender"),
    ("country", "Country"), ("city", "City"),
    ("preferred_language", "Preferred language"), ("contact", "Contact"),
    ("symptoms", "Main concern / symptoms"),
    ("symptom_duration", "Duration"), ("pain_location", "Pain location"),
    ("pain_severity", "Pain severity"), ("associated_symptoms", "Associated symptoms"),
    ("medical_history", "Medical history"), ("current_medications", "Medications"),
    ("previous_diagnosis", "Previous diagnosis"),
    ("previous_investigations", "Previous investigations / reports"),
]


def build_handover_summary(state: Dict[str, Any]) -> Dict[str, Any]:
    """Build a deterministic case summary; do not make clinical conclusions."""
    messages: List[Any] = state.get("messages", []) or []
    recent = [message_text(message) for message in messages if is_human_message(message)][-5:]
    profile = {label: state[key] for key, label in _FIELDS if state.get(key)}

    lines = [
        f"Reason for handover: {state.get('handover_reason') or 'unspecified'}",
        f"Urgency: {state.get('urgency_level') or 'routine'}",
        f"Conversation language: {state.get('language') or 'unknown'}",
        f"Channel: {state.get('channel') or 'unknown'}",
    ]
    if state.get("emergency_reason"):
        lines.append(f"Warning-sign category: {state['emergency_reason']}")
    lines.extend(f"{key}: {value}" for key, value in profile.items())
    if state.get("recommended_department"):
        lines.append(f"Suggested department (navigation only): {state['recommended_department']}")
    if state.get("missing_information"):
        lines.append("Still missing: " + ", ".join(state["missing_information"]))
    lines.append("Latest patient messages:")
    lines.extend(f"  - {text}" for text in recent)

    return {
        "reason": state.get("handover_reason"),
        "urgency": state.get("urgency_level"),
        "language": state.get("language"),
        "channel": state.get("channel"),
        "patient_profile": profile,
        "recommended_department": state.get("recommended_department"),
        "missing_information": state.get("missing_information", []),
        "recent_patient_messages": recent,
        "text": "\n".join(lines),
    }


def log_notifier(summary: Dict[str, Any], reason: str) -> None:
    """Default notifier: logs locally only; it does not send a message."""
    logger.warning("COORDINATOR NOTIFICATION [%s]\n%s", reason, summary.get("text", ""))
