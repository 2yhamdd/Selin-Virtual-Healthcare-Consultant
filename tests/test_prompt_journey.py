from prompts import build_system_prompt


def test_first_message_uses_new_selin_introduction_and_no_handover_pitch():
    prompt = build_system_prompt({"language": "en"}, is_first_turn=True)
    assert "your AI assistant at TipWay" in prompt
    assert "next steps for your treatment" in prompt
    assert "human coordinator can take over" not in prompt


def test_report_review_preference_is_not_redirected_to_appointment():
    prompt = build_system_prompt(
        {"language": "en", "patient_journey": "report_review", "report_review_intent": True},
        is_first_turn=False,
    )
    assert "PATIENT JOURNEY SELECTED: report_review" in prompt
    assert "Do not redirect them to appointment booking" in prompt


def test_appointment_intent_focuses_on_coordination_preferences():
    prompt = build_system_prompt(
        {"language": "en", "appointment_intent": True},
        is_first_turn=False,
    )
    assert "APPOINTMENT INTENT" in prompt
    assert "rather than reopening the full medical intake" in prompt


def test_closed_question_statuses_are_excluded_from_missing_question_list():
    prompt = build_system_prompt(
        {
            "language": "en",
            "missing_information": ["symptom_duration", "country", "age"],
            "question_status": {
                "symptom_duration": "unknown",
                "country": "unavailable",
            },
        },
        is_first_turn=False,
    )
    missing_section = prompt.split("MISSING INFORMATION", 1)[1]
    assert "age" in missing_section
    assert "symptom_duration" not in missing_section
    assert "country" not in missing_section
