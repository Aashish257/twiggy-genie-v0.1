from typing import Annotated

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.auth.tokens import InvalidToken, read_token
from app.db import DbSession
from app.models import User

_bearer = HTTPBearer(auto_error=False)
SESSION_COOKIE = "twiggy_session"
# Other websites cannot add this header without permission, which this API never gives. So a
# request that has it, together with the cookie, comes from our own pages.
APP_HEADER = "X-Twiggy-App"


def _token(
    request: Request,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
) -> str | None:
    """API and MCP clients send a bearer token. The web app has it in a cookie that scripts
    cannot read."""
    if credentials is not None:
        return credentials.credentials
    return request.cookies.get(SESSION_COOKIE) if APP_HEADER in request.headers else None


Token = Annotated[str | None, Depends(_token)]


def get_current_user(session: DbSession, token: Token) -> User:
    """The only source of user identity. Never take a user ID from request data."""
    user = None
    if token is not None:
        try:
            user = session.get(User, read_token(token))
        except InvalidToken:
            pass
    if user is None:
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED,
            "Missing, invalid or expired token",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]


def get_bearer_token(_: CurrentUser, token: Token) -> str:
    """The signed-in user's own token, already checked, for calling MCP as that user."""
    return token


BearerToken = Annotated[str, Depends(get_bearer_token)]
