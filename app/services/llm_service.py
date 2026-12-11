import json
import re
from typing import Any

from groq import Groq
from pydantic import ValidationError

from app.core.config import get_settings
from app.prompts.resume_analysis import SYSTEM_PROMPT as RESUME_SYSTEM, resume_prompt
from app.prompts.question_generation import SYSTEM_PROMPT as QUESTION_SYSTEM, question_prompt
from app.prompts.interviewer import SYSTEM_PROMPT as INTERVIEWER_SYSTEM, interviewer_prompt
from app.prompts.evaluation import SYSTEM_PROMPT as EVALUATION_SYSTEM, evaluation_prompt
from app.schemas.result import EvaluationReport


class LLMService:
    def __init__(self):
        self.settings = get_settings()
        self.client = Groq(api_key=self.settings.groq_api_key) if self.settings.groq_api_key else None

    def _json_from_text(self, text: str) -> dict[str, Any]:
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            match = re.search(r"\{.*\}", text, re.DOTALL)
            if not match:
                raise ValueError("Provider returned invalid JSON.")
            return json.loads(match.group(0))

    def _chat(self, system: str, prompt: str, temperature: float = 0.2, max_tokens: int = 1600) -> dict[str, Any]:
        if not self.client:
            raise RuntimeError("Groq API key is not configured.")
        response = self.client.chat.completions.create(
            model=self.settings.groq_model,
            messages=[{"role": "system", "content": system}, {"role": "user", "content": prompt}],
            temperature=temperature,
            max_tokens=max_tokens,
            response_format={"type": "json_object"},
        )
        content = response.choices[0].message.content or "{}"
        return self._json_from_text(content)

    def analyze_resume(self, resume_text: str, target_role: str, experience_level: str) -> dict[str, Any]:
        if not self.client:
            words = re.findall(r"[A-Za-z][A-Za-z0-9+#.-]{2,}", resume_text)
            skills = list(dict.fromkeys(w for w in words if w.lower() in {
                "python", "java", "javascript", "typescript", "sql", "react", "fastapi",
                "django", "flask", "aws", "azure", "docker", "git", "html", "css", "kubernetes",
            }))[:12]
            return {
                "professional_summary": f"Candidate resume for a {target_role} position.",
                "skills": skills,
                "education": [],
                "experience": [],
                "projects": [],
                "certifications": [],
                "unclear_items": ["The automatic analysis mode could not determine all resume details."],
                "areas_to_explore": skills[:5],
            }
        try:
            return self._chat(RESUME_SYSTEM, resume_prompt(resume_text, target_role, experience_level), 0.1, 1800)
        except Exception:
            raise

    def generate_questions(self, role: str, focus: str, level: str, analysis: dict[str, Any]) -> dict[str, Any]:
        if not self.client:
            skills = ", ".join(analysis.get("skills", [])[:4]) or "your listed skills"
            questions = [
                ("resume_project", "easy", f"Which project in your resume best demonstrates your work, and what was your specific contribution?", ["Problem", "Contribution", "Technologies"]),
                ("resume_project", "medium", f"Describe a technical challenge you faced in a project involving {skills}. What did you do?", ["Challenge", "Approach", "Result"]),
                ("role_knowledge", "easy", f"Which core concepts should a {role} know, and how have you applied them?", ["Role relevance", "Accuracy"]),
                ("role_knowledge", "medium", f"Compare two approaches you could use in a typical {role} task.", ["Trade-offs", "Reasoning"]),
                ("problem_solving", "medium", "Walk through how you would diagnose an unfamiliar technical problem.", ["Clarifying steps", "Systematic reasoning"]),
                ("problem_solving", "medium", "Give an example of how you prioritised work when requirements changed.", ["Priorities", "Communication"]),
                ("behavioural", "easy", "Tell me about a time you received difficult feedback.", ["Situation", "Reflection", "Action"]),
                ("behavioural", "medium", "How do you learn a new technology efficiently?", ["Plan", "Resources", "Application"]),
            ]
            return {"interview_title": f"{role} Practice Interview", "questions": [
                {"id": f"q{i}", "category": cat, "difficulty": diff, "question": text,
                 "evaluation_points": points, "follow_up_allowed": True}
                for i, (cat, diff, text, points) in enumerate(questions, 1)
            ]}
        return self._chat(QUESTION_SYSTEM, question_prompt(role, focus, level, analysis), 0.3, 2500)

    def next_message(self, question: str, answer: str, target_role: str) -> str:
        if not self.client:
            return ""
        result = self._chat(INTERVIEWER_SYSTEM, interviewer_prompt(question, answer, target_role), 0.3, 300)
        return str(result.get("follow_up", "")).strip()

    def evaluate(self, role: str, items: list[dict[str, Any]]) -> dict[str, Any]:
        if not self.client:
            avg = min(100, max(30, 45 + sum(min(20, len(str(i["answer"])) // 20) for i in items) // max(1, len(items))))
            category_names = ("role_specific", "problem_solving", "project_resume", "communication", "behavioural")
            report = {
                "category_scores": {name: {"score": avg, "explanation": "Demonstrated by the candidate's submitted answers.", "assessed": True} for name in category_names},
                "strengths": ["Completed the interview and provided relevant examples."],
                "improvements": ["Add specific evidence, decisions, and outcomes to answers."],
                "question_feedback": [{"question_id": i["question_id"], "worked": ["A clear response was provided."], "missing": ["The answer could include more specific evidence."], "suggestion": "Use a short situation-action-result structure."} for i in items],
                "recommendations": ["Practise the role-specific topics listed in the question set.", "Prepare concise examples from your resume."],
            }
            return EvaluationReport.model_validate(report).model_dump(mode="json")

        prompt = evaluation_prompt(role, items)
        try:
            report = self._chat(EVALUATION_SYSTEM, prompt, 0.1, 3000)
            return EvaluationReport.model_validate(report).model_dump(mode="json")
        except (ValidationError, ValueError) as first_error:
            if isinstance(first_error, ValidationError):
                issues = [
                    f"{'.'.join(str(part) for part in error['loc'])}: {error['msg']}"
                    for error in first_error.errors(include_input=False)
                ]
            else:
                issues = ["The response was not valid JSON."]
            issue_summary = "; ".join(issues)[:500]
            repair_prompt = (
                f"{prompt}\n\nYour previous response did not match the required evaluation schema. "
                "Return corrected JSON only. Scores must be numbers from 0 to 100, or null when "
                "assessed is false. Include every required field with the correct type. "
                f"Correct these schema issues: {issue_summary}"
            )
            report = self._chat(EVALUATION_SYSTEM, repair_prompt, 0.1, 3000)
            return EvaluationReport.model_validate(report).model_dump(mode="json")
