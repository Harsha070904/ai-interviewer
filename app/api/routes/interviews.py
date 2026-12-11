from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.core.auth import AuthPrincipal, get_current_principal
from app.api.routes.sessions import get_session_or_404
from app.db.database import get_db
from app.models.answer import InterviewAnswer
from app.models.question import InterviewQuestion
from app.models.resume import Resume
from app.schemas.interview import AnswerRequest, ModeRequest, QuestionResponse
from app.services.interview_service import InterviewService
from app.services.resume_service import ResumeService

router = APIRouter(prefix="/sessions", tags=["interviews"])


def state_error(code: str, message: str, status_code: int = 409):
    raise HTTPException(status_code=status_code, detail={"code": code, "message": message})


@router.post("/{session_id}/prepare")
def prepare_interview(
    session_id: str,
    db: Session = Depends(get_db),
    principal: AuthPrincipal = Depends(get_current_principal),
):
    session = get_session_or_404(db, session_id, principal.id)
    resume = db.query(Resume).filter(Resume.session_id == session_id).first()
    if not resume:
        if not principal.is_demo:
            state_error("RESUME_REQUIRED", "Upload a resume before preparing the interview.")
        analysis = {
            "professional_summary": "",
            "skills": [],
            "education": [],
            "experience": [],
            "projects": [],
            "unclear_items": [],
        }
    else:
        try:
            analysis = ResumeService(db).analyse_resume(resume, session.target_role, session.experience_level)
        except Exception as exc:
            raise HTTPException(status_code=502, detail={"code": "PROVIDER_ERROR", "message": f"Interview preparation failed: {str(exc)}"})
    try:
        questions = InterviewService(db).prepare(session, analysis)
    except Exception as exc:
        raise HTTPException(status_code=502, detail={"code": "PROVIDER_ERROR", "message": f"Interview preparation failed: {str(exc)}"})
    session.status = "prepared" if session.status != "in_progress" else "in_progress"
    db.commit()
    return {
        "analysis": analysis,
        "interview_title": f"{session.target_role} Practice Interview",
        "questions": [{"id": q.id, "sequence_number": q.sequence_number, "category": q.category,
                       "difficulty": q.difficulty, "question": q.question_text} for q in sorted(questions, key=lambda x: x.sequence_number)],
    }


@router.post("/{session_id}/mode")
def set_mode(
    session_id: str,
    payload: ModeRequest,
    db: Session = Depends(get_db),
    principal: AuthPrincipal = Depends(get_current_principal),
):
    session = get_session_or_404(db, session_id, principal.id)
    mode = payload.mode.strip().lower()
    if mode not in ("text", "video"):
        state_error("INVALID_MODE", "Mode must be text or video.", 422)
    session.mode = mode
    db.commit()
    return {"session_id": session_id, "mode": mode}


@router.post("/{session_id}/start", response_model=QuestionResponse)
def start_interview(
    session_id: str,
    db: Session = Depends(get_db),
    principal: AuthPrincipal = Depends(get_current_principal),
):
    session = get_session_or_404(db, session_id, principal.id)
    if not session.mode:
        state_error("MODE_REQUIRED", "Choose text or video mode before starting.")
    questions = sorted(db.query(InterviewQuestion).filter(InterviewQuestion.session_id == session_id).all(), key=lambda q: q.sequence_number)
    if not questions:
        state_error("NOT_PREPARED", "Prepare the interview before starting.")
    answered_ids = {
        answer.question_id
        for answer in db.query(InterviewAnswer).filter(InterviewAnswer.session_id == session_id).all()
    }
    first = next((question for question in questions if question.id not in answered_ids), None)
    if first is None:
        state_error("INTERVIEW_COMPLETE", "All interview questions have already been answered.")
    session.status = "in_progress"
    db.commit()
    return {"id": first.id, "sequence_number": first.sequence_number, "category": first.category,
            "difficulty": first.difficulty, "question": first.question_text}
