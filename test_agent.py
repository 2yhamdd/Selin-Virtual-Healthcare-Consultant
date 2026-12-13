
from langchain_core.messages import HumanMessage
from graph import agent


config = {
    "configurable": {
        "thread_id": "ahmed-validation-test-v2"
    }
}


def test_agent():

    # FIRST INTERACTION
    response1 = agent.invoke(
        {
            "messages": [
                HumanMessage(
                    content=(
                        "My name is Ahmed. I am 55 years old. "
                        "I have been experiencing back pain "
                        "for three months."
                    )
                )
            ]
        },
        config=config
    )

    print("\n--- FIRST AI RESPONSE ---")
    print(response1["messages"][-1].content)

    print("\n--- INITIAL PATIENT PROFILE ---")
    print("Name:", response1.get("patient_name"))
    print("Age:", response1.get("age"))
    print("Symptoms:", response1.get("symptoms"))
    print("Missing:", response1.get("missing_information"))

    # SECOND INTERACTION
    response2 = agent.invoke(
        {
            "messages": [
                HumanMessage(
                    content=(
                        "The pain is in my lower back. "
                        "It is moderate, and I sometimes "
                        "experience tingling in my legs."
                    )
                )
            ]
        },
        config=config
    )

    print("\n--- SECOND AI RESPONSE ---")
    print(response2["messages"][-1].content)

    print("\n--- UPDATED PATIENT PROFILE ---")
    print("Name:", response2.get("patient_name"))
    print("Age:", response2.get("age"))
    print("Symptoms:", response2.get("symptoms"))
    print("Pain location:", response2.get("pain_location"))
    print("Pain severity:", response2.get("pain_severity"))
    print("Associated symptoms:", response2.get("associated_symptoms"))

    print("\n--- UPDATED VALIDATION ---")
    print("Missing:", response2.get("missing_information"))
    print("Complete:", response2.get("intake_complete"))


if __name__ == "__main__":
    test_agent()
