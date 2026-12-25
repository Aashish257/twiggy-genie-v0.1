"""Sign-in for the web app. The token goes into a cookie that page scripts cannot read."""

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status

from app.api import auth
from app.auth.dependencies import APP_HEADER, SESSION_COOKIE, Token, get_current_user
from app.config import get_auth_settings
from app.db import DbSession
from app.schemas.user import LoginRequest, ProfileOut, SessionOut, SignupRequest
from app.services import users


def _from_our_pages(request: Request) -> None:
    """Stops another website from signing a visitor in or out."""
    if APP_HEADER not in request.headers:
        raise HTTPException(status.HTTP_403_FORBIDDEN, f"The {APP_HEADER} header is missing")


router = APIRouter(prefix="/api/session", tags=["session"], dependencies=[Depends(_from_our_pages)])

_COOKIE = {"key": SESSION_COOKIE, "path": "/api", "httponly": True, "samesite": "strict"}


def _set_cookie(response: Response, token: str) -> None:
    settings = get_auth_settings()
    response.set_cookie(
        **_COOKIE,
        value=token,
        max_age=settings.jwt_expire_minutes * 60,
        secure=settings.session_cookie_secure,
    )


@router.get("")
def read_session(session: DbSession, token: Token) -> SessionOut:
    """Who is signed in, if anyone. Not being signed in is a normal answer here, not an error."""
    try:
        user = get_current_user(session, token)
    except HTTPException:
        return SessionOut(profile=None)
    return SessionOut(profile=ProfileOut.model_validate(users.get_profile(session, user.id)))


@router.post("", status_code=status.HTTP_204_NO_CONTENT)
def sign_in(body: LoginRequest, request: Request, response: Response, session: DbSession) -> None:
    _set_cookie(response, auth.login(body, request, response, session).token)


@router.post("/signup", status_code=status.HTTP_204_NO_CONTENT)
def sign_up(body: SignupRequest, request: Request, response: Response, session: DbSession) -> None:
    _set_cookie(response, auth.signup(body, request, response, session).token)


@router.delete("", status_code=status.HTTP_204_NO_CONTENT)
def sign_out(response: Response) -> None:
    response.delete_cookie(**_COOKIE, secure=get_auth_settings().session_cookie_secure)
