from types import SimpleNamespace

from fastapi.testclient import TestClient

from app.db.database import SessionLocal
from app.main import app
from app.models.answer import InterviewAnswer
from app.models.question import InterviewQuestion
from app.models.session import InterviewSession
from app.services.scoring_service import ScoringService


client = TestClient(app)
client.post("/api/v1/auth/demo")


def test_mode_requires_valid_value():
    created = client.post("/api/v1/sessions", json={
        "candidate_name": "Grace",
        "target_role": "Software Engineer",
    })
    session_id = created.json()["id"]
    response = client.post(
        f"/api/v1/sessions/{session_id}/mode",
        json={"mode": "audio"},
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "INVALID_MODE"


def test_cannot_start_unprepared_session():
    created = client.post("/api/v1/sessions", json={
        "candidate_name": "Linus",
        "target_role": "Systems Engineer",
    })
    session_id = created.json()["id"]
    response = client.post(
        f"/api/v1/sessions/{session_id}/mode",
        json={"mode": "text"},
    )
    assert response.status_code == 200
    started = client.post(f"/api/v1/sessions/{session_id}/start")
    assert started.status_code == 409


def test_complete_accepts_already_available_results(monkeypatch):
    created = client.post("/api/v1/sessions", json={
        "candidate_name": "Katherine",
        "target_role": "Data Analyst",
    })
    session_id = created.json()["id"]

    db = SessionLocal()
    try:
        interview_session = db.query(InterviewSession).filter(InterviewSession.id == session_id).first()
        interview_session.status = "RESULTS_AVAILABLE"
        db.commit()
    finally:
        db.close()

    monkeypatch.setattr(ScoringService, "evaluate", lambda self, session: SimpleNamespace(id="existing-result"))
    response = client.post(f"/api/v1/sessions/{session_id}/complete")

    assert response.status_code == 200
    assert response.json()["status"] == "results_available"
    client.delete(f"/api/v1/sessions/{session_id}")


def test_video_progress_counts_saved_answers():
    created = client.post("/api/v1/sessions", json={
        "candidate_name": "Margaret",
        "target_role": "Product Designer",
    })
    session_id = created.json()["id"]
    db = SessionLocal()
    try:
        db.add_all([
            InterviewQuestion(
                id=f"{session_id}-progress-question-1",
                session_id=session_id,
                sequence_number=1,
                category="role_knowledge",
                difficulty="medium",
                question_text="What is your design process?",
                evaluation_points_json="[]",
            ),
            InterviewQuestion(
                id=f"{session_id}-progress-question-2",
                session_id=session_id,
                sequence_number=2,
                category="role_knowledge",
                difficulty="medium",
                question_text="How do you validate a design?",
                evaluation_points_json="[]",
            ),
        ])
        db.add(InterviewAnswer(
            id=f"{session_id}-progress-answer-1",
            question_id=f"{session_id}-progress-question-1",
            session_id=session_id,
            answer_text="I start by understanding the user problem.",
        ))
        db.commit()
    finally:
        db.close()

    response = client.get(f"/api/v1/sessions/{session_id}/video-progress")

    assert response.status_code == 200
    assert response.json() == {"answered": 1, "total": 2, "completed": False}
    client.delete(f"/api/v1/sessions/{session_id}")


def test_text_fallback_starts_at_first_unanswered_video_question():
    created = client.post("/api/v1/sessions", json={
        "candidate_name": "Margaret",
        "target_role": "Product Designer",
    })
    session_id = created.json()["id"]
    db = SessionLocal()
    try:
        db.add_all([
            InterviewQuestion(
                id=f"{session_id}-fallback-question-1",
                session_id=session_id,
                sequence_number=1,
                category="role_knowledge",
                difficulty="medium",
                question_text="What is your design process?",
                evaluation_points_json="[]",
            ),
            InterviewQuestion(
                id=f"{session_id}-fallback-question-2",
                session_id=session_id,
                sequence_number=2,
                category="role_knowledge",
                difficulty="medium",
                question_text="How do you validate a design?",
                evaluation_points_json="[]",
            ),
        ])
        db.add(InterviewAnswer(
            id=f"{session_id}-fallback-answer-1",
            question_id=f"{session_id}-fallback-question-1",
            session_id=session_id,
            answer_text="I start by understanding the user problem.",
        ))
        db.commit()
    finally:
        db.close()
    client.post(f"/api/v1/sessions/{session_id}/mode", json={"mode": "text"})

    response = client.post(f"/api/v1/sessions/{session_id}/start")

    assert response.status_code == 200
    assert response.json()["id"] == f"{session_id}-fallback-question-2"
    client.delete(f"/api/v1/sessions/{session_id}")
