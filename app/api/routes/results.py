import json

from fastapi import APIRouter, Depends, HTTPException
from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.core.auth import AuthPrincipal, get_current_principal
from app.api.routes.sessions import get_session_or_404
from app.db.database import get_db
from app.models.answer import InterviewAnswer
from app.models.question import InterviewQuestion
from app.models.result import InterviewResult
from app.schemas.interview import AnswerRequest
from app.schemas.result import CategoryScore, InterviewResultResponse, QuestionFeedback
from app.services.interview_service import InterviewService
from app.services.llm_service import LLMService
from app.services.scoring_service import ScoringService

router = APIRouter(prefix="/sessions", tags=["results"])


@router.post("/{session_id}/messages")
def submit_answer(
    session_id: str,
    payload: AnswerRequest,
    db: Session = Depends(get_db),
    principal: AuthPrincipal = Depends(get_current_principal),
):
    session = get_session_or_404(db, session_id, principal.id)
    if session.status not in ("in_progress", "prepared"):
        raise HTTPException(status_code=409, detail={"code": "INVALID_SESSION_STATE", "message": "The interview is not in progress."})
    service = InterviewService(db)
    try:
        answer = service.save_answer(session, payload.question_id, payload.answer_text, payload.duration_seconds)
    except ValueError as exc:
        code = str(exc)
        raise HTTPException(status_code=409, detail={"code": code, "message": "An answer cannot be submitted in the current interview state."})
    question = db.query(InterviewQuestion).filter(InterviewQuestion.id == answer.question_id).first()
    follow_up = ""
    if payload.answer_text and len(payload.answer_text.strip()) > 20:
        try:
            follow_up = LLMService().next_message(question.question_text, payload.answer_text, session.target_role)
        except Exception:
            follow_up = ""
    answered_ids = {a.question_id for a in db.query(InterviewAnswer).filter(InterviewAnswer.session_id == session_id).all()}
    remaining = sorted(
        [q for q in db.query(InterviewQuestion).filter(InterviewQuestion.session_id == session_id).all() if q.id not in answered_ids],
        key=lambda q: q.sequence_number,
    )
    if remaining:
        next_question = remaining[0]
        return {
            "saved": True,
            "follow_up": follow_up or None,
            "completed": False,
            "next_question": {"id": next_question.id, "sequence_number": next_question.sequence_number,
                              "category": next_question.category, "difficulty": next_question.difficulty,
                              "question": next_question.question_text},
        }
    session.status = "completed"
    db.commit()
    return {"saved": True, "follow_up": follow_up or None, "completed": True, "next_question": None}


@router.post("/{session_id}/complete")
def complete_interview(
    session_id: str,
    db: Session = Depends(get_db),
    principal: AuthPrincipal = Depends(get_current_principal),
):
    session = get_session_or_404(db, session_id, principal.id)
    if session.status.lower() not in ("in_progress", "completed", "results_available"):
        raise HTTPException(status_code=409, detail={"code": "INVALID_SESSION_STATE", "message": "The interview cannot be completed in its current state."})
    session.status = "completed"
    db.commit()
    try:
        result = ScoringService(db).evaluate(session)
    except ValidationError as exc:
        issues = [
            f"{'.'.join(str(part) for part in error['loc'])}: {error['msg']}"
            for error in exc.errors(include_input=False)
        ]
        issue_summary = "; ".join(issues)[:300]
        raise HTTPException(status_code=502, detail={
            "code": "INVALID_EVALUATION_RESPONSE",
            "message": f"The AI scoring response is still invalid after retry ({issue_summary}). Your answers are saved.",
        })
    except ValueError as exc:
        if "did not assess any scoring categories" in str(exc):
            raise HTTPException(status_code=502, detail={
                "code": "NO_EVALUATED_CATEGORIES",
                "message": "The AI response did not include scores for recognized interview categories. Your answers are saved; retry is available.",
            })
        raise HTTPException(status_code=502, detail={
            "code": "SCORING_FAILED",
            "message": "Evaluation failed, but your answers are saved. Please try again.",
        })
    except Exception as exc:
        provider_status = getattr(exc, "status_code", None)
        if provider_status in (401, 403):
            message = "Groq rejected the API key or model access. Check GROQ_API_KEY and GROQ_MODEL."
        elif provider_status == 404:
            message = "The configured Groq model is unavailable to this account. Check GROQ_MODEL."
        elif provider_status == 429:
            message = "Groq is rate-limiting requests. Wait briefly, then retry; your answers are saved."
        else:
            message = f"Evaluation failed ({type(exc).__name__}). Your answers are saved; please retry."
        raise HTTPException(status_code=502, detail={"code": "SCORING_FAILED", "message": message})
    return {"session_id": session_id, "status": "results_available", "result_id": result.id}


@router.get("/{session_id}/results", response_model=InterviewResultResponse)
def get_results(
    session_id: str,
    db: Session = Depends(get_db),
    principal: AuthPrincipal = Depends(get_current_principal),
):
    session = get_session_or_404(db, session_id, principal.id)
    result = db.query(InterviewResult).filter(InterviewResult.session_id == session_id).first()
    if not result:
        raise HTTPException(status_code=409, detail={"code": "RESULTS_NOT_AVAILABLE", "message": "Complete the interview before requesting results."})
    category_scores = json.loads(result.category_scores_json)
    feedback = json.loads(result.question_feedback_json)
    return {
        "overall_score": result.overall_score,
        "category_scores": {
            name: CategoryScore(**value) for name, value in category_scores.items()
        },
        "strengths": json.loads(result.strengths_json),
        "improvements": json.loads(result.improvements_json),
        "question_feedback": [QuestionFeedback(**item) for item in feedback],
        "recommendations": json.loads(result.recommendations_json),
        "practice_note": "This score is approximate practice feedback, not a hiring decision or validated psychometric measurement.",
    }
