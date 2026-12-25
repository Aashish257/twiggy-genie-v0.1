import uuid
from datetime import UTC, datetime, timedelta

import jwt

from app.config import get_auth_settings

ALGORITHM = "HS256"
AUDIENCE = "twiggy-genie"


class InvalidToken(Exception):
    pass


def _key() -> str:
    return get_auth_settings().jwt_secret.get_secret_value()


def issue_token(user_id: uuid.UUID, lifetime: timedelta) -> str:
    now = datetime.now(UTC)
    claims = {"sub": str(user_id), "aud": AUDIENCE, "iat": now, "exp": now + lifetime}
    return jwt.encode(claims, _key(), algorithm=ALGORITHM)


def read_token(token: str) -> uuid.UUID:
    """Return the user ID from a valid token. The caller must check the user still exists."""
    try:
        claims = jwt.decode(
            token,
            _key(),
            algorithms=[ALGORITHM],
            audience=AUDIENCE,
            options={"require": ["sub", "aud", "iat", "exp"]},
        )
        return uuid.UUID(claims["sub"])
    except (jwt.InvalidTokenError, ValueError) as error:
        raise InvalidToken from error
