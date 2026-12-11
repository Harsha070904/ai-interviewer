from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_env: str = "development"
    database_url: str = "sqlite:///./ai_interviewer.db"
    groq_api_key: str = ""
    groq_model: str = "openai/gpt-oss-120b"
    beyond_presence_api_key: str = ""
    beyond_presence_api_url: str = ""
    beyond_presence_avatar_id: str = ""
    max_resume_size_mb: int = 5
    storage_dir: str = str(Path(__file__).resolve().parents[2] / "storage")

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")


@lru_cache
def get_settings() -> Settings:
    return Settings()
