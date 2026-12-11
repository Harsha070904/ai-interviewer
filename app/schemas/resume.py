from pydantic import BaseModel


class EducationItem(BaseModel):
    qualification: str = ""
    institution: str = ""
    details: str = ""


class ExperienceItem(BaseModel):
    title: str = ""
    organisation: str = ""
    highlights: list[str] = []


class ProjectItem(BaseModel):
    name: str = ""
    technologies: list[str] = []
    description: str = ""
    possible_questions: list[str] = []


class ResumeAnalysis(BaseModel):
    professional_summary: str = ""
    skills: list[str] = []
    education: list[EducationItem] = []
    experience: list[ExperienceItem] = []
    projects: list[ProjectItem] = []
    certifications: list[str] = []
    unclear_items: list[str] = []
    areas_to_explore: list[str] = []
