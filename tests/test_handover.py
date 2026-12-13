import pytest

from handover import build_handover_summary, detect_human_request
from language import detect_language


@pytest.mark.parametrize("text", [
    "I want to talk to a real person",
    "Can I speak to a human?",
    "connect me",
    "Can someone from your team call me?",
    "Please have a coordinator contact me",
    "I want to speak with someone",
    "أريد التحدث مع موظف",
    "نبي نكلم شخص",
    "gerçek biriyle konuşmak istiyorum",
    "temsilciyle görüşmek istiyorum",
])
def test_detects_human_request(text):
    assert detect_human_request(text)


@pytest.mark.parametrize("text", [
    "I have back pain", "What does the coordinator do?", "أعاني من ألم في الظهر",
    "I want to see a doctor", "I need information about your team",
])
def test_ordinary_messages_are_not_human_requests(text):
    assert not detect_human_request(text)


@pytest.mark.parametrize("text,lang", [
    ("My back hurts", "en"),
    ("ظهري يؤلمني منذ ثلاثة أشهر", "ar"),
    ("Merhaba, bel ağrım var", "tr"),
    ("bel agrim var", "tr"),
    ("nefes alamiyorum", "tr"),
    ("gogsumde agri var", "tr"),
    ("I can't breathe", "en"),
    ("I want treatment in Türkiye at Medipol", "en"),
    ("I am travelling to Istanbul for treatment at Medipol", "en"),
    ("Türkiye'de tedavi almak istiyorum", "tr"),
    ("Please speak Turkish", "tr"),
    ("Merhaba, bel ağrım var", "tr"),
])
def test_language_detection(text, lang):
    assert detect_language(text) == lang


def test_short_message_keeps_previous_language():
    assert detect_language("55", "ar") == "ar"
    assert detect_language("ok", "tr") == "tr"


def test_summary_contains_what_a_coordinator_needs():
    class M:
        type, content = "human", "I have back pain and my legs are numb"
    summary = build_handover_summary({
        "messages": [M()], "patient_name": "Ahmed", "age": 55, "country": "Libya",
        "symptoms": "back pain", "handover_reason": "patient_request",
        "urgency_level": "routine", "language": "en", "channel": "web",
        "missing_information": ["pain_severity"],
    })
    text = summary["text"]
    for needle in ("Ahmed", "55", "Libya", "back pain", "patient_request",
                   "pain_severity", "my legs are numb"):
        assert needle in text
