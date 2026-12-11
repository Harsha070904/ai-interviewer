import uuid
from datetime import datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.auth import AUTH_COOKIE_NAME, AuthPrincipal, get_optional_principal
from app.core.config import get_settings
from app.core.security import hash_login_token, hash_password, new_login_token, verify_password
from app.db.database import get_db
from app.models.login_session import LoginSession
from app.models.user import UserAccount
from app.schemas.auth import LoginRequest, SignupRequest


router = APIRouter(prefix="/auth", tags=["authentication"])
ACCOUNT_SESSION_DAYS = 14
DEMO_SESSION_HOURS = 12
COOKIE_PATH = "/"
DUMMY_PASSWORD_HASH = hash_password("not-a-real-account-password")


def _set_auth_cookie(response: Response, token: str, max_age: int) -> None:
    response.set_cookie(
        key=AUTH_COOKIE_NAME,
        value=token,
        max_age=max_age,
        httponly=True,
        secure=get_settings().app_env.lower() == "production",
        samesite="lax",
        path=COOKIE_PATH,
    )


def _issue_session(
    db: Session,
    response: Response,
    *,
    principal_id: str,
    user_id: str | None,
    is_demo: bool,
) -> None:
    duration = timedelta(hours=DEMO_SESSION_HOURS) if is_demo else timedelta(days=ACCOUNT_SESSION_DAYS)
    token = new_login_token()
    db.add(LoginSession(
        token_hash=hash_login_token(token),
        principal_id=principal_id,
        user_id=user_id,
        is_demo=is_demo,
        expires_at=datetime.utcnow() + duration,
    ))
    db.commit()
    _set_auth_cookie(response, token, int(duration.total_seconds()))


def _account_response(user: UserAccount) -> dict:
    return {
        "authenticated": True,
        "demo": False,
        "user": {"id": user.id, "full_name": user.full_name, "email": user.email},
    }


@router.post("/signup", status_code=201)
def signup(
    payload: SignupRequest,
    response: Response,
    db: Session = Depends(get_db),
):
    if db.query(UserAccount.id).filter(UserAccount.email == payload.email).first():
        raise HTTPException(status_code=409, detail={
            "code": "EMAIL_ALREADY_REGISTERED",
            "message": "An account with this email already exists. Sign in instead.",
        })
    user = UserAccount(
        full_name=payload.full_name,
        email=payload.email,
        password_hash=hash_password(payload.password),
    )
    db.add(user)
    try:
        db.flush()
        _issue_session(db, response, principal_id=user.id, user_id=user.id, is_demo=False)
        db.refresh(user)
    except IntegrityError as error:
        db.rollback()
        raise HTTPException(status_code=409, detail={
            "code": "EMAIL_ALREADY_REGISTERED",
            "message": "An account with this email already exists. Sign in instead.",
        }) from error
    return _account_response(user)


@router.post("/login")
def login(
    payload: LoginRequest,
    response: Response,
    db: Session = Depends(get_db),
):
    user = db.query(UserAccount).filter(UserAccount.email == payload.email).first()
    valid_password = verify_password(
        payload.password,
        user.password_hash if user else DUMMY_PASSWORD_HASH,
    )
    if not user or not valid_password:
        raise HTTPException(status_code=401, detail={
            "code": "INVALID_CREDENTIALS",
            "message": "Email or password is incorrect.",
        })
    _issue_session(db, response, principal_id=user.id, user_id=user.id, is_demo=False)
    return _account_response(user)


@router.post("/demo")
def start_demo(response: Response, db: Session = Depends(get_db)):
    db.query(LoginSession).filter(LoginSession.expires_at <= datetime.utcnow()).delete()
    principal_id = str(uuid.uuid4())
    _issue_session(db, response, principal_id=principal_id, user_id=None, is_demo=True)
    return {"authenticated": True, "demo": True, "user": {"full_name": "Demo session"}}


@router.get("/me")
def current_account(
    principal: AuthPrincipal | None = Depends(get_optional_principal),
):
    if principal is None:
        return {"authenticated": False, "demo": False, "user": None}
    return {
        "authenticated": True,
        "demo": principal.is_demo,
        "user": {
            "id": principal.user_id or principal.id,
            "full_name": principal.full_name,
            "email": principal.email,
        },
    }


@router.post("/logout")
def logout(request: Request, response: Response, db: Session = Depends(get_db)):
    token = request.cookies.get(AUTH_COOKIE_NAME)
    if token:
        db.query(LoginSession).filter(
            LoginSession.token_hash == hash_login_token(token)
        ).delete()
        db.commit()
    response.delete_cookie(
        AUTH_COOKIE_NAME,
        httponly=True,
        secure=get_settings().app_env.lower() == "production",
        samesite="lax",
        path=COOKIE_PATH,
    )
    return {"logged_out": True}
