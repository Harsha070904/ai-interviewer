# AI Interviewer

AI Interviewer is a resume-aware mock interview web application built with FastAPI, SQLite, SQLAlchemy, Groq, pypdf, HTML, CSS, and JavaScript.

## Features

- Candidate session creation and validation
- Private PDF resume upload and text extraction
- Structured resume review
- Resume- and role-aware text interview
- Fixed interview plan with contextual follow-up support
- Transparent weighted scoring and per-question feedback
- Beyond Presence Managed Agent video interviews using Groq as the external LLM, with saved transcripts and text fallback
- Session deletion and result printing

## Setup

```bash
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env
uvicorn app.main:app --reload
```

Open `http://127.0.0.1:8000`.

## Video interview setup

Video mode uses Beyond Presence Managed Agents for the hosted call, avatar, speech recognition, and speech synthesis. Groq handles the interview responses through its OpenAI-compatible API. No LiveKit project or separate video worker is required.

Add these settings to `.env`:

```text
GROQ_API_KEY=your_groq_api_key
GROQ_MODEL=openai/gpt-oss-120b
BEYOND_PRESENCE_API_KEY=your_beyond_presence_api_key
# Optional: leave blank to use the stock Nelly avatar.
BEYOND_PRESENCE_AVATAR_ID=
```

`BEYOND_PRESENCE_API_URL` is optional and defaults to `https://api.bey.dev`. Keep both API keys in `.env`; they are sent only from the server to their providers. The app creates a temporary Beyond Presence external-LLM configuration and Managed Agent for each video interview, then attempts to remove those resources after transcript sync or session deletion. The API key values are never sent to the browser.

```powershell
.venv\Scripts\activate
uvicorn app.main:app --reload
```

In the browser, choose Video interview and agree to the microphone/data notice. Beyond Presence displays the call interface inside the app. Its interface may request camera access in addition to microphone access; only allow camera access if you are comfortable sharing it. End the call using its controls, then select **I ended the call — save my answers** to retrieve the transcript and continue to scoring.

Beyond Presence documents that conversation transcripts, user audio, LLM prompts, and responses may be stored unless Zero Data Retention is enabled for the account. The app retrieves the transcript and stores answers locally. Deleting an app session removes its local data and attempts to remove the temporary agent/configuration, but Beyond Presence's documented API does not provide a conversation-delete endpoint, so it cannot remove an already stored provider-side transcript. See the [Beyond Presence privacy documentation](https://docs.bey.dev/production/privacy).

## Configuration

Set `GROQ_API_KEY` and `GROQ_MODEL` for live AI analysis, question generation, and scoring. Without Groq credentials, the app runs in a deterministic local fallback mode for development and testing.

For video mode, set both `BEYOND_PRESENCE_API_KEY` and `GROQ_API_KEY`. Video requires Beyond Presence Managed Agent access and an account plan with available usage. A custom avatar ID is optional; the stock Nelly avatar is used if it is blank. If Beyond Presence reports a plan, quota, or credential problem, use text mode or check the provider account; video availability cannot be verified without making a real provider call.

## API

Versioned API documentation is available at `http://127.0.0.1:8000/docs`.

Main flow:

1. `POST /api/v1/sessions`
2. `POST /api/v1/sessions/{session_id}/resume`
3. `POST /api/v1/sessions/{session_id}/prepare`
4. `POST /api/v1/sessions/{session_id}/mode`
5. `POST /api/v1/sessions/{session_id}/start`
6. `POST /api/v1/sessions/{session_id}/messages`
7. `POST /api/v1/sessions/{session_id}/complete`
8. `GET /api/v1/sessions/{session_id}/results`

Use `DELETE /api/v1/sessions/{session_id}` to remove associated data.

## Tests

```bash
pytest -q
```

## Streamlit entry point

The native Streamlit entry point is [streamlit_app.py](streamlit_app.py). It reuses
the existing SQLAlchemy models and interview, resume, Groq, scoring, and Beyond
Presence services. The existing FastAPI entry point remains at
[app/main.py](app/main.py).

```powershell
pip install -r requirements.txt
streamlit run streamlit_app.py
```

For Streamlit Community Cloud, set the repository main file to
`streamlit_app.py` and configure provider credentials in App Settings → Secrets.
The secret names are listed in [.streamlit/secrets.toml.example](.streamlit/secrets.toml.example).
