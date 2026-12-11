from app.services.scoring_service import CATEGORY_WEIGHTS, ScoringService
from app.services.llm_service import LLMService


def test_weighted_score():
    scores = {
        "role_specific": {"score": 80, "assessed": True},
        "problem_solving": {"score": 60, "assessed": True},
        "project_resume": {"score": None, "assessed": False},
        "communication": {"score": 70, "assessed": True},
        "behavioural": {"score": None, "assessed": False},
    }
    service = ScoringService.__new__(ScoringService)
    score = service.calculate_weighted_score(scores)
    assert score == 71.5


def test_unassessed_category_is_not_zero():
    scores = {
        "role_specific": {"score": 100, "assessed": True},
        "problem_solving": {"score": None, "assessed": False},
        "project_resume": {"score": None, "assessed": False},
        "communication": {"score": None, "assessed": False},
        "behavioural": {"score": None, "assessed": False},
    }
    service = ScoringService.__new__(ScoringService)
    assert service.calculate_weighted_score(scores) == 100.0


def test_weighted_score_accepts_interview_question_category_names():
    scores = {
        "role_knowledge": {"score": 80, "assessed": True},
        "resume_project": {"score": 60, "assessed": True},
    }
    service = ScoringService.__new__(ScoringService)
    normalized = service.normalize_category_scores(scores)
    assert service.calculate_weighted_score(normalized) == 72.0


def test_invalid_evaluation_response_is_retried(monkeypatch):
    service = LLMService.__new__(LLMService)
    service.client = object()
    responses = [
        {
            "category_scores": {
                "role_specific": {"score": 140, "explanation": "Evidence", "assessed": True},
            },
            "strengths": [],
            "improvements": [],
            "question_feedback": [],
            "recommendations": [],
        },
        {
            "category_scores": {
                "role_specific": {"score": 78, "explanation": "Evidence from the answer.", "assessed": True},
            },
            "strengths": ["Explained a relevant concept."],
            "improvements": ["Add an example."],
            "question_feedback": [],
            "recommendations": ["Practise role-specific concepts."],
        },
    ]
    prompts = []

    def fake_chat(system, prompt, temperature, max_tokens):
        prompts.append(prompt)
        return responses.pop(0)

    monkeypatch.setattr(service, "_chat", fake_chat)

    report = service.evaluate("Data Analyst", [{"question_id": "q1", "question": "Question", "answer": "Answer"}])

    assert report["category_scores"]["role_specific"]["score"] == 78
    assert len(prompts) == 2
    assert "previous response did not match" in prompts[1]
    assert "category_scores.role_specific.score" in prompts[1]
