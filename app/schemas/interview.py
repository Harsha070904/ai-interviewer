from pydantic import BaseModel, Field


class ModeRequest(BaseModel):
    mode: str


class AnswerRequest(BaseModel):
    answer_text: str = Field(min_length=1, max_length=10000)
    duration_seconds: float | None = None
    question_id: str | None = None


class QuestionResponse(BaseModel):
    id: str
    sequence_number: int
    category: str
    difficulty: str
    question: str
