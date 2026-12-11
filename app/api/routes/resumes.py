from fastapi import APIRouter, Depends, HTTPException, UploadFile, File
from sqlalchemy.orm import Session

from app.core.auth import AuthPrincipal, get_current_principal
from app.api.routes.sessions import get_session_or_404
from app.core.config import get_settings
from app.db.database import get_db
from app.models.resume import Resume
from app.schemas.resume import ResumeAnalysis
from app.services.pdf_service import PDFValidationError, extract_pdf_text
from app.services.resume_service import ResumeService

router = APIRouter(prefix="/sessions", tags=["resumes"])


@router.post("/{session_id}/resume")
async def upload_resume(
    session_id: str,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    principal: AuthPrincipal = Depends(get_current_principal),
):
    session = get_session_or_404(db, session_id, principal.id)
    try:
        text, original = await extract_pdf_text(file, get_settings().max_resume_size_mb)
    except PDFValidationError as exc:
        raise HTTPException(status_code=400, detail={"code": "INVALID_PDF", "message": str(exc)})
    resume = ResumeService(db).store_resume(session_id, file.filename or "resume.pdf", text, original)
    session.status = "resume_uploaded"
    db.commit()
    return {
        "session_id": session_id,
        "original_filename": resume.original_filename,
        "extracted_characters": len(text),
        "status": session.status,
    }


@router.get("/{session_id}/resume-analysis", response_model=ResumeAnalysis)
def get_resume_analysis(
    session_id: str,
    db: Session = Depends(get_db),
    principal: AuthPrincipal = Depends(get_current_principal),
):
    session = get_session_or_404(db, session_id, principal.id)
    resume = db.query(Resume).filter(Resume.session_id == session_id).first()
    if not resume:
        raise HTTPException(status_code=409, detail={"code": "RESUME_REQUIRED", "message": "Upload a resume before requesting analysis."})
    if not resume.analysis_json:
        raise HTTPException(status_code=409, detail={"code": "NOT_ANALYSED", "message": "Prepare the resume analysis first."})
    import json
    return json.loads(resume.analysis_json)
