import json
import uuid

from sqlalchemy.orm import Session

from app.models.answer import InterviewAnswer
from app.models.question import InterviewQuestion
from app.models.session import InterviewSession
from app.services.llm_service import LLMService


class InterviewService:
    def __init__(self, db: Session):
        self.db = db
        self.llm = LLMService()

    def prepare(self, session: InterviewSession, analysis: dict) -> list[InterviewQuestion]:
        existing = self.db.query(InterviewQuestion).filter(InterviewQuestion.session_id == session.id).all()
        if existing:
            return sorted(existing, key=lambda q: q.sequence_number)
        plan = self.llm.generate_questions(session.target_role, session.interview_focus, session.experience_level, analysis)
        questions = []
        for index, item in enumerate(plan.get("questions", [])[:10], 1):
            question = InterviewQuestion(
                id=str(uuid.uuid4()),
                session_id=session.id,
                sequence_number=index,
                category=item.get("category", "role_knowledge"),
                difficulty=item.get("difficulty", "medium"),
                question_text=item.get("question", ""),
                evaluation_points_json=json.dumps(item.get("evaluation_points", [])),
            )
            self.db.add(question)
            questions.append(question)
        self.db.commit()
        return questions

    def save_answer(self, session: InterviewSession, question_id: str | None, text: str, duration: float | None) -> InterviewAnswer:
        text = text.strip()
        if not text:
            raise ValueError("ANSWER_REQUIRED")
        questions = sorted(
            self.db.query(InterviewQuestion).filter(InterviewQuestion.session_id == session.id).all(),
            key=lambda q: q.sequence_number,
        )
        if not questions:
            raise ValueError("NOT_PREPARED")
        answered_ids = {a.question_id for a in self.db.query(InterviewAnswer).filter(InterviewAnswer.session_id == session.id).all()}
        unanswered = [q for q in questions if q.id not in answered_ids]
        target = self.db.query(InterviewQuestion).filter(InterviewQuestion.id == question_id).first() if question_id else None
        if target is None:
            target = unanswered[0] if unanswered else None
        if target is None or target.id in answered_ids:
            raise ValueError("NO_CURRENT_QUESTION")

        answer = InterviewAnswer(id=str(uuid.uuid4()), question_id=target.id, session_id=session.id,
                                 answer_text=text, duration_seconds=duration)
        self.db.add(answer)
        self.db.commit()
        return answer
