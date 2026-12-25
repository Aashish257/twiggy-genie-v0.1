import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta

import jwt
import pytest
from argon2.exceptions import VerificationError
from pydantic import ValidationError

from app.auth import passwords
from app.auth.passwords import hash_password, verify_password
from app.auth.rate_limit import RateLimiter
from app.auth.tokens import AUDIENCE, InvalidToken, issue_token, read_token
from app.config import AuthSettings, get_auth_settings
from app.schemas.user import EvalProfile, ProfileCreate


def test_passwords_are_salted_argon2id():
    first, second = hash_password("correct horse"), hash_password("correct horse")

    assert first.startswith("$argon2id$")
    assert first != second
    assert verify_password(first, "correct horse")
    assert not verify_password(first, "Correct horse")


def test_a_missing_hash_never_matches():
    assert not verify_password(None, "")
    assert not verify_password(None, "anything")


def test_token_round_trip():
    user_id = uuid.uuid4()
    assert read_token(issue_token(user_id, timedelta(minutes=1))) == user_id


def signed(key=None, algorithm="HS256", **changes) -> str:
    now = datetime.now(UTC)
    claims = {"sub": str(uuid.uuid4()), "aud": AUDIENCE, "iat": now,
              "exp": now + timedelta(minutes=5)} | changes
    claims = {name: value for name, value in claims.items() if value is not None}
    if key is None:
        key = get_auth_settings().jwt_secret.get_secret_value()
    return jwt.encode(claims, key, algorithm=algorithm)


def test_the_helper_makes_valid_tokens():
    read_token(signed())


@pytest.mark.parametrize(
    "make_token",
    [
        lambda: "",
        lambda: "not-a-token",
        lambda: signed(key="another-secret-that-is-long-enough-for-hs256"),
        lambda: signed(key="", algorithm="none"),
        lambda: signed(algorithm="HS512", key="x" * 64),
        lambda: signed(exp=datetime.now(UTC) - timedelta(seconds=1)),
        lambda: signed(exp=None),
        lambda: signed(sub=None),
        lambda: signed(sub="R001"),
        lambda: signed(aud="another-service"),
        lambda: signed(aud=None),
    ],
    ids=["empty", "garbage", "wrong-key", "alg-none", "wrong-alg", "expired", "no-expiry",
         "no-subject", "subject-not-uuid", "wrong-audience", "no-audience"],
)
def test_bad_tokens_are_rejected(make_token):
    with pytest.raises(InvalidToken):
        read_token(make_token())


def test_tampered_token_is_rejected():
    header, _, signature = signed().split(".")
    payload = signed(sub=str(uuid.uuid4())).split(".")[1]
    with pytest.raises(InvalidToken):
        read_token(f"{header}.{payload}.{signature}")


def test_a_short_jwt_secret_is_refused_without_printing_it():
    with pytest.raises(ValidationError) as error:
        AuthSettings(jwt_secret="too-short-secret")
    assert "too-short-secret" not in str(error.value)


def test_rate_limiter_blocks_then_recovers():
    now = [0.0]
    limiter = RateLimiter(limit=2, window_seconds=60, clock=lambda: now[0])

    assert [limiter.allow("a"), limiter.allow("a"), limiter.allow("a")] == [True, True, False]
    assert limiter.allow("b")
    now[0] = 61
    assert limiter.allow("a")


def test_rate_limiter_forgets_old_keys():
    now = [0.0]
    limiter = RateLimiter(limit=2, window_seconds=60, clock=lambda: now[0], max_keys=3)
    for key in "abc":
        limiter.allow(key)
    now[0] = 61
    limiter.allow("d")
    assert len(limiter) == 1


@pytest.mark.parametrize(
    ("given", "stored"),
    [
        (["Peanut"], ["peanut"]),
        (["peanuts", "peanut"], ["peanut"]),
        (["Tree Nuts", "tree-nut"], ["tree_nut"]),
        ([" soy ", "EGGS"], ["egg", "soy"]),
    ],
)
def test_allergen_spellings_are_normalized(given, stored):
    assert EvalProfile(diet="veg", city="Mumbai", allergens=given).allergens == stored


def test_diet_and_city_spellings_are_normalized():
    profile = EvalProfile(diet="Non-Veg", city=" bangalore ")
    assert (profile.diet, profile.city) == ("nonveg", "Bengaluru")


@pytest.mark.parametrize(
    "change",
    [
        {"diet": "vegan"}, {"diet": None}, {"city": "Atlantis"}, {"allergens": ["sesame"]},
        {"allergens": "peanut"}, {"allergens": None}, {"default_budget": 0}, {"default_budget": -5},
        {"default_budget": True}, {"default_budget": 10**12}, {"default_budget": 99.5},
        {"lat": 19.0}, {"lng": 72.8}, {"lat": 91, "lng": 72.8}, {"lat": float("nan"), "lng": 72.8},
        {"address": "   "}, {"address": "x" * 501}, {"address": "bad\x00byte"}, {"version": 9},
        {"user_id": "someone-else"},
    ],
    ids=str,
)
def test_invalid_profiles_are_rejected(change):
    with pytest.raises(ValidationError):
        ProfileCreate(**({"diet": "veg", "city": "Mumbai"} | change))


def test_few_passwords_are_checked_at_once(monkeypatch):
    """Each takes 19 MiB, and many at once would fill a small server."""
    lock, running, most = threading.Lock(), 0, 0

    class Slow:
        def verify(self, *_):
            nonlocal running, most
            with lock:
                running += 1
                most = max(most, running)
            time.sleep(0.02)
            with lock:
                running -= 1
            raise VerificationError  # must free the place as well

        hash = verify

    monkeypatch.setattr(passwords, "_hasher", Slow())
    with ThreadPoolExecutor(12) as pool:
        assert not any(pool.map(lambda _: passwords.verify_password("x", "y"), range(12)))
    assert most == 2
