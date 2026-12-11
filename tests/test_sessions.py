from fastapi.testclient import TestClient

from app.main import app


client = TestClient(app)
client.post("/api/v1/auth/demo")


def test_health():
    response = client.get("/api/v1/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_create_and_get_session():
    created = client.post("/api/v1/sessions", json={
        "candidate_name": "  Ada Candidate  ",
        "target_role": "  Python Developer  ",
        "experience_level": "Fresher",
        "interview_focus": "Mixed",
    })
    assert created.status_code == 201
    session = created.json()
    assert session["candidate_name"] == "Ada Candidate"
    assert session["target_role"] == "Python Developer"

    fetched = client.get(f"/api/v1/sessions/{session['id']}")
    assert fetched.status_code == 200
    assert fetched.json()["status"] == "created"


def test_invalid_candidate_details():
    response = client.post("/api/v1/sessions", json={
        "candidate_name": "A",
        "target_role": "",
    })
    assert response.status_code == 422
