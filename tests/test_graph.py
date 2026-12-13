"""Graph routing tests. Offline: every external call (LLM, extractor, notifier) is faked."""

import pytest

pytest.importorskip("langgraph")
pytest.importorskip("langchain_core")

from langchain_core.messages import AIMessage, HumanMessage  # noqa: E402

from graph import build_graph  # noqa: E402
from state import PatientIntakeState  # noqa: E402

_counter = [0]


class Harness:
    """Builds a graph with fakes and records what was called."""

    def __init__(self, extracted=None, extractor_error=False, llm_assess=None):
        self.prompts, self.notifications, self.extractor_calls = [], [], 0
        self.extracted = extracted or {}
        self.extractor_error = extractor_error

        def extractor(payload):
            self.extractor_calls += 1
            if self.extractor_error:
                raise RuntimeError("extractor down")
            return dict(self.extracted)

        def responder(system_prompt, messages):
            self.prompts.append(system_prompt)
            return AIMessage(content="Selin reply")

        def notifier(summary, reason):
            self.notifications.append(reason)

        self.graph = build_graph(llm_assess=llm_assess, extractor=extractor,
                                 responder=responder, notifier=notifier)
        _counter[0] += 1
        self.config = {"configurable": {"thread_id": f"t{_counter[0]}"}}

    def say(self, text):
        return self.graph.invoke({"messages": [HumanMessage(content=text)]}, config=self.config)


def last_reply(result):
    return result["messages"][-1].content


def test_routine_reply_uses_fresh_extraction_and_validation():
    h = Harness(extracted={"patient_name": "Ahmed", "age": 55, "symptoms": "back pain",
                           "symptom_category": "back_spine", "symptom_duration": "3 months"})
    result = h.say("My name is Ahmed, I'm 55, back pain for 3 months")
    prompt = h.prompts[-1]
    assert "patient_name: Ahmed" in prompt            # extraction ran BEFORE the reply
    assert "MISSING INFORMATION" in prompt and "pain_location" in prompt
    assert "patient_name," not in prompt.split("MISSING INFORMATION")[1]
    assert result["missing_information"][0] == "country"
    assert result["recommended_department"].startswith("Neurosurgery")


def test_first_reply_introduces_selin_only_once():
    h = Harness()
    h.say("Hello")
    h.say("I have back pain")
    assert "FIRST REPLY" in h.prompts[0]
    assert "FIRST REPLY" not in h.prompts[1]


def test_emergency_skips_intake_and_llm_reply():
    h = Harness()
    result = h.say("I currently have loss of bladder control.")
    assert result["emergency_flag"] is True
    assert h.prompts == [] and h.extractor_calls == 0
    assert "112" in last_reply(result)
    assert h.notifications == ["emergency"]


def test_emergency_reply_matches_patient_language():
    ar = Harness().say("ما نقدرش نتنفس")
    tr = Harness().say("nefes alamiyorum")
    assert "الطوارئ" in last_reply(ar)
    assert "acil" in last_reply(tr)


def test_self_harm_gets_its_own_message():
    result = Harness().say("I want to kill myself.")
    assert "I'm really sorry you're feeling this way" in last_reply(result)


def test_emergency_is_sticky_and_notifies_once():
    h = Harness()
    h.say("I have severe chest pain")
    result = h.say("ok")
    assert result["emergency_flag"] is True
    assert "still concerned" in last_reply(result)
    assert h.prompts == [] and h.extractor_calls == 0
    assert h.notifications == ["emergency"]


def test_human_request_hands_over_without_llm():
    h = Harness()
    result = h.say("I want to talk to a real person")
    assert result["handover_reason"] == "patient_request"
    assert h.prompts == [] and h.extractor_calls == 1
    assert "summary" in last_reply(result).lower() or "ملخص" in last_reply(result)
    assert h.notifications == ["patient_request"]
    again = h.say("hello?")
    assert "noted" in last_reply(again) and h.notifications == ["patient_request"]


def test_emergency_beats_human_request():
    h = Harness()
    result = h.say("I want a human, I have chest pain right now")
    assert result["handover_reason"] == "emergency"


def test_urgent_review_continues_conversation_and_notifies_once():
    fake = lambda msgs: {"urgency": "urgent_review", "category": "urinary_kidney",
                         "symptom_is_current": True, "reason": "reduced urine output"}
    h = Harness(llm_assess=fake)
    result = h.say("my ankles are swollen and I urinate very little")
    assert result["emergency_flag"] is False
    assert "URGENT REVIEW" in h.prompts[-1]
    h.say("it started a week ago")
    assert h.notifications == ["urgent_review"]


def test_clarification_reaches_the_prompt_and_resets_next_turn():
    h = Harness()
    h.say("I had loss of bladder control two years ago.")
    assert "SAFETY CLARIFICATION NEEDED" in h.prompts[-1]
    h.say("It was after surgery, it resolved")
    assert "SAFETY CLARIFICATION NEEDED" not in h.prompts[-1]


def test_patient_correction_updates_profile():
    h = Harness(extracted={"age": 55})
    assert h.say("I'm 55")["age"] == 55
    h.extracted = {"age": 56}
    assert h.say("sorry, I'm 56")["age"] == 56


def test_extraction_failure_does_not_break_the_conversation():
    h = Harness(extractor_error=True)
    result = h.say("I have back pain")
    assert last_reply(result) == "Selin reply"


def test_every_key_the_graph_writes_is_declared_in_state():
    declared = set(PatientIntakeState.__annotations__)
    for text in ("I have back pain", "I have chest pain", "I want a human"):
        result = Harness(extracted={"age": 40}).say(text)
        assert set(result) <= declared, set(result) - declared


def test_human_request_extracts_latest_patient_facts_before_handover():
    h = Harness(extracted={"patient_name": "Ahmed", "age": 55, "symptoms": "back pain"})
    result = h.say("Connect me")
    assert result["patient_name"] == "Ahmed"
    assert result["age"] == 55
    assert result["symptoms"] == "back pain"
    assert h.extractor_calls == 1
    assert h.notifications == ["patient_request"]


def test_question_status_is_merged_into_graph_state():
    h = Harness(extracted={
        "patient_name": "Ahmed",
        "question_status": {
            "symptom_duration": "unknown",
            "previous_investigations": "unavailable",
        },
    })
    result = h.say("I don't know how long it has been, and I don't have the MRI report.")
    assert result["question_status"] == {
        "symptom_duration": "unknown",
        "previous_investigations": "unavailable",
    }


def test_patient_saying_im_safe_does_not_clear_emergency():
    h = Harness()
    h.say("I have severe chest pain")
    result = h.say("I'm safe now")
    assert result["emergency_flag"] is True
    assert result["emergency_clearance_status"] == "not_cleared"
    assert result["emergency_reassurance_received"] is True
    assert result["emergency_patient_reported_status"] == "unknown"
    assert "does not tell me" in last_reply(result)


def test_reported_symptom_resolution_does_not_clear_emergency():
    h = Harness()
    h.say("I have severe chest pain")
    result = h.say("The chest pain has stopped")
    assert result["emergency_flag"] is True
    assert result["emergency_patient_reported_status"] == "reported_resolved"
    assert result["emergency_clearance_status"] == "not_cleared"
    assert "does not prove" in last_reply(result)
    assert "urgent medical assessment" in last_reply(result)


def test_patient_reports_emergency_services_contacted():
    h = Harness()
    h.say("I have severe chest pain")
    result = h.say("I called an ambulance")
    assert result["emergency_flag"] is True
    assert result["emergency_care_contact_status"] == "contacted"
    assert "follow the emergency team's" in last_reply(result)
    assert "do not delay care" in last_reply(result)


def test_patient_reports_symptoms_are_ongoing():
    h = Harness()
    h.say("I have severe chest pain")
    result = h.say("I still have chest pain")
    assert result["emergency_flag"] is True
    assert result["emergency_patient_reported_status"] == "ongoing"
    assert "Call 112" in last_reply(result)


def test_only_clinician_clearance_can_release_emergency_route():
    from graph import route_after_safety

    assert route_after_safety({
        "emergency_flag": True,
        "emergency_clearance_status": "not_cleared",
        "handover_reason": "emergency",
    }) == "emergency"

    assert route_after_safety({
        "emergency_flag": True,
        "emergency_clearance_status": "cleared_by_clinician",
        "handover_reason": "emergency",
    }) == "handover"


def test_repeated_acknowledgements_do_not_repeat_the_same_long_followup():
    h = Harness()
    h.say("I have severe chest pain")
    h.say("ok")
    result = h.say("okay")
    assert result["emergency_flag"] is True
    assert result["emergency_followup_count"] == 2
    assert "keeping the warning active" in last_reply(result)
    assert "Have you contacted emergency services" not in last_reply(result)
