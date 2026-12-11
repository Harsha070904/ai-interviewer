import uuid

from fastapi.testclient import TestClient

from app.db.database import SessionLocal
from app.main import app
from app.models.user import UserAccount


def test_signup_login_logout_and_interview_ownership():
    email = f"{uuid.uuid4().hex}@example.com"
    password = "correct horse battery"
    owner = TestClient(app)

    unauthenticated = owner.post("/api/v1/sessions", json={
        "candidate_name": "Ada",
        "target_role": "Engineer",
    })
    assert unauthenticated.status_code == 401

    created = owner.post("/api/v1/auth/signup", json={
        "full_name": " Ada Lovelace ",
        "email": email.upper(),
        "password": password,
    })
    assert created.status_code == 201
    assert created.json()["user"]["email"] == email
    assert "httponly" in created.headers["set-cookie"].lower()

    db = SessionLocal()
    try:
        account = db.query(UserAccount).filter(UserAccount.email == email).first()
        assert account is not None
        assert account.password_hash != password
        assert account.password_hash.startswith("pbkdf2_sha256$")
    finally:
        db.close()

    interview = owner.post("/api/v1/sessions", json={
        "candidate_name": "Ada",
        "target_role": "Engineer",
    })
    assert interview.status_code == 201
    session_id = interview.json()["id"]

    other = TestClient(app)
    other_email = f"{uuid.uuid4().hex}@example.com"
    assert other.post("/api/v1/auth/signup", json={
        "full_name": "Grace Hopper",
        "email": other_email,
        "password": password,
    }).status_code == 201
    assert other.get(f"/api/v1/sessions/{session_id}").status_code == 404

    owner.post("/api/v1/auth/logout")
    assert owner.get("/api/v1/auth/me").json()["authenticated"] is False
    assert owner.get(f"/api/v1/sessions/{session_id}").status_code == 401

    wrong_password = owner.post("/api/v1/auth/login", json={
        "email": email,
        "password": "incorrect horse battery",
    })
    assert wrong_password.status_code == 401
    correct_password = owner.post("/api/v1/auth/login", json={
        "email": email,
        "password": password,
    })
    assert correct_password.status_code == 200
    assert owner.get(f"/api/v1/sessions/{session_id}").status_code == 200


def test_demo_creates_an_isolated_authenticated_session():
    demo = TestClient(app)
    demo_response = demo.post("/api/v1/auth/demo")
    assert demo_response.status_code == 200
    assert demo_response.json()["demo"] is True

    created = demo.post("/api/v1/sessions", json={
        "candidate_name": "Demo Candidate",
        "target_role": "Product Designer",
    })
    assert created.status_code == 201

    another_demo = TestClient(app)
    another_demo.post("/api/v1/auth/demo")
    assert another_demo.get(f"/api/v1/sessions/{created.json()['id']}").status_code == 404


def test_demo_can_prepare_and_start_without_a_resume():
    demo = TestClient(app)
    demo.post("/api/v1/auth/demo")

    created = demo.post("/api/v1/sessions", json={
        "candidate_name": "Demo Candidate",
        "target_role": "Python Developer",
        "experience_level": "Fresher",
        "interview_focus": "Mixed",
    })
    assert created.status_code == 201
    session_id = created.json()["id"]

    prepared = demo.post(f"/api/v1/sessions/{session_id}/prepare")
    assert prepared.status_code == 200
    assert prepared.json()["questions"]

    mode = demo.post(
        f"/api/v1/sessions/{session_id}/mode",
        json={"mode": "text"},
    )
    assert mode.status_code == 200

    started = demo.post(f"/api/v1/sessions/{session_id}/start")
    assert started.status_code == 200
