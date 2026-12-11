from pydantic import BaseModel, Field, model_validator


class CategoryScore(BaseModel):
    score: float | None = Field(ge=0, le=100)
    explanation: str
    assessed: bool

    @model_validator(mode="after")
    def validate_assessment(self):
        if self.assessed and self.score is None:
            raise ValueError("An assessed category must have a score.")
        if not self.assessed and self.score is not None:
            raise ValueError("An unassessed category must not have a score.")
        return self


class QuestionFeedback(BaseModel):
    question_id: str
    question: str
    worked: list[str]
    missing: list[str]
    suggestion: str


class EvaluationQuestionFeedback(BaseModel):
    question_id: str
    worked: list[str]
    missing: list[str]
    suggestion: str


class EvaluationReport(BaseModel):
    category_scores: dict[str, CategoryScore]
    strengths: list[str]
    improvements: list[str]
    question_feedback: list[EvaluationQuestionFeedback]
    recommendations: list[str]


class InterviewResultResponse(BaseModel):
    overall_score: float = Field(ge=0, le=100)
    category_scores: dict[str, CategoryScore]
    strengths: list[str]
    improvements: list[str]
    question_feedback: list[QuestionFeedback]
    recommendations: list[str]
    practice_note: str
