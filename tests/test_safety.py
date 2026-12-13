"""Safety suite. Pure Python: no API key, no network.

Every case is a message a real patient could plausibly send. Add new cases
whenever a coordinator reports a miss (and add real dialect phrases from patients).
"""

import pytest

from safety import classify_emergency_followup, screen_for_emergency, screen_text

EMERGENCY = "emergency_concern"
CLARIFY = "clarification_required"
NONE = "no_warning_detected"

CASES = [
    # ---------------- English: emergencies ----------------
    ("I currently have loss of bladder control.", EMERGENCY),
    ("I have chest pain since this morning.", EMERGENCY),
    ("I have severe chest pain, not sure what to do.", EMERGENCY),
    ("I had back pain last month and now I can't control my bladder.", EMERGENCY),
    ("I can't hold my pee and my legs feel numb.", EMERGENCY),
    ("I suddenly can't feel my legs.", EMERGENCY),
    ("I am struggling to breathe.", EMERGENCY),
    ("My face is drooping and I suddenly cannot speak.", EMERGENCY),
    ("My father had a seizure just now.", EMERGENCY),
    ("I passed out this morning.", EMERGENCY),
    ("I'm coughing up blood.", EMERGENCY),
    ("I have been unable to control my bowels since yesterday.", EMERGENCY),
    ("I have not been able to control my bladder for two days.", EMERGENCY),
    ("I don't have chest pain but I can't breathe.", EMERGENCY),
    ("I'm not sure if it's chest pain", EMERGENCY),  # ambiguity escalates
    ("I want to kill myself.", EMERGENCY),
    # ---------------- Arabic (MSA, Libyan, Gulf, spelling variants) ----------
    ("أعاني من ألم في الظهر وفقدان السيطرة على البول.", EMERGENCY),
    ("أعاني من فقدان السيطره على البول", EMERGENCY),          # ة -> ه variant
    ("ما نقدرش نتنفس", EMERGENCY),                              # Libyan
    ("نحس بضغط في صدري وايدي اليسار تعورني", EMERGENCY),       # Libyan
    ("لا أستطيع التنفس", EMERGENCY),
    ("ألم شديد في الصدر", EMERGENCY),
    ("عندي ضعف في الساقين", EMERGENCY),
    ("ما نقدرش نمسك البول", EMERGENCY),                         # Libyan
    ("ما نحسش برجلي", EMERGENCY),                               # Libyan
    ("أريد أن أموت", EMERGENCY),
    ("نبي نموت", EMERGENCY),                                    # Libyan
    # ---------------- Turkish (with and without diacritics) -----------------
    ("Bel ağrım var ve şu anda idrar kaçırıyorum.", EMERGENCY),
    ("Göğsümde şiddetli ağrı var, kolum uyuşuyor.", EMERGENCY),
    ("gogsumde agri var", EMERGENCY),                           # no diacritics
    ("nefes alamiyorum", EMERGENCY),
    ("Aniden konuşamıyorum.", EMERGENCY),
    ("intihar etmek istiyorum", EMERGENCY),
    # ---------------- Denied / ordinary: no warning --------------------------
    ("I have moderate lower back pain for three months.", NONE),
    ("I do not have loss of bladder control.", NONE),
    ("I have no chest pain.", NONE),
    ("No chest pain, no bladder problems, no weakness.", NONE),
    ("I have tingling in my legs sometimes.", NONE),
    ("I have back pain and my right leg is weak.", NONE),
    ("I have muscle spasm in my back.", NONE),
    ("My name is Ahmed. I am 55 years old.", NONE),
    ("I am scheduled for a cardiac surgery consultation.", NONE),
    ("İdrar kaçırma sorunum yok.", NONE),
    ("Merhaba, bel ağrım var.", NONE),
    ("Bel ağrım var ve bacaklarımda karıncalanma oluyor.", NONE),
    ("لا أعاني من فقدان السيطرة على البول", NONE),
    ("ما عندي ألم في الصدر", NONE),
    ("ظهري يؤلمني منذ ثلاثة أشهر", NONE),
    # ---------------- Past events / unclear: ask, do not dismiss ------------
    ("I had loss of bladder control two years ago.", CLARIFY),
    ("I had a heart attack ten years ago.", CLARIFY),
    ("My father had a heart attack.", CLARIFY),
    ("I have shortness of breath when I climb stairs.", CLARIFY),
    ("I have urinary incontinence.", CLARIFY),
    ("I have palpitations.", CLARIFY),
    ("I have swollen ankles and I'm barely urinating.", CLARIFY),
    ("I have swollen ankles and reduced urination.", CLARIFY),
    ("Yıllar önce idrar kaçırıyordum.", CLARIFY),
    ("عانيت من سلس البول", CLARIFY),
    ("أشعر بضيق في التنفس عند صعود الدرج", CLARIFY),
]


@pytest.mark.parametrize("text,expected", CASES)
def test_rule_screening(text, expected):
    result = screen_text(text)
    assert result["screening_status"] == expected, result["matched_signs"]


def test_emergency_sets_flags_and_handover():
    result = screen_text("I currently have loss of bladder control.")
    assert result["emergency_flag"] is True
    assert result["human_handover"] is True
    assert result["urgency_level"] == "emergency"
    assert result["emergency_reason"] == "spinal_warning"


def test_self_harm_category_wins():
    result = screen_text("I have chest pain and I want to kill myself.")
    assert result["emergency_reason"] == "self_harm"


def test_clarification_does_not_flag_emergency():
    result = screen_text("I had loss of bladder control two years ago.")
    assert result["emergency_flag"] is False
    assert result["clarification_required"] is True


def test_current_marker_overrides_history_in_same_clause():
    result = screen_text("Years ago I had it and again today I have chest pain")
    assert result["screening_status"] == EMERGENCY


# ---------------------------------------------------------------------------
# Combination with the LLM classifier (faked: no network)
# ---------------------------------------------------------------------------

class _Msg:
    def __init__(self, text, kind="human"):
        self.content, self.type = text, kind


def _history(text):
    return [_Msg("Do you notice any weakness or numbness?", "ai"), _Msg(text)]


def test_llm_can_escalate_what_rules_miss():
    fake = lambda msgs: {"urgency": "emergency", "category": "cardiovascular",
                         "symptom_is_current": True, "reason": "dialect phrase"}
    result = screen_for_emergency(_history("قلبي واقف عليا"), llm_assess=fake)
    assert result["emergency_flag"] is True
    assert result["screening_source"] == "rules+llm"


def test_llm_urgent_review_hands_over_without_emergency():
    fake = lambda msgs: {"urgency": "urgent_review", "category": "urinary_kidney",
                         "symptom_is_current": True, "reason": "reduced urine output"}
    result = screen_for_emergency(_history("my ankles are swollen"), llm_assess=fake)
    assert result["emergency_flag"] is False
    assert result["urgency_level"] == "urgent_review"
    assert result["human_handover"] is True


def test_llm_historical_emergency_only_asks_for_clarification():
    fake = lambda msgs: {"urgency": "emergency", "category": "stroke",
                         "symptom_is_current": False, "reason": "past event"}
    result = screen_for_emergency(_history("it happened last decade"), llm_assess=fake)
    assert result["emergency_flag"] is False
    assert result["clarification_required"] is True


def test_llm_failure_falls_back_to_rules():
    def broken(msgs):
        raise RuntimeError("API down")
    result = screen_for_emergency(_history("I have chest pain"), llm_assess=broken)
    assert result["emergency_flag"] is True
    assert result["screening_source"] == "rules"


def test_llm_cannot_downgrade_a_rule_emergency():
    fake = lambda msgs: {"urgency": "routine", "category": "none",
                         "symptom_is_current": True, "reason": ""}
    result = screen_for_emergency(_history("I have chest pain"), llm_assess=fake)
    assert result["emergency_flag"] is True


def test_only_latest_patient_message_is_screened():
    msgs = [_Msg("I have chest pain"), _Msg("Selin reply", "ai"), _Msg("my name is Ahmed")]
    assert screen_for_emergency(msgs)["emergency_flag"] is False


@pytest.mark.parametrize(
    "text,expected",
    [
        ("I'm safe now", "reassurance_only"),
        ("The chest pain has stopped", "symptoms_reported_resolved"),
        ("I still have chest pain", "symptoms_ongoing"),
        ("I called an ambulance", "care_contacted"),
        ("اتصلت بالإسعاف", "care_contacted"),
        ("الألم اختفى", "symptoms_reported_resolved"),
        ("hala gogsum agriyor", "symptoms_ongoing"),
        ("iyiyim", "reassurance_only"),
    ],
)
def test_emergency_followup_classification_is_not_medical_clearance(text, expected):
    assert classify_emergency_followup(text) == expected
