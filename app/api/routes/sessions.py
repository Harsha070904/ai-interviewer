from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.core.auth import AuthPrincipal, get_current_principal
from app.db.database import get_db
from app.models.session import InterviewSession
from app.schemas.session import SessionCreate, SessionResponse

router = APIRouter(prefix="/sessions", tags=["sessions"])


def get_session_or_404(db: Session, session_id: str, owner_id: str) -> InterviewSession:
    session = db.query(InterviewSession).filter(
        InterviewSession.id == session_id,
        InterviewSession.owner_id == owner_id,
    ).first()
    if not session:
        raise HTTPException(status_code=404, detail={"code": "SESSION_NOT_FOUND", "message": "Interview session was not found."})
    return session


@router.post("", response_model=SessionResponse, status_code=201)
def create_session(
    payload: SessionCreate,
    db: Session = Depends(get_db),
    principal: AuthPrincipal = Depends(get_current_principal),
):
    name = payload.candidate_name.strip()
    role = payload.target_role.strip()
    if not 2 <= len(name) <= 80:
        raise HTTPException(status_code=422, detail={"code": "INVALID_CANDIDATE_NAME", "message": "Candidate name must be 2-80 characters."})
    if not 2 <= len(role) <= 120:
        raise HTTPException(status_code=422, detail={"code": "INVALID_TARGET_ROLE", "message": "Target role must be 2-120 characters."})
    session = InterviewSession(
        owner_id=principal.id,
        candidate_name=name,
        target_role=role,
        experience_level=payload.experience_level or "Fresher",
        interview_focus=payload.interview_focus or "Mixed",
        status="created",
    )
    db.add(session)
    db.commit()
    db.refresh(session)
    return session


@router.get("/{session_id}", response_model=SessionResponse)
def get_session(
    session_id: str,
    db: Session = Depends(get_db),
    principal: AuthPrincipal = Depends(get_current_principal),
):
    return get_session_or_404(db, session_id, principal.id)


@router.delete("/{session_id}")
def delete_session(
    session_id: str,
    db: Session = Depends(get_db),
    principal: AuthPrincipal = Depends(get_current_principal),
):
    session = get_session_or_404(db, session_id, principal.id)
    from app.models.answer import InterviewAnswer
    from app.models.managed_video import ManagedVideoSession
    from app.models.question import InterviewQuestion
    from app.models.resume import Resume
    from app.models.result import InterviewResult
    from app.services.managed_agent_service import ManagedAgentService
    provider_cleanup_warning = None
    video_session = db.query(ManagedVideoSession).filter(
        ManagedVideoSession.session_id == session_id
    ).first()
    if video_session and video_session.status != "closed":
        try:
            ManagedAgentService().close_video_session(video_session.agent_id, video_session.external_api_id)
        except HTTPException as error:
            detail = error.detail
            provider_cleanup_warning = (
                detail.get("message", "The provider resources could not be removed.")
                if isinstance(detail, dict)
                else str(detail)
            )
    db.query(ManagedVideoSession).filter(
        ManagedVideoSession.session_id == session_id
    ).delete()
    resume = db.query(Resume).filter(Resume.session_id == session_id).first()
    if resume:
        from pathlib import Path
        from app.core.config import get_settings
        old = Path(get_settings().storage_dir) / resume.storage_key
        if old.exists():
            old.unlink()
    db.query(InterviewResult).filter(InterviewResult.session_id == session_id).delete()
    db.query(InterviewAnswer).filter(InterviewAnswer.session_id == session_id).delete()
    db.query(InterviewQuestion).filter(InterviewQuestion.session_id == session_id).delete()
    db.query(Resume).filter(Resume.session_id == session_id).delete()
    db.delete(session)
    db.commit()
    return {"deleted": True, "provider_cleanup_warning": provider_cleanup_warning}
