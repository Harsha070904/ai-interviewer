from dataclasses import dataclass
from datetime import datetime

from fastapi import Depends, HTTPException, Request
from sqlalchemy.orm import Session

from app.db.database import get_db
from app.models.login_session import LoginSession
from app.models.user import UserAccount
from app.core.security import hash_login_token


AUTH_COOKIE_NAME = "ai_interviewer_session"


@dataclass(frozen=True)
class AuthPrincipal:
    id: str
    user_id: str | None
    is_demo: bool
    email: str | None
    full_name: str


def get_optional_principal(
    request: Request,
    db: Session = Depends(get_db),
) -> AuthPrincipal | None:
    token = request.cookies.get(AUTH_COOKIE_NAME)
    if not token:
        return None

    login_session = db.query(LoginSession).filter(
        LoginSession.token_hash == hash_login_token(token)
    ).first()
    if not login_session or login_session.expires_at <= datetime.utcnow():
        return None

    if login_session.is_demo:
        return AuthPrincipal(
            id=login_session.principal_id,
            user_id=None,
            is_demo=True,
            email=None,
            full_name="Demo session",
        )

    user = db.query(UserAccount).filter(UserAccount.id == login_session.user_id).first()
    if not user:
        return None
    return AuthPrincipal(
        id=user.id,
        user_id=user.id,
        is_demo=False,
        email=user.email,
        full_name=user.full_name,
    )


def get_current_principal(
    principal: AuthPrincipal | None = Depends(get_optional_principal),
) -> AuthPrincipal:
    if not principal:
        raise HTTPException(status_code=401, detail={
            "code": "AUTHENTICATION_REQUIRED",
            "message": "Sign in or try the demo to continue.",
        })
    return principal
