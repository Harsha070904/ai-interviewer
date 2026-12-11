import io

from fastapi.testclient import TestClient

from app.main import app
from app.services.pdf_service import PDFValidationError, clean_pdf_text


client = TestClient(app)
client.post("/api/v1/auth/demo")


def test_clean_pdf_text():
    assert clean_pdf_text("Ada   Lovelace\n\nPython") == "Ada Lovelace Python"


def test_rejects_non_pdf_upload():
    created = client.post("/api/v1/sessions", json={
        "candidate_name": "Ada",
        "target_role": "Python Developer",
    })
    session_id = created.json()["id"]
    response = client.post(
        f"/api/v1/sessions/{session_id}/resume",
        files={"file": ("resume.txt", b"not a pdf", "text/plain")},
    )
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "INVALID_PDF"
