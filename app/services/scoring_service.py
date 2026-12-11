import json
import uuid

from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.models.answer import InterviewAnswer
from app.models.question import InterviewQuestion
from app.models.result import InterviewResult
from app.models.session import InterviewSession
from app.schemas.result import InterviewResultResponse
from app.services.llm_service import LLMService


CATEGORY_WEIGHTS = {
    "role_specific": 30,
    "problem_solving": 20,
    "project_resume": 20,
    "communication": 15,
    "behavioural": 15,
}

CATEGORY_ALIASES = {
    "role_knowledge": "role_specific",
    "role_specific_knowledge": "role_specific",
    "technical": "role_specific",
    "technical_knowledge": "role_specific",
    "resume_project": "project_resume",
    "project_and_resume": "project_resume",
    "project_resume_understanding": "project_resume",
    "behavioral": "behavioural",
    "behavioral_responses": "behavioural",
    "behavioural_responses": "behavioural",
}


class ScoringService:
    def __init__(self, db: Session):
        self.db = db
        self.llm = LLMService()

    def calculate_weighted_score(self, category_scores: dict) -> float:
        assessed_weight = 0
        weighted = 0.0
        for name, weight in CATEGORY_WEIGHTS.items():
            item = category_scores.get(name)
            if item and item.get("assessed") and item.get("score") is not None:
                assessed_weight += weight
                weighted += float(item["score"]) * weight
        if not assessed_weight:
            return 0.0
        return round(weighted / assessed_weight, 1)

    def normalize_category_scores(self, returned_scores: dict) -> dict:
        category_scores = {}
        aliases = {}
        for name, score in returned_scores.items():
            normalized_name = name.strip().lower().replace("-", "_").replace(" ", "_")
            if normalized_name in CATEGORY_WEIGHTS:
                category_scores[normalized_name] = score
            elif normalized_name in CATEGORY_ALIASES:
                aliases[normalized_name] = score
        for alias, score in aliases.items():
            category_scores.setdefault(CATEGORY_ALIASES[alias], score)
        return category_scores

    def evaluate(self, session: InterviewSession) -> InterviewResult:
        existing = self.db.query(InterviewResult).filter(InterviewResult.session_id == session.id).first()
        if existing:
            try:
                InterviewResultResponse.model_validate({
                    "overall_score": existing.overall_score,
                    "category_scores": json.loads(existing.category_scores_json),
                    "strengths": json.loads(existing.strengths_json),
                    "improvements": json.loads(existing.improvements_json),
                    "question_feedback": json.loads(existing.question_feedback_json),
                    "recommendations": json.loads(existing.recommendations_json),
                    "practice_note": "Practice feedback.",
                })
            except (ValidationError, TypeError, ValueError):
                self.db.delete(existing)
                self.db.commit()
            else:
                return existing
        questions = sorted(self.db.query(InterviewQuestion).filter(InterviewQuestion.session_id == session.id).all(), key=lambda q: q.sequence_number)
        answers = {a.question_id: a for a in self.db.query(InterviewAnswer).filter(InterviewAnswer.session_id == session.id).all()}
        items = []
        for question in questions:
            answer = answers.get(question.id)
            if answer:
                items.append({"question_id": question.id, "question": question.question_text,
                              "category": question.category, "answer": answer.answer_text})
        report = self.llm.evaluate(session.target_role, items)
        category_scores = self.normalize_category_scores(report.get("category_scores", {}))
        for name in CATEGORY_WEIGHTS:
            if name not in category_scores:
                category_scores[name] = {"score": None, "explanation": "Not assessed in this interview.", "assessed": False}
        overall = self.calculate_weighted_score(category_scores)
        if not any(item.get("assessed") and item.get("score") is not None for item in category_scores.values()):
            raise ValueError("The evaluation did not assess any scoring categories.")

        feedback = []
        question_lookup = {q.id: q.question_text for q in questions}
        for item in report.get("question_feedback", []):
            feedback.append({
                "question_id": item.get("question_id", ""),
                "question": question_lookup.get(item.get("question_id", ""), ""),
                "worked": item.get("worked", []),
                "missing": item.get("missing", []),
                "suggestion": item.get("suggestion", ""),
            })

        result = InterviewResult(
            id=str(uuid.uuid4()),
            session_id=session.id,
            overall_score=overall,
            category_scores_json=json.dumps(category_scores, ensure_ascii=False),
            strengths_json=json.dumps(report.get("strengths", []), ensure_ascii=False),
            improvements_json=json.dumps(report.get("improvements", []), ensure_ascii=False),
            question_feedback_json=json.dumps(feedback, ensure_ascii=False),
            recommendations_json=json.dumps(report.get("recommendations", []), ensure_ascii=False),
        )
        self.db.add(result)
        session.status = "results_available"
        self.db.commit()
        self.db.refresh(result)
        return result
