from sqlalchemy import ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.database import Base


class ManagedVideoSession(Base):
    __tablename__ = "managed_video_sessions"

    session_id: Mapped[str] = mapped_column(
        String(64),
        ForeignKey("interview_sessions.id"),
        primary_key=True,
    )
    agent_id: Mapped[str] = mapped_column(String(100))
    external_api_id: Mapped[str] = mapped_column(String(100))
    question_ids_json: Mapped[str] = mapped_column(Text)
    conversation_id: Mapped[str | None] = mapped_column(String(100), nullable=True)
    status: Mapped[str] = mapped_column(String(30), default="active")
