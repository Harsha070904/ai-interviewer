from sqlalchemy import create_engine, inspect, text
from sqlalchemy.orm import declarative_base, sessionmaker

from app.core.config import get_settings


settings = get_settings()
connect_args = {"check_same_thread": False} if settings.database_url.startswith("sqlite") else {}
engine = create_engine(settings.database_url, connect_args=connect_args)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()


def migrate_interview_session_owner():
    inspector = inspect(engine)
    columns = {column["name"] for column in inspector.get_columns("interview_sessions")}
    indexes = {index["name"] for index in inspector.get_indexes("interview_sessions")}
    with engine.begin() as connection:
        if "owner_id" not in columns:
            connection.execute(text("ALTER TABLE interview_sessions ADD COLUMN owner_id VARCHAR(64)"))
        if "ix_interview_sessions_owner_id" not in indexes:
            connection.execute(text(
                "CREATE INDEX ix_interview_sessions_owner_id ON interview_sessions (owner_id)"
            ))


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
