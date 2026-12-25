import uuid
from datetime import timedelta
from ipaddress import ip_address, ip_network
from typing import NoReturn

from fastapi import APIRouter, HTTPException, Request, Response, status

from app.auth import rate_limit
from app.auth.rate_limit import RateLimiter
from app.auth.tokens import issue_token
from app.config import get_auth_settings
from app.db import DbSession
from app.schemas.user import EvalProfile, LoginRequest, SignupRequest, TokenResponse
from app.services import users

router = APIRouter(prefix="/api", tags=["auth"])


def _client_address(request: Request) -> str:
    """Who to count an attempt against. IPv6 users own a whole /64 block, so that counts as one."""
    direct = request.client.host if request.client else "unknown"
    name = get_auth_settings().client_ip_header
    try:
        address = ip_address(request.headers.get(name, "") if name else direct)
    except ValueError:
        return direct
    return str(ip_network((address, 64), strict=False)) if address.version == 6 else str(address)


DEMO_DOMAINS = ("example.com", "example.net", "example.org")  # reserved, nobody can own them


def _refuse_real_email(email: str) -> None:
    if get_auth_settings().demo_emails_only and email.rpartition("@")[2] not in DEMO_DOMAINS:
        text = "This is a public demo. Make up an address that ends in @example.com."
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            [{"type": "demo_email", "loc": ["body", "email"], "msg": text}],
        )


def _enforce(limiter: RateLimiter, key: str) -> None:
    if not limiter.allow(key):
        _too_many()


def _too_many() -> NoReturn:
    raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Too many attempts. Try again later.")


def _token_response(response: Response, user_id: uuid.UUID, minutes: int) -> TokenResponse:
    response.headers["Cache-Control"] = "no-store"
    return TokenResponse(token=issue_token(user_id, timedelta(minutes=minutes)))


@router.post("/auth/signup", status_code=status.HTTP_201_CREATED)
def signup(
    body: SignupRequest, request: Request, response: Response, session: DbSession
) -> TokenResponse:
    _enforce(rate_limit.signups, _client_address(request))
    _refuse_real_email(body.email)
    try:
        user_id = users.register(session, body.email, body.password, body.profile)
    except users.EmailTaken:
        raise HTTPException(
            status.HTTP_409_CONFLICT, "An account with this email already exists"
        ) from None
    return _token_response(response, user_id, get_auth_settings().jwt_expire_minutes)


@router.post("/auth/login")
def login(
    body: LoginRequest, request: Request, response: Response, session: DbSession
) -> TokenResponse:
    address = _client_address(request)
    if not rate_limit.login_addresses.has_room(address):
        _too_many()
    key = f"{address} {body.email}"
    _enforce(rate_limit.login_attempts, key)
    user_id = users.authenticate(session, body.email, body.password)
    if user_id is None:
        # Only failures count here, so that people behind one address are not locked out.
        rate_limit.login_addresses.allow(address)
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Incorrect email or password")
    rate_limit.login_attempts.clear(key)
    return _token_response(response, user_id, get_auth_settings().jwt_expire_minutes)


@router.post("/eval/token")
def eval_token(
    body: EvalProfile, request: Request, response: Response, session: DbSession
) -> TokenResponse:
    """Official test contract: create a fresh user with this profile and return its token."""
    _enforce(rate_limit.eval_tokens, _client_address(request))
    user_id = users.create_eval_user(session, body)
    return _token_response(response, user_id, get_auth_settings().eval_token_expire_minutes)
