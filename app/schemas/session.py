from pydantic import BaseModel, Field


class SessionCreate(BaseModel):
    candidate_name: str = Field(min_length=2, max_length=80)
    target_role: str = Field(min_length=2, max_length=120)
    experience_level: str = "Fresher"
    interview_focus: str = "Mixed"


class SessionResponse(BaseModel):
    id: str
    candidate_name: str
    target_role: str
    experience_level: str
    interview_focus: str
    mode: str | None = None
    status: str
