import json
import uuid
from pathlib import Path

from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models.resume import Resume
from app.services.llm_service import LLMService


class ResumeService:
    def __init__(self, db: Session):
        self.db = db
        self.settings = get_settings()
        self.llm = LLMService()

    def store_resume(self, session_id: str, filename: str, text: str, original_bytes: bytes) -> Resume:
        storage_dir = Path(self.settings.storage_dir)
        storage_dir.mkdir(parents=True, exist_ok=True)
        storage_key = f"{session_id}_{uuid.uuid4().hex}.pdf"
        (storage_dir / storage_key).write_bytes(original_bytes)

        resume = self.db.query(Resume).filter(Resume.session_id == session_id).first()
        if resume:
            old = Path(self.settings.storage_dir) / resume.storage_key
            if old.exists():
                old.unlink()
            resume.original_filename = filename
            resume.storage_key = storage_key
            resume.extracted_text = text
            resume.analysis_json = None
            resume.deleted_at = None
        else:
            resume = Resume(id=str(uuid.uuid4()), session_id=session_id, original_filename=filename,
                            storage_key=storage_key, extracted_text=text)
            self.db.add(resume)
        self.db.commit()
        self.db.refresh(resume)
        return resume

    def analyse_resume(self, resume: Resume, role: str, level: str) -> dict:
        if resume.analysis_json:
            return json.loads(resume.analysis_json)
        analysis = self.llm.analyze_resume(resume.extracted_text, role, level)
        resume.analysis_json = json.dumps(analysis, ensure_ascii=False)
        self.db.commit()
        return analysis
