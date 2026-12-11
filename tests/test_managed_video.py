import json
from types import SimpleNamespace

from fastapi import HTTPException
from fastapi.testclient import TestClient

from app.db.database import SessionLocal
from app.main import app
from app.models.answer import InterviewAnswer
from app.models.managed_video import ManagedVideoSession
from app.models.question import InterviewQuestion
from app.services.managed_agent_service import ManagedAgentService


client = TestClient(app)
client.post("/api/v1/auth/demo")


def create_prepared_session():
    response = client.post("/api/v1/sessions", json={
        "candidate_name": "Margaret",
        "target_role": "Product Designer",
    })
    session_id = response.json()["id"]
    question_ids = [f"{session_id}-question-{number}" for number in (1, 2)]
    db = SessionLocal()
    try:
        db.add_all([
            InterviewQuestion(
                id=question_ids[0],
                session_id=session_id,
                sequence_number=1,
                category="role_knowledge",
                difficulty="medium",
                question_text="How do you approach user research?",
                evaluation_points_json="[]",
            ),
            InterviewQuestion(
                id=question_ids[1],
                session_id=session_id,
                sequence_number=2,
                category="role_knowledge",
                difficulty="medium",
                question_text="How do you validate a design?",
                evaluation_points_json="[]",
            ),
        ])
        db.commit()
    finally:
        db.close()
    return session_id, question_ids


def test_video_session_creates_managed_agent_with_groq_without_exposing_credentials(monkeypatch):
    session_id, question_ids = create_prepared_session()
    requests = []

    class FakeResponse:
        def __init__(self, status_code, body=None):
            self.status_code = status_code
            self._body = body
            self.is_error = status_code >= 400

        def json(self):
            return self._body

    class FakeClient:
        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc_value, traceback):
            return False

        def request(self, method, url, **kwargs):
            requests.append((method, url, kwargs))
            if url.endswith("/v1/external-apis"):
                return FakeResponse(201, {"id": "external-config-id"})
            if url.endswith("/v1/agents"):
                return FakeResponse(201, {"id": "managed-agent-id"})
            raise AssertionError(f"Unexpected provider request: {method} {url}")

    monkeypatch.setattr("app.services.managed_agent_service.httpx.Client", lambda **kwargs: FakeClient())
    monkeypatch.setattr("app.services.managed_agent_service.get_settings", lambda: SimpleNamespace(
        beyond_presence_api_key="bey-test-key",
        beyond_presence_api_url="",
        beyond_presence_avatar_id="",
        groq_api_key="groq-test-key",
        groq_model="openai/gpt-oss-120b",
    ))

    response = client.post(f"/api/v1/sessions/{session_id}/video-session")

    assert response.status_code == 200
    assert response.json()["iframe_url"] == "https://bey.chat/managed-agent-id"
    assert "bey-test-key" not in response.text
    assert "groq-test-key" not in response.text
    external_payload = requests[0][2]["json"]
    assert external_payload["type"] == "openai_compatible_llm"
    assert external_payload["url"] == "https://api.groq.com/openai/v1"
    assert external_payload["api_key"] == "groq-test-key"
    agent_payload = requests[1][2]["json"]
    assert agent_payload["avatar_id"] == "694c83e2-8895-4a98-bd16-56332ca3f449"
    assert agent_payload["llm"] == {
        "type": "openai_compatible",
        "api_id": "external-config-id",
        "model": "openai/gpt-oss-120b",
        "temperature": 0.2,
    }
    assert agent_payload["greeting"] == "How do you approach user research?"

    db = SessionLocal()
    try:
        managed = db.query(ManagedVideoSession).filter(
            ManagedVideoSession.session_id == session_id
        ).one()
        assert managed.agent_id == "managed-agent-id"
        assert managed.external_api_id == "external-config-id"
        assert json.loads(managed.question_ids_json) == question_ids
    finally:
        db.close()
        monkeypatch.setattr(ManagedAgentService, "close_video_session", lambda self, agent_id, external_api_id: None)
        client.delete(f"/api/v1/sessions/{session_id}")


def test_video_finish_saves_candidate_transcript_in_question_order_once(monkeypatch):
    session_id, question_ids = create_prepared_session()
    db = SessionLocal()
    try:
        db.add(ManagedVideoSession(
            session_id=session_id,
            agent_id="managed-agent-id",
            external_api_id="external-config-id",
            question_ids_json=json.dumps(question_ids),
        ))
        db.commit()
    finally:
        db.close()

    monkeypatch.setattr(ManagedAgentService, "find_conversation", lambda self, agent_id: {
        "id": "conversation-id",
        "agent_id": agent_id,
        "status": {"type": "completed"},
    })
    monkeypatch.setattr(ManagedAgentService, "get_conversation_messages", lambda self, conversation_id: [
        {"sender": "ai", "message": "How do you approach user research?"},
        {"sender": "user", "message": "I interview representative users."},
        {"sender": "ai", "message": "How do you validate a design?"},
        {"sender": "user", "message": "I test prototypes with users."},
    ])
    monkeypatch.setattr(ManagedAgentService, "close_video_session", lambda self, agent_id, external_api_id: None)

    response = client.post(f"/api/v1/sessions/{session_id}/video-finish")

    assert response.status_code == 200
    assert response.json()["synced"] is True
    assert response.json()["answered"] == 2

    def unexpected_conversation_lookup(self, agent_id):
        raise AssertionError("A saved transcript should not be fetched again.")

    monkeypatch.setattr(ManagedAgentService, "find_conversation", unexpected_conversation_lookup)
    retried = client.post(f"/api/v1/sessions/{session_id}/video-finish")
    assert retried.status_code == 200
    assert retried.json()["synced"] is True
    assert retried.json()["answered"] == 2
    db = SessionLocal()
    try:
        answers = db.query(InterviewAnswer).filter(
            InterviewAnswer.session_id == session_id
        ).all()
        assert {answer.question_id: answer.answer_text for answer in answers} == {
            question_ids[0]: "I interview representative users.",
            question_ids[1]: "I test prototypes with users.",
        }
        managed = db.query(ManagedVideoSession).filter(
            ManagedVideoSession.session_id == session_id
        ).one()
        assert managed.status == "closed"
        assert managed.conversation_id == "conversation-id"
    finally:
        db.close()
        client.delete(f"/api/v1/sessions/{session_id}")


def test_video_finish_waits_for_call_to_end_before_syncing(monkeypatch):
    session_id, question_ids = create_prepared_session()
    db = SessionLocal()
    try:
        db.add(ManagedVideoSession(
            session_id=session_id,
            agent_id="managed-agent-id",
            external_api_id="external-config-id",
            question_ids_json=json.dumps(question_ids),
        ))
        db.commit()
    finally:
        db.close()

    monkeypatch.setattr(ManagedAgentService, "find_conversation", lambda self, agent_id: {
        "id": "conversation-id",
        "agent_id": agent_id,
        "status": {"type": "ongoing"},
    })

    response = client.post(f"/api/v1/sessions/{session_id}/video-finish")

    assert response.status_code == 200
    assert response.json()["synced"] is False
    assert "End the call" in response.json()["message"]
    assert response.json()["answered"] == 0
    db = SessionLocal()
    try:
        assert db.query(InterviewAnswer).filter(
            InterviewAnswer.session_id == session_id
        ).count() == 0
    finally:
        db.close()
        monkeypatch.setattr(ManagedAgentService, "close_video_session", lambda self, agent_id, external_api_id: None)
        client.delete(f"/api/v1/sessions/{session_id}")


def test_video_session_reports_missing_provider_credentials(monkeypatch):
    session_id, _ = create_prepared_session()
    monkeypatch.setattr("app.services.managed_agent_service.get_settings", lambda: SimpleNamespace(
        beyond_presence_api_key="",
        beyond_presence_api_url="",
        beyond_presence_avatar_id="",
        groq_api_key="",
        groq_model="openai/gpt-oss-120b",
    ))

    response = client.post(f"/api/v1/sessions/{session_id}/video-session")

    assert response.status_code == 503
    assert response.json()["error"]["code"] == "VIDEO_CONFIGURATION_MISSING"
    assert "BEYOND_PRESENCE_API_KEY" in response.json()["error"]["message"]
    assert "GROQ_API_KEY" in response.json()["error"]["message"]
    client.delete(f"/api/v1/sessions/{session_id}")


def test_delete_session_removes_local_data_even_if_provider_cleanup_fails(monkeypatch):
    session_id, question_ids = create_prepared_session()
    db = SessionLocal()
    try:
        db.add(ManagedVideoSession(
            session_id=session_id,
            agent_id="managed-agent-id",
            external_api_id="external-config-id",
            question_ids_json=json.dumps(question_ids),
        ))
        db.commit()
    finally:
        db.close()

    def provider_unavailable(self, agent_id, external_api_id):
        raise HTTPException(
            status_code=502,
            detail={"code": "VIDEO_PROVIDER_UNAVAILABLE", "message": "Beyond Presence is unavailable."},
        )

    monkeypatch.setattr(ManagedAgentService, "close_video_session", provider_unavailable)

    response = client.delete(f"/api/v1/sessions/{session_id}")

    assert response.status_code == 200
    assert response.json() == {
        "deleted": True,
        "provider_cleanup_warning": "Beyond Presence is unavailable.",
    }
    assert client.get(f"/api/v1/sessions/{session_id}").status_code == 404
