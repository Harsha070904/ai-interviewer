import json
import os
import time
import uuid
from io import BytesIO
from pathlib import Path

import streamlit as st
from pypdf import PdfReader
from sqlalchemy.orm import Session

st.set_page_config(
    page_title="AI Interviewer",
    page_icon="💬",
    layout="wide",
    initial_sidebar_state="collapsed",
)


def load_streamlit_secrets() -> None:
    try:
        secrets = st.secrets
    except Exception:
        return
    names = (
        "APP_ENV",
        "DATABASE_URL",
        "GROQ_API_KEY",
        "GROQ_MODEL",
        "BEYOND_PRESENCE_API_KEY",
        "BEYOND_PRESENCE_API_URL",
        "BEYOND_PRESENCE_AVATAR_ID",
        "MAX_RESUME_SIZE_MB",
        "STORAGE_DIR",
    )
    for name in names:
        try:
            value = secrets[name]
        except Exception:
            continue
        if value not in (None, ""):
            os.environ[name] = str(value)


load_streamlit_secrets()

from app.core.auth import AuthPrincipal
from app.core.security import hash_password, verify_password
from app.db.database import Base, SessionLocal, engine, migrate_interview_session_owner
from app.models.answer import InterviewAnswer
from app.models.managed_video import ManagedVideoSession
from app.models.question import InterviewQuestion
from app.models.result import InterviewResult
from app.models.resume import Resume
from app.models.session import InterviewSession
from app.models.user import UserAccount
from app.services.interview_service import InterviewService
from app.services.llm_service import LLMService
from app.services.managed_agent_service import ManagedAgentService
from app.services.resume_service import ResumeService
from app.services.scoring_service import ScoringService


AVATAR_PATH = Path(__file__).resolve().parent / "frontend" / "assets" / "bhoomi-avatar.svg"


def load_css() -> None:
    st.markdown(
        """
        <style>
        :root { --blue:#2563EB; --navy:#0F172A; --muted:#64748B; --border:#E2E8F0; }
        .stApp { background:#F8FAFC; }
        [data-testid="stHeader"] { background:#FFFFFF; border-bottom:1px solid var(--border); }
        .block-container { max-width:1180px; padding-top:1.25rem; padding-bottom:3rem; }
        .brand-row { display:flex; align-items:center; gap:10px; color:var(--navy); font-size:16px; font-weight:800; }
        .brand-mark { width:38px; height:38px; display:grid; place-items:center; border-radius:10px; background:var(--blue); color:white; }
        .bhoomi-header { display:flex; align-items:center; gap:12px; border:1px solid var(--border); border-radius:12px; background:white; padding:14px 18px; }
        .bhoomi-header img { width:44px; height:44px; border-radius:50%; }
        .bhoomi-header strong { display:block; color:var(--navy); }
        .bhoomi-header small { color:var(--muted); }
        [data-testid="stChatInput"] textarea { min-height:58px !important; border-radius:10px !important; }
        .stButton > button, .stDownloadButton > button { min-height:46px; border-radius:8px; }
        .stButton > button[kind="primary"] { background:var(--blue); color:white; border:1px solid var(--blue); }
        @media (max-width:768px) {
          .block-container { padding-left:1rem; padding-right:1rem; }
        }
        </style>
        """,
        unsafe_allow_html=True,
    )


def init_state() -> None:
    defaults = {
        "page": "landing",
        "authenticated": False,
        "demo": False,
        "principal_id": None,
        "user_id": None,
        "full_name": None,
        "email": None,
        "session_id": None,
        "candidate_name": "",
        "target_role": "",
        "experience_level": "Fresher",
        "interview_focus": "Mixed",
        "mode": None,
        "questions": [],
        "current_question": None,
        "messages": [],
        "analysis": None,
        "results": None,
        "demo_stage": "name",
        "demo_name": "",
        "demo_role": "",
        "video_url": None,
    }
    for key, value in defaults.items():
        if key not in st.session_state:
            st.session_state[key] = value


def reset_session_state() -> None:
    st.session_state.session_id = None
    st.session_state.candidate_name = ""
    st.session_state.target_role = ""
    st.session_state.experience_level = "Fresher"
    st.session_state.interview_focus = "Mixed"
    st.session_state.mode = None
    st.session_state.questions = []
    st.session_state.current_question = None
    st.session_state.messages = []
    st.session_state.analysis = None
    st.session_state.results = None
    st.session_state.video_url = None


def current_principal() -> AuthPrincipal:
    return AuthPrincipal(
        id=st.session_state.principal_id,
        user_id=st.session_state.user_id,
        is_demo=bool(st.session_state.demo),
        email=st.session_state.email,
        full_name=st.session_state.full_name or "Demo session",
    )


def app_header() -> None:
    left, right = st.columns([1.4, 1])
    with left:
        st.markdown(
            '<div class="brand-row"><span class="brand-mark">AI</span><span>AI Interviewer</span></div>',
            unsafe_allow_html=True,
        )
    with right:
        if st.session_state.page == "landing":
            c1, c2, c3 = st.columns(3)
            if c1.button("Log in", key="nav_login"):
                st.session_state.page = "login"
                st.rerun()
            if c2.button("Create account", key="nav_signup", type="primary"):
                st.session_state.page = "signup"
                st.rerun()
            if c3.button("Try Demo", key="nav_demo"):
                start_demo()
                st.rerun()
        else:
            c1, c2, c3 = st.columns([0.7, 1.5, 1])
            if c1.button("Home", key="nav_home"):
                st.session_state.page = "landing"
                st.rerun()
            name = st.session_state.full_name or "Interview workspace"
            c2.caption(name)
            if c3.button("Sign Out", key="nav_signout"):
                logout()
                st.rerun()


def logout() -> None:
    st.session_state.authenticated = False
    st.session_state.demo = False
    st.session_state.principal_id = None
    st.session_state.user_id = None
    st.session_state.full_name = None
    st.session_state.email = None
    reset_session_state()
    st.session_state.page = "landing"


def start_demo() -> None:
    st.session_state.authenticated = True
    st.session_state.demo = True
    st.session_state.principal_id = str(uuid.uuid4())
    st.session_state.user_id = None
    st.session_state.full_name = "Demo session"
    st.session_state.email = None
    reset_session_state()
    st.session_state.demo_stage = "name"
    st.session_state.demo_name = ""
    st.session_state.demo_role = ""
    st.session_state.messages = []
    st.session_state.page = "demo"


def render_landing() -> None:
    left, right = st.columns([1, 1], gap="large")
    with left:
        st.markdown(
            '<p style="color:#2563EB;font-size:12px;font-weight:800;letter-spacing:.12em;">YOUR NEXT INTERVIEW STARTS HERE</p>'
            '<h1 style="color:#0F172A;font-size:52px;line-height:1.06;">Do not just prepare. <span style="color:#2563EB;">Experience it.</span></h1>'
            '<p style="color:#64748B;font-size:17px;line-height:1.7;">Meet Bhoomi, your personal AI interviewer. Upload your resume, choose an interview style, and practise with role-aware questions.</p>',
            unsafe_allow_html=True,
        )
        c1, c2 = st.columns(2)
        if c1.button("Start Your Interview", key="landing_start", type="primary", use_container_width=True):
            st.session_state.page = "login" if not st.session_state.authenticated else "candidate"
            st.rerun()
        if c2.button("Try Demo", key="landing_demo", use_container_width=True):
            start_demo()
            st.rerun()
    with right:
        st.markdown(
            '<div class="bhoomi-header">'
            f'<img src="{AVATAR_PATH.as_uri()}" alt="Bhoomi">'
            '<div><strong>Bhoomi</strong><small>AI Interviewer · Live Session</small></div></div>',
            unsafe_allow_html=True,
        )
        st.info("Tell me about a project you have built.")


def render_auth(page: str) -> None:
    st.markdown(
        f'<p style="text-align:center;color:#2563EB;font-weight:800;">{"WELCOME BACK" if page=="login" else "START PRACTISING"}</p>',
        unsafe_allow_html=True,
    )
    st.markdown(
        f'<h1 style="text-align:center;">{"Sign in to your account." if page=="login" else "Create your account."}</h1>',
        unsafe_allow_html=True,
    )
    _, center, _ = st.columns([1, 1.4, 1])
    db = SessionLocal()
    with center:
        if page == "login":
            with st.form("login_form"):
                email = st.text_input("Email address")
                password = st.text_input("Password", type="password")
                submitted = st.form_submit_button("Sign In", type="primary", use_container_width=True)
            if submitted:
                user = db.query(UserAccount).filter(UserAccount.email == email.strip().lower()).first()
                if not user or not verify_password(password, user.password_hash):
                    st.error("Email or password is incorrect.")
                else:
                    st.session_state.authenticated = True
                    st.session_state.demo = False
                    st.session_state.principal_id = user.id
                    st.session_state.user_id = user.id
                    st.session_state.full_name = user.full_name
                    st.session_state.email = user.email
                    st.session_state.page = "candidate"
                    db.close()


def render_candidate() -> None:
                    st.markdown('<p style="color:#2563EB;font-weight:800;">STEP 01 · YOUR DETAILS</p>', unsafe_allow_html=True)
                    st.markdown("# Let's get to know you.")
                    with st.form("candidate_form"):
                        name = st.text_input("Full name", value=st.session_state.full_name or "")
                        role = st.text_input("Job role applying for", placeholder="Python Developer")
                        c1, c2 = st.columns(2)
                        experience = c1.selectbox("Experience level", ["Fresher", "0-2 years", "3-5 years", "5+ years"])
                        focus = c2.selectbox("Interview focus", ["Mixed", "Technical", "HR/Behavioural"])
                        submitted = st.form_submit_button("Continue to Resume", type="primary")
                    if submitted:
                        name = name.strip()
                        role = role.strip()
                        if not 2 <= len(name) <= 80:
                            st.error("Candidate name must contain 2-80 characters.")
                            return
                        if not 2 <= len(role) <= 120:
                            st.error("Job role must contain 2-120 characters.")
                            return
                        db = SessionLocal()
                        session = InterviewSession(
                            owner_id=current_principal().id,
                            candidate_name=name,
                            target_role=role,
                            experience_level=experience,
                            interview_focus=focus,
                            status="created",
                        )
                        db.add(session)
                        db.commit()
                        db.refresh(session)
                        db.close()
                        st.session_state.session_id = session.id
                        st.session_state.candidate_name = name
                        st.session_state.target_role = role
                        st.session_state.experience_level = experience
                        st.session_state.interview_focus = focus
                        st.session_state.page = "resume"
                        st.rerun()


def extract_pdf(uploaded) -> tuple[str, bytes]:
                    data = uploaded.getvalue()
                    name = uploaded.name or ""
                    content_type = getattr(uploaded, "type", "") or ""
                    if not name.lower().endswith(".pdf"):
                        raise ValueError("Only PDF files are accepted.")
                    if content_type not in ("application/pdf", "application/x-pdf"):
                        raise ValueError("The uploaded file is not a valid PDF.")
                    max_size = int(os.getenv("MAX_RESUME_SIZE_MB", "5"))
                    if len(data) > max_size * 1024 * 1024:
                        raise ValueError(f"The resume exceeds the {max_size} MB size limit.")
                    if len(data) < 5 or not data.startswith(b"%PDF-"):
                        raise ValueError("The file signature is not a valid PDF.")
                    try:
                        reader = PdfReader(BytesIO(data))
                        if reader.is_encrypted:
                            raise ValueError("Password-protected PDFs are not supported. Upload an unlocked PDF.")
                        text = " ".join(page.extract_text() or "" for page in reader.pages)
                    except ValueError:
                        raise
                    except Exception as error:
                        raise ValueError("The PDF could not be parsed or may be corrupted.") from error
                    import re
                    text = re.sub(r"\s+", " ", text).replace("\x00", "").strip()
                    if len(text) < 100:
                        raise ValueError("No meaningful text could be extracted. Upload a text-based PDF.")
                    return text, data


def render_resume() -> None:
                    st.markdown('<p style="color:#2563EB;font-weight:800;">STEP 02 · YOUR EXPERIENCE</p>', unsafe_allow_html=True)
                    st.markdown("# Let's understand your experience.")
                    uploaded = st.file_uploader("Upload your resume", type=["pdf"], key="resume_upload")
                    if st.button("Upload & Analyse Resume", key="resume_analyse", type="primary", disabled=uploaded is None):
                        try:
                            text, data = extract_pdf(uploaded)
                            db = SessionLocal()
                            ResumeService(db).store_resume(st.session_state.session_id, uploaded.name, text, data)
                            session = db.query(InterviewSession).filter(
                                InterviewSession.id == st.session_state.session_id,
                                InterviewSession.owner_id == current_principal().id,
                            ).first()
                            resume = db.query(Resume).filter(Resume.session_id == st.session_state.session_id).first()
                            analysis = ResumeService(db).analyse_resume(
                                resume,
                                session.target_role,
                                session.experience_level,
                            )
                            questions = InterviewService(db).prepare(session, analysis)
                            st.session_state.analysis = analysis
                            st.session_state.questions = [
                                {
                                    "id": question.id,
                                    "sequence_number": question.sequence_number,
                                    "question": question.question_text,
                                }
                                for question in sorted(questions, key=lambda item: item.sequence_number)
                            ]
                            db.close()
                            st.session_state.page = "review"
                            st.rerun()
                        except Exception as error:
                            st.error(str(error))


def render_review() -> None:
                    st.markdown('<p style="color:#2563EB;font-weight:800;">RESUME ANALYSIS</p>', unsafe_allow_html=True)
                    st.markdown("# Your experience, understood.")
                    analysis = st.session_state.analysis or {}
                    c1, c2 = st.columns(2)
                    with c1:
                        st.subheader("Professional summary")
                        st.write(analysis.get("professional_summary") or "No summary was identified.")
                        st.subheader("Skills")
                        st.write(", ".join(str(item.get("name", item)) if isinstance(item, dict) else str(item) for item in analysis.get("skills") or []) or "No skills identified.")
                    with c2:
                        st.subheader("Education")
                        st.write(analysis.get("education") or "Not found")
                        st.subheader("Experience")
                        st.write(analysis.get("experience") or "No experience listed")
                        st.subheader("Projects")
                        st.write(analysis.get("projects") or "Not found")
                    c1, c2 = st.columns(2)
                    if c1.button("Re-upload resume", key="review_reupload"):
                        st.session_state.page = "resume"
                        st.rerun()
                    if c2.button("Continue to Interview", key="review_continue", type="primary"):
                        st.session_state.page = "mode"
                        st.rerun()


def set_mode(db: Session, mode: str) -> None:
                    session = db.query(InterviewSession).filter(
                        InterviewSession.id == st.session_state.session_id,
                        InterviewSession.owner_id == current_principal().id,
                    ).first()
                    if not session:
                        raise RuntimeError("Interview session was not found.")
                    session.mode = mode
                    db.commit()
                    st.session_state.mode = mode


def start_text_interview(db: Session) -> None:
                    session = db.query(InterviewSession).filter(
                        InterviewSession.id == st.session_state.session_id,
                        InterviewSession.owner_id == current_principal().id,
                    ).first()
                    questions = sorted(
                        db.query(InterviewQuestion).filter(
                            InterviewQuestion.session_id == st.session_state.session_id
                        ).all(),
                        key=lambda item: item.sequence_number,
                    )
                    answered = {
                        answer.question_id
                        for answer in db.query(InterviewAnswer).filter(
                            InterviewAnswer.session_id == st.session_state.session_id
                        ).all()
                    }
                    first = next((question for question in questions if question.id not in answered), None)
                    if not first:
                        raise RuntimeError("No prepared interview question is available.")
                    session.status = "in_progress"
                    db.commit()
                    st.session_state.current_question = {
                        "id": first.id,
                        "sequence_number": first.sequence_number,
                        "question": first.question_text,
                    }
                    st.session_state.messages = []


def render_mode() -> None:
                    st.markdown('<p style="color:#2563EB;font-weight:800;">STEP 03 · YOUR PRACTICE</p>', unsafe_allow_html=True)
                    st.markdown("# Your interview starts here.")
                    c1, c2 = st.columns(2)
                    if c1.button("Text Interview", key="mode_text", type="primary", use_container_width=True):
                        db = SessionLocal()
                        set_mode(db, "text")
                        start_text_interview(db)
                        db.close()
                        st.session_state.page = "interview"
                        st.rerun()
                    if c2.button("Video Interview", key="mode_video", use_container_width=True):
                        db = SessionLocal()
                        set_mode(db, "video")
                        db.close()
                        st.session_state.page = "video"
                        st.rerun()


def bhoomi_header() -> None:
    st.markdown(
                        '<div class="bhoomi-header">'
                        f'<img src="{AVATAR_PATH.as_uri()}" alt="Bhoomi">'
                        '<div><strong>Bhoomi</strong><small>AI Interviewer · Live Session</small></div></div>',
                        unsafe_allow_html=True,
    )


def show_typing(seconds: float = 1.2) -> None:
    placeholder = st.empty()
    placeholder.caption("Bhoomi is typing...")
    time.sleep(seconds)
    placeholder.empty()


def append_message(role: str, text: str) -> None:
    st.session_state.messages.append({"role": role, "text": text})


def render_messages() -> None:
    for message in st.session_state.messages:
                        with st.chat_message(
                            "assistant" if message["role"] == "bhoomi" else "user",
                            avatar=str(AVATAR_PATH) if message["role"] == "bhoomi" else None,
                        ):
                            if message["role"] == "bhoomi":
                                st.caption("Bhoomi")
                            st.write(message["text"])


def submit_answer(db: Session, answer: str) -> dict:
    current = st.session_state.current_question
    service = InterviewService(db)
    answer_row = service.save_answer(
                        db.query(InterviewSession).filter(
                            InterviewSession.id == st.session_state.session_id
                        ).first(),
                        current["id"],
                        answer,
                        None,
    )
    session = db.query(InterviewSession).filter(
                        InterviewSession.id == st.session_state.session_id
    ).first()
    question = db.query(InterviewQuestion).filter(
                        InterviewQuestion.id == answer_row.question_id
    ).first()
    follow_up = ""
    if len(answer.strip()) > 20:
                        follow_up = LLMService().next_message(
                            question.question_text,
                            answer,
                            session.target_role,
                        )
    answered_ids = {
                        item.question_id
                        for item in db.query(InterviewAnswer).filter(
                            InterviewAnswer.session_id == st.session_state.session_id
                        ).all()
    }
    remaining = sorted(
                        [
                            item
                            for item in db.query(InterviewQuestion).filter(
                                InterviewQuestion.session_id == st.session_state.session_id
                            ).all()
                            if item.id not in answered_ids
                        ],
                        key=lambda item: item.sequence_number,
    )
    if remaining:
                        next_question = remaining[0]
                        return {
                            "completed": False,
                            "follow_up": follow_up or None,
                            "next_question": {
                                "id": next_question.id,
                                "sequence_number": next_question.sequence_number,
                                "question": next_question.question_text,
                            },
                        }
    session.status = "completed"
    db.commit()
    return {"completed": True, "follow_up": follow_up or None, "next_question": None}


def complete_interview(db: Session) -> None:
    session = db.query(InterviewSession).filter(
                        InterviewSession.id == st.session_state.session_id
    ).first()
    session.status = "completed"
    db.commit()
    try:
                        result = ScoringService(db).evaluate(session)
                        st.session_state.results = {
                            "overall_score": result.overall_score,
                            "category_scores": json.loads(result.category_scores_json),
                            "strengths": json.loads(result.strengths_json),
                            "improvements": json.loads(result.improvements_json),
                            "question_feedback": json.loads(result.question_feedback_json),
                            "recommendations": json.loads(result.recommendations_json),
                            "practice_note": "This score is approximate practice feedback, not a hiring decision or validated psychometric measurement.",
                        }
                        st.session_state.page = "results"
    except Exception as error:
                        st.error(f"Evaluation failed: {error}. Your answers are saved.")


def render_interview() -> None:
    bhoomi_header()
    db = SessionLocal()
    if not st.session_state.messages and st.session_state.current_question:
                        show_typing()
                        append_message("bhoomi", st.session_state.current_question["question"])
    render_messages()
    total = len(st.session_state.questions)
    sequence = (st.session_state.current_question or {}).get("sequence_number", 0)
    if total:
                        st.progress(min(sequence / total, 1.0))
                        st.caption(f"Question {sequence} of {total}")
    answer = st.chat_input("Type your answer here...")
    if answer:
                        append_message("user", answer)
                        try:
                            response = submit_answer(db, answer)
                            if response["follow_up"]:
                                show_typing()
                                append_message("bhoomi", response["follow_up"])
                            if response["completed"]:
                                complete_interview(db)
                            else:
                                st.session_state.current_question = response["next_question"]
                                show_typing()
                                append_message("bhoomi", response["next_question"]["question"])
                        except Exception as error:
                            st.error(str(error))
                        db.close()
                        st.rerun()
    c1, c2 = st.columns(2)
    if c1.button("End Interview", key="end_interview"):
                        complete_interview(db)
                        st.rerun()
    if c2.button("Use Text Mode", key="use_text"):
                        set_mode(db, "text")
    db.close()


def render_video() -> None:
    st.markdown("# Your interview starts here.")
    st.caption("Connect with your AI interviewer when you're ready.")
    consent = st.checkbox(
                        "I agree to share microphone audio and interview answers with Beyond Presence and Groq.",
                        key="video_consent",
    )
    if st.button("Start Beyond Presence video interview", key="video_start", type="primary", disabled=not consent):
                        db = SessionLocal()
                        try:
                            questions = [
                                item.question_text
                                for item in sorted(
                                    db.query(InterviewQuestion).filter(
                                        InterviewQuestion.session_id == st.session_state.session_id
                                    ).all(),
                                    key=lambda item: item.sequence_number,
                                )
                            ]
                            provider = ManagedAgentService()
                            session = db.query(InterviewSession).filter(
                                InterviewSession.id == st.session_state.session_id
                            ).first()
                            agent_id, external_api_id = provider.create_video_agent(
                                session.id,
                                session.target_role,
                                questions,
                            )
                            db.add(ManagedVideoSession(
                                session_id=session.id,
                                agent_id=agent_id,
                                external_api_id=external_api_id,
                                question_ids_json=json.dumps([
                                    item.id
                                    for item in sorted(
                                        db.query(InterviewQuestion).filter(
                                            InterviewQuestion.session_id == session.id
                                        ).all(),
                                        key=lambda item: item.sequence_number,
                                    )
                                ]),
                                status="active",
                            ))
                            session.status = "in_progress"
                            db.commit()
                            st.session_state.video_url = f"https://bey.chat/{agent_id}"
                        except Exception as error:
                            detail = getattr(error, "detail", None)
                            st.error(detail.get("message", str(error)) if isinstance(detail, dict) else str(error))
                        finally:
                            db.close()
    if st.session_state.video_url:
                        import streamlit.components.v1 as components
                        components.iframe(st.session_state.video_url, height=560, scrolling=True)
                        c1, c2 = st.columns(2)
                        if c1.button("I ended the call - save my answers", key="video_save"):
                            db = SessionLocal()
                            try:
                                provider = ManagedAgentService()
                                managed = db.query(ManagedVideoSession).filter(
                                    ManagedVideoSession.session_id == st.session_state.session_id
                                ).first()
                                conversation = provider.find_conversation(managed.agent_id)
                                if conversation and conversation.get("status", {}).get("type") == "completed":
                                    messages = provider.get_conversation_messages(conversation["id"])
                                    candidate_messages = [
                                        item["message"].strip()
                                        for item in messages
                                        if item.get("sender") == "user"
                                        and isinstance(item.get("message"), str)
                                    ]
                                    question_ids = json.loads(managed.question_ids_json)
                                    answered_ids = {
                                        item.question_id
                                        for item in db.query(InterviewAnswer).filter(
                                            InterviewAnswer.session_id == st.session_state.session_id
                                        ).all()
                                    }
                                    for question_id, answer_text in zip(question_ids, candidate_messages):
                                        if question_id not in answered_ids:
                                            db.add(InterviewAnswer(
                                                id=str(uuid.uuid4()),
                                                question_id=question_id,
                                                session_id=st.session_state.session_id,
                                                answer_text=answer_text[:10000],
                                            ))
                                    managed.status = "closed"
                                    managed.conversation_id = conversation["id"]
                                    db.commit()
                                    provider.close_video_session(managed.agent_id, managed.external_api_id)
                                    st.session_state.page = "interview"
                                    start_text_interview(db)
                                    st.rerun()
                                else:
                                    st.warning("End the call, then select this button again to save your answers.")
                            except Exception as error:
                                st.error(str(error))
                            finally:
                                db.close()
                        if c2.button("Use text interview instead", key="video_fallback"):
                            db = SessionLocal()
                            set_mode(db, "text")
                            start_text_interview(db)
                            db.close()
                            st.session_state.page = "interview"
                            st.rerun()


def render_results() -> None:
    results = st.session_state.results
    if not results:
        st.error("Results are not available yet.")
        return
    st.markdown('<p style="color:#2563EB;font-weight:800;">STEP 04 · YOUR SCORECARD</p>', unsafe_allow_html=True)
    st.markdown("# Your interview is complete.")
    st.metric("Overall practice score", f"{results['overall_score']:.1f} / 100")
    st.subheader("Performance breakdown")
    for name, value in results["category_scores"].items():
        label = name.replace("_", " ").title()
        if value["assessed"] and value["score"] is not None:
                            st.write(f"**{label}** - {value['score']:.0f}/100")
                            st.progress(float(value["score"]) / 100)
        else:
                            st.write(f"**{label}** - N/A")
    c1, c2 = st.columns(2)
    with c1:
        st.subheader("Strengths")
        for item in results["strengths"]:
                            st.write(f"- {item}")
    with c2:
        st.subheader("Areas to improve")
        for item in results["improvements"]:
                            st.write(f"- {item}")
    st.subheader("Question feedback")
    for index, item in enumerate(results["question_feedback"], 1):
        with st.expander(f"Question {index}: {item['question']}"):
                            st.write("**What went well**")
                            st.write("; ".join(item["worked"]) or "No specific strengths noted.")
                            st.write("**Could be improved**")
                            st.write("; ".join(item["missing"]) or "No specific gaps noted.")
                            st.write("**Suggested improvement**")
                            st.write(item["suggestion"])
    st.subheader("Suggested revision topics")
    for item in results["recommendations"]:
        st.write(f"- {item}")
    st.caption(results["practice_note"])
    report = json.dumps(results, indent=2, ensure_ascii=False)
    c1, c2, c3 = st.columns(3)
    c1.download_button("Download report", report, file_name="ai_interviewer_report.json", mime="application/json")
    if c2.button("Print report", key="results_print"):
        import streamlit.components.v1 as components
        components.html("<script>window.print()</script>", height=0)
    if c3.button("Delete session", key="results_delete", type="secondary"):
        db = SessionLocal()
        session = db.query(InterviewSession).filter(
                            InterviewSession.id == st.session_state.session_id,
                            InterviewSession.owner_id == current_principal().id,
        ).first()
        if session:
                            from app.api.routes.sessions import delete_session
                            delete_session(session.id, db, current_principal())
        db.close()
        reset_session_state()
        st.session_state.page = "candidate"
        st.rerun()


def prepare_demo(db: Session, uploaded=None) -> bool:
    session = db.query(InterviewSession).filter(
        InterviewSession.id == st.session_state.session_id
    ).first()
    analysis = {
        "professional_summary": "",
        "skills": [],
        "education": [],
        "experience": [],
        "projects": [],
        "unclear_items": [],
    }
    if uploaded is not None:
        text, data = extract_pdf(uploaded)
        resume = ResumeService(db).store_resume(
                            session.id,
                            uploaded.name,
                            text,
                            data,
        )
        analysis = ResumeService(db).analyse_resume(
                            resume,
                            session.target_role,
                            session.experience_level,
        )
    questions = InterviewService(db).prepare(session, analysis)
    st.session_state.analysis = analysis
    st.session_state.questions = [
        {
                            "id": question.id,
                            "sequence_number": question.sequence_number,
                            "question": question.question_text,
        }
        for question in sorted(questions, key=lambda item: item.sequence_number)
    ]
    return True


def render_demo() -> None:
    bhoomi_header()
    render_messages()
    stage = st.session_state.demo_stage
    if stage == "name":
        if not st.session_state.messages:
                            show_typing()
                            append_message(
                                "bhoomi",
                                "Hi there! I'm Bhoomi, your AI Interviewer. I'm excited to help you practise for your next interview.\n\nFirst, what should I call you?",
                            )
                            st.rerun()
        answer = st.chat_input("Type your name...")
        if answer:
                            append_message("user", answer)
                            st.session_state.demo_name = answer.strip()
                            st.session_state.demo_stage = "role"
                            show_typing()
                            append_message("bhoomi", f"Lovely to meet you, {st.session_state.demo_name}! Which job role are you preparing for?")
                            st.rerun()
    elif stage == "role":
        answer = st.chat_input("e.g. Python Developer")
        if answer:
                            append_message("user", answer)
                            role = answer.strip()
                            st.session_state.demo_role = role
                            db = SessionLocal()
                            session = InterviewSession(
                                owner_id=current_principal().id,
                                candidate_name=st.session_state.demo_name,
                                target_role=role,
                                experience_level="Fresher",
                                interview_focus="Mixed",
                                status="created",
                            )
                            db.add(session)
                            db.commit()
                            db.refresh(session)
                            st.session_state.session_id = session.id
                            db.close()
                            st.session_state.demo_stage = "resume"
                            show_typing()
                            append_message(
                                "bhoomi",
                                f"That's a good choice. I'll tailor our practice around the {role} role.\n\nWould you like to upload your resume? This step is optional.",
                            )
                            st.rerun()
    elif stage == "resume":
        c1, c2 = st.columns(2)
        uploaded = c1.file_uploader("Upload Resume", type=["pdf"], key="demo_resume")
        if c2.button("Skip for Now", key="demo_skip", use_container_width=True):
                            db = SessionLocal()
                            try:
                                prepare_demo(db)
                                show_typing()
                                append_message("bhoomi", "No problem! We can continue without a resume. I'll use your selected job role to prepare our practice session.")
                                st.session_state.demo_stage = "ready"
                            except Exception as error:
                                st.error(str(error))
                            finally:
                                db.close()
                            st.rerun()
        if uploaded and c1.button("Upload & Analyse", key="demo_analyse", type="primary"):
                            db = SessionLocal()
                            try:
                                prepare_demo(db, uploaded)
                                show_typing()
                                append_message("bhoomi", "Thanks! I've reviewed your resume and now have a better understanding of your background.")
                                st.session_state.demo_stage = "ready"
                            except Exception as error:
                                st.error(str(error))
                            finally:
                                db.close()
                            st.rerun()
    elif stage == "ready":
        if st.button("Start Demo Interview", key="demo_start", type="primary"):
                            db = SessionLocal()
                            set_mode(db, "text")
                            start_text_interview(db)
                            db.close()
                            st.session_state.demo_stage = "interview"
                            st.rerun()
    elif stage == "interview":
        render_interview()


Base.metadata.create_all(bind=engine)
migrate_interview_session_owner()
load_css()
init_state()
app_header()

page = st.session_state.page
if page == "landing":
    render_landing()
elif page in ("login", "signup"):
    render_auth(page)
elif page == "candidate":
    render_candidate()
elif page == "resume":
    render_resume()
elif page == "review":
    render_review()
elif page == "mode":
    render_mode()
elif page == "interview":
    render_interview()
elif page == "video":
    render_video()
elif page == "results":
    render_results()
elif page == "demo":
    render_demo()
