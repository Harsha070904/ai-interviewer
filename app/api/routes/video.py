import json
import uuid

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.auth import AuthPrincipal, get_current_principal
from app.api.routes.sessions import get_session_or_404
from app.db.database import get_db
from app.models.answer import InterviewAnswer
from app.models.managed_video import ManagedVideoSession
from app.models.question import InterviewQuestion
from app.services.managed_agent_service import ManagedAgentService

router = APIRouter(prefix="/sessions", tags=["video"])


@router.post("/{session_id}/video-session")
def create_video_session(
    session_id: str,
    db: Session = Depends(get_db),
    principal: AuthPrincipal = Depends(get_current_principal),
):
    session = get_session_or_404(db, session_id, principal.id)
    questions = sorted(
        db.query(InterviewQuestion).filter(InterviewQuestion.session_id == session_id).all(),
        key=lambda question: question.sequence_number,
    )
    if not questions:
        raise HTTPException(status_code=409, detail={
            "code": "NOT_PREPARED",
            "message": "Prepare the interview before starting video mode.",
        })
    answered_ids = {
        answer.question_id
        for answer in db.query(InterviewAnswer).filter(InterviewAnswer.session_id == session_id).all()
    }
    remaining = [question for question in questions if question.id not in answered_ids]
    if not remaining:
        raise HTTPException(status_code=409, detail={
            "code": "INTERVIEW_COMPLETE",
            "message": "All interview questions have already been answered.",
        })
    managed_session = db.query(ManagedVideoSession).filter(
        ManagedVideoSession.session_id == session_id
    ).first()
    if managed_session:
        if managed_session.status != "active":
            raise HTTPException(status_code=409, detail={
                "code": "VIDEO_SESSION_ENDED",
                "message": "This video interview has ended. Continue in text mode or finish scoring.",
            })
        return _video_session_response(managed_session.agent_id)

    provider = ManagedAgentService()
    agent_id, external_api_id = provider.create_video_agent(
        session_id,
        session.target_role,
        [question.question_text for question in remaining],
    )
    managed_session = ManagedVideoSession(
        session_id=session_id,
        agent_id=agent_id,
        external_api_id=external_api_id,
        question_ids_json=json.dumps([question.id for question in remaining]),
        status="active",
    )
    db.add(managed_session)
    try:
        db.commit()
    except SQLAlchemyError as database_error:
        db.rollback()
        try:
            provider.close_video_session(agent_id, external_api_id)
        except HTTPException as cleanup_error:
            raise HTTPException(status_code=500, detail={
                "code": "VIDEO_SETUP_CLEANUP_FAILED",
                "message": "The video interviewer could not be saved, and temporary Beyond Presence resources could not be removed.",
            }) from cleanup_error
        raise HTTPException(status_code=500, detail={
            "code": "VIDEO_SETUP_SAVE_FAILED",
            "message": "The video interviewer could not be saved. Please try again.",
        }) from database_error

    session.status = "in_progress"
    db.commit()
    return _video_session_response(agent_id)


@router.get("/{session_id}/video-progress")
def get_video_progress(
    session_id: str,
    db: Session = Depends(get_db),
    principal: AuthPrincipal = Depends(get_current_principal),
):
    get_session_or_404(db, session_id, principal.id)
    total = db.query(InterviewQuestion).filter(InterviewQuestion.session_id == session_id).count()
    answered = db.query(InterviewAnswer).filter(InterviewAnswer.session_id == session_id).count()
    return {"answered": answered, "total": total, "completed": total > 0 and answered >= total}


@router.post("/{session_id}/video-finish")
def finish_video_session(
    session_id: str,
    db: Session = Depends(get_db),
    principal: AuthPrincipal = Depends(get_current_principal),
):
    get_session_or_404(db, session_id, principal.id)
    managed_session = db.query(ManagedVideoSession).filter(
        ManagedVideoSession.session_id == session_id
    ).first()
    if not managed_session:
        raise HTTPException(status_code=409, detail={
            "code": "VIDEO_SESSION_NOT_FOUND",
            "message": "Start the Beyond Presence video interview before saving its answers.",
        })

    provider = ManagedAgentService()
    if managed_session.status == "active":
        conversation = provider.find_conversation(managed_session.agent_id)
        if not conversation:
            return _finish_response(
                db,
                session_id,
                synced=False,
                message="The conversation transcript is not available yet. Keep the video call open and try again after ending it.",
            )
        conversation_id = conversation.get("id")
        status = conversation.get("status")
        if not isinstance(status, dict):
            raise HTTPException(status_code=502, detail={
                "code": "INVALID_VIDEO_PROVIDER_RESPONSE",
                "message": "Beyond Presence returned a conversation without a valid status.",
            })
        conversation_status = status.get("type")
        if conversation_status != "completed":
            message = (
                "End the call using the controls inside the video panel, then select this button again to save your answers."
                if conversation_status == "ongoing"
                else "Start speaking in the video panel before saving your answers."
            )
            return _finish_response(db, session_id, synced=False, message=message)
        if not isinstance(conversation_id, str) or not conversation_id:
            raise HTTPException(status_code=502, detail={
                "code": "INVALID_VIDEO_PROVIDER_RESPONSE",
                "message": "Beyond Presence returned a completed conversation without an ID.",
            })

        messages = provider.get_conversation_messages(conversation_id)
        candidate_messages = [
            item["message"].strip()
            for item in messages
            if isinstance(item, dict)
            and item.get("sender") == "user"
            and isinstance(item.get("message"), str)
            and item["message"].strip()
        ]
        if not candidate_messages:
            return _finish_response(
                db,
                session_id,
                synced=False,
                message="No spoken answers were found in the transcript. Try again or switch to text mode.",
            )

        question_ids = json.loads(managed_session.question_ids_json)
        questions_by_id = {
            question.id: question
            for question in db.query(InterviewQuestion).filter(
                InterviewQuestion.id.in_(question_ids)
            ).all()
        }
        answered_ids = {
            answer.question_id
            for answer in db.query(InterviewAnswer).filter(
                InterviewAnswer.session_id == session_id
            ).all()
        }
        for question_id, answer_text in zip(question_ids, candidate_messages):
            if question_id in answered_ids or question_id not in questions_by_id:
                continue
            db.add(InterviewAnswer(
                id=str(uuid.uuid4()),
                question_id=question_id,
                session_id=session_id,
                answer_text=answer_text[:10000],
            ))
        managed_session.conversation_id = conversation_id
        managed_session.status = "transcript_synced"
        db.commit()

    cleanup_warning = None
    if managed_session.status != "closed":
        try:
            provider.close_video_session(managed_session.agent_id, managed_session.external_api_id)
            managed_session.status = "closed"
            db.commit()
        except HTTPException as error:
            detail = error.detail
            cleanup_warning = (
                detail.get("message", "The provider resources could not be cleaned up.")
                if isinstance(detail, dict)
                else str(detail)
            )

    result = _finish_response(db, session_id, synced=True, message="Your spoken answers were saved.")
    if cleanup_warning:
        result["cleanup_warning"] = cleanup_warning
    return result


def _video_session_response(agent_id: str) -> dict:
    return {
        "available": True,
        "iframe_url": f"https://bey.chat/{agent_id}",
        "message": "Beyond Presence video interview is ready.",
    }


def _finish_response(db: Session, session_id: str, *, synced: bool, message: str) -> dict:
    total = db.query(InterviewQuestion).filter(InterviewQuestion.session_id == session_id).count()
    answered = db.query(InterviewAnswer).filter(InterviewAnswer.session_id == session_id).count()
    return {
        "synced": synced,
        "answered": answered,
        "total": total,
        "completed": total > 0 and answered >= total,
        "message": message,
    }
