from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage

from api.config import APISettings
from main import create_app


class FakeGraph:
    def __init__(self):
        self.calls = []

    def invoke(self, state, config=None):
        self.calls.append(state)
        message = state["messages"][-1]
        return {
            **state,
            "messages": [*state["messages"], AIMessage(content=f"Test reply to: {message.content}")],
            "language": "en",
            "urgency_level": "routine",
        }


def make_client(tmp_path):
    from coordination.config import CoordinationSettings

    settings = APISettings(
        secret_key="test-secret-key-with-at-least-thirty-two-bytes",
        session_ttl_seconds=3600,
        cors_origins=("http://localhost:5173",),
    )
    graph = FakeGraph()
    app = create_app(
        graph_override=graph,
        api_settings=settings,
        coordination_settings=CoordinationSettings(
            database_path=str(tmp_path / "api-test.sqlite3")
        ),
    )
    return TestClient(app), graph


def test_health_and_readiness(tmp_path):
    client, _ = make_client(tmp_path)
    with client:
        assert client.get("/health/live").status_code == 200
        assert client.get("/health/ready").json()["status"] == "ok"


def test_chat_requires_session_token(tmp_path):
    client, _ = make_client(tmp_path)
    with client:
        response = client.post("/api/v1/chat", json={"message": "Hello"})
        assert response.status_code == 401


def test_session_chat_persists_history_and_isolates_sessions(tmp_path):
    client, graph = make_client(tmp_path)
    with client:
        first = client.post("/api/v1/sessions")
        second = client.post("/api/v1/sessions")
        assert first.status_code == 201
        assert second.status_code == 201
        token_a = first.json()["access_token"]
        token_b = second.json()["access_token"]
        headers_a = {"Authorization": f"Bearer {token_a}"}
        headers_b = {"Authorization": f"Bearer {token_b}"}

        a1 = client.post(
            "/api/v1/chat", headers=headers_a,
            json={"message": "I need help", "message_id": "m-1"},
        )
        a2 = client.post(
            "/api/v1/chat", headers=headers_a,
            json={"message": "I have back pain", "message_id": "m-2"},
        )
        b1 = client.post(
            "/api/v1/chat", headers=headers_b,
            json={"message": "Hello", "message_id": "m-1"},
        )
        assert a1.status_code == a2.status_code == b1.status_code == 200
        assert a1.json()["reply"] == "Test reply to: I need help"
        assert a2.json()["reply"] == "Test reply to: I have back pain"
        assert a1.json()["session_id"] == a2.json()["session_id"]
        assert a1.json()["session_id"] != b1.json()["session_id"]
        assert len(graph.calls) == 3
        # The second turn for session A receives the first turn's saved history.
        prior_messages = graph.calls[1]["messages"]
        assert [item.content for item in prior_messages] == [
            "I need help", "Test reply to: I need help", "I have back pain"
        ]

        repository = client.app.state.repository
        import jwt
        claims_a = jwt.decode(token_a, options={"verify_signature": False})
        claims_b = jwt.decode(token_b, options={"verify_signature": False})
        conversation_a = repository.get_conversation_by_external_thread("web", claims_a["thread_id"])
        conversation_b = repository.get_conversation_by_external_thread("web", claims_b["thread_id"])
        assert conversation_a and conversation_b
        assert conversation_a["patient_id"] != conversation_b["patient_id"]


def test_replayed_message_id_does_not_generate_second_reply(tmp_path):
    client, graph = make_client(tmp_path)
    with client:
        token = client.post("/api/v1/sessions").json()["access_token"]
        headers = {"Authorization": f"Bearer {token}"}
        first = client.post(
            "/api/v1/chat", headers=headers,
            json={"message": "Hello", "message_id": "same-message"},
        )
        duplicate = client.post(
            "/api/v1/chat", headers=headers,
            json={"message": "Hello", "message_id": "same-message"},
        )
        assert first.status_code == duplicate.status_code == 200
        assert duplicate.json()["duplicate"] is True
        assert len(graph.calls) == 1


def test_blank_or_oversized_messages_are_rejected(tmp_path):
    client, _ = make_client(tmp_path)
    with client:
        token = client.post("/api/v1/sessions").json()["access_token"]
        headers = {"Authorization": f"Bearer {token}"}
        assert client.post(
            "/api/v1/chat", headers=headers, json={"message": "   "}
        ).status_code == 422
        assert client.post(
            "/api/v1/chat", headers=headers, json={"message": "x" * 8001}
        ).status_code == 422
