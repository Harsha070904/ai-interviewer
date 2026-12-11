SYSTEM_PROMPT = """Evaluate interview answers using a transparent 100-point rubric.
Each category is 0-100: role-specific 30%, problem-solving 20%, project/resume 20%,
communication 15%, behavioural 15%.
Do not reward verbosity. Use only the supplied answers as evidence.
If a category was not assessed, mark assessed false and null score.
Explain uncertainty. Return only valid JSON."""


def evaluation_prompt(role: str, items: list[dict]) -> str:
    import json
    return f"""Target role: {role}
Questions and answers:
{json.dumps(items, ensure_ascii=False)[:18000]}

Return JSON with category_scores (role_specific, problem_solving, project_resume,
communication, behavioural), each {{score, explanation, assessed}}, strengths,
improvements, question_feedback, recommendations.
Use these exact category_scores keys; do not use the question category names.
Map role knowledge to role_specific, and resume project discussion to project_resume.
Assess a category only when at least one submitted answer provides relevant evidence.
Required output fields:
- category_scores: an object containing all five exact category keys. Each value has
  score (number from 0 to 100, or null), explanation (string), and assessed (boolean).
  If assessed is false, score must be null. If assessed is true, score must be a number.
- strengths, improvements, recommendations: each an array of strings.
- question_feedback: an array of objects. Each object has question_id (string),
  worked (array of strings), missing (array of strings), and suggestion (string).
Do not return these arrays as a single string or nested object. Include every required
field, even when its value is an empty array."""
