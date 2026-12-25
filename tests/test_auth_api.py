import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.auth.tokens import issue_token, read_token
from app.main import app
from app.models import Profile, User

PASSWORD = "correct horse battery"
PROFILE = {"diet": "veg", "city": "Mumbai", "allergens": ["peanut"], "default_budget": 500}


def signup(client, email="asha@example.com", password=PASSWORD, **profile):
    return client.post(
        "/api/auth/signup",
        json={"email": email, "password": password, "profile": PROFILE | profile},
    )


def bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def auth(client):
    return bearer(signup(client).json()["token"])


# Sign up


def test_signup_creates_a_user_with_a_profile(client, session):
    response = signup(client, address="1 Marine Drive", lat=18.94, lng=72.82)

    assert response.status_code == 201
    assert set(response.json()) == {"token"}
    assert response.headers["cache-control"] == "no-store"
    assert client.get("/api/profile", headers=bearer(response.json()["token"])).json() == {
        "diet": "veg", "allergens": ["peanut"], "city": "Mumbai", "address": "1 Marine Drive",
        "lat": 18.94, "lng": 72.82, "default_budget": 500, "remember_orders": False,
        "version": 1,
    }
    stored = session.scalar(select(User.password_hash).where(User.email == "asha@example.com"))
    assert stored.startswith("$argon2id$")


def test_signup_rejects_an_email_already_in_use_whatever_its_case(client, session):
    signup(client)
    response = signup(client, email="ASHA@Example.com")

    assert response.status_code == 409
    assert session.scalar(select(func.count()).select_from(User)) == 1


@pytest.mark.parametrize(
    "change",
    [
        {"email": "not-an-email"}, {"email": "a@b.com\x00"}, {"email": "İ@example.com"},
        {"password": "short"}, {"password": "x" * 129}, {"password": None},
        {"profile": None}, {"profile": {"city": "Mumbai"}}, {"is_admin": True},
    ],
    ids=str,
)
def test_signup_rejects_invalid_input(client, session, change):
    body = {"email": "asha@example.com", "password": PASSWORD, "profile": PROFILE} | change
    assert client.post("/api/auth/signup", json=body).status_code == 422
    assert session.scalar(select(func.count()).select_from(User)) == 0


def test_validation_errors_do_not_repeat_the_input(client):
    response = signup(client, password="hunter2")
    assert response.status_code == 422
    assert "hunter2" not in response.text
    assert response.json()["detail"][0]["loc"] == ["body", "password"]


def test_unpaired_surrogate_is_a_normal_validation_error(client):
    response = client.post(
        "/api/auth/login",
        content=b'{"email": "a@example.com", "password": "\\ud800aaaaaaaa"}',
        headers={"Content-Type": "application/json"},
    )
    assert response.status_code == 422


# Log in


def test_login_accepts_the_right_password_and_any_email_case(client):
    user_id = read_token(signup(client).json()["token"])
    response = client.post(
        "/api/auth/login", json={"email": "Asha@EXAMPLE.com", "password": PASSWORD}
    )
    assert response.status_code == 200
    assert read_token(response.json()["token"]) == user_id


def test_login_failures_look_the_same_for_known_and_unknown_emails(client):
    signup(client)
    wrong = client.post("/api/auth/login", json={"email": "asha@example.com", "password": "wrong"})
    unknown = client.post("/api/auth/login", json={"email": "no@example.com", "password": "wrong"})

    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json() == unknown.json()


def test_repeated_login_attempts_are_limited_per_account(client):
    signup(client)
    signup(client, email="ravi@example.com")
    attempt = {"email": "asha@example.com", "password": "wrong"}
    codes = [client.post("/api/auth/login", json=attempt).status_code for _ in range(11)]

    assert codes == [401] * 10 + [429]
    other = {"email": "ravi@example.com", "password": PASSWORD}
    assert client.post("/api/auth/login", json=other).status_code == 200


def test_successful_logins_do_not_use_up_the_limit(client):
    signup(client)
    login = {"email": "asha@example.com", "password": PASSWORD}
    codes = {client.post("/api/auth/login", json=login).status_code for _ in range(12)}
    assert codes == {200}


# Access control


@pytest.mark.parametrize("headers", [{}, {"Authorization": "Basic YTpi"}, bearer("garbage")])
@pytest.mark.parametrize("method", ["GET", "PATCH"])
def test_profile_needs_a_valid_token(client, method, headers):
    response = client.request(method, "/api/profile", headers=headers, json={})
    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"


def test_expired_tokens_and_deleted_users_are_refused(client, session):
    user_id = read_token(signup(client).json()["token"])
    expired = issue_token(user_id, timedelta(seconds=-1))
    assert client.get("/api/profile", headers=bearer(expired)).status_code == 401

    valid = issue_token(user_id, timedelta(minutes=1))
    assert client.get("/api/profile", headers=bearer(valid)).status_code == 200
    session.execute(delete(User).where(User.id == user_id))
    session.commit()
    assert client.get("/api/profile", headers=bearer(valid)).status_code == 401


def test_users_only_reach_their_own_profile(client, auth):
    other = bearer(signup(client, email="ravi@example.com", diet="nonveg").json()["token"])

    client.patch("/api/profile", headers=other, json={"city": "Delhi"})

    assert client.get("/api/profile", headers=auth).json()["city"] == "Mumbai"
    assert client.get("/api/profile", headers=other).json()["city"] == "Delhi"


# Profile


def test_partial_update_keeps_other_fields_and_raises_the_version(client, auth):
    body = client.patch(
        "/api/profile", headers=auth, json={"diet": "jain", "allergens": ["Soy", "dairy"]}
    ).json()
    assert (body["diet"], body["allergens"], body["version"]) == ("jain", ["dairy", "soy"], 2)
    assert (body["city"], body["default_budget"]) == ("Mumbai", 500)


@pytest.mark.parametrize("change", [{}, {"diet": "veg"}, {"allergens": ["peanuts"]}])
def test_an_update_that_changes_nothing_keeps_the_version(client, auth, change):
    response = client.patch("/api/profile", headers=auth, json=change)
    assert (response.status_code, response.json()["version"]) == (200, 1)


def test_optional_fields_can_be_cleared(client, auth):
    body = client.patch(
        "/api/profile", headers=auth, json={"default_budget": None, "allergens": []}
    ).json()
    assert (body["default_budget"], body["allergens"]) == (None, [])


@pytest.mark.parametrize(
    "change",
    [
        {"diet": None}, {"city": None}, {"allergens": None}, {"allergens": ["sesame"]},
        {"lat": 19.0}, {"lat": 19.0, "lng": None}, {"version": 1}, {"user_id": str(uuid.uuid4())},
    ],
    ids=str,
)
def test_invalid_updates_change_nothing(client, auth, change):
    before = client.get("/api/profile", headers=auth).json()
    response = client.patch("/api/profile", headers=auth, json={"diet": "jain"} | change)
    assert response.status_code == 422
    assert client.get("/api/profile", headers=auth).json() == before


def test_location_details_never_outlive_the_place_they_describe(client, auth):
    home = {"address": "1 Marine Drive", "lat": 18.94, "lng": 72.82}
    client.patch("/api/profile", headers=auth, json=home)

    moved = client.patch("/api/profile", headers=auth, json={"address": "2 Hill Road"}).json()
    assert (moved["address"], moved["lat"], moved["lng"]) == ("2 Hill Road", None, None)

    client.patch("/api/profile", headers=auth, json=home)
    new_city = client.patch("/api/profile", headers=auth, json={"city": "Delhi"}).json()
    assert (new_city["address"], new_city["lat"], new_city["lng"]) == (None, None, None)


@pytest.mark.parametrize("change", [{"lat": None}, {"lng": None}])
def test_one_coordinate_cannot_be_cleared_alone(client, auth, change):
    client.patch("/api/profile", headers=auth, json={"lat": 18.94, "lng": 72.82})
    assert client.patch("/api/profile", headers=auth, json=change).status_code == 422

    both = client.patch("/api/profile", headers=auth, json={"lat": None, "lng": None})
    assert (both.status_code, both.json()["lat"], both.json()["lng"]) == (200, None, None)


# Evaluation tokens


@pytest.mark.parametrize("diet", ["veg", "jain", "eggetarian", "nonveg"])
def test_eval_token_follows_the_official_contract(client, diet):
    response = client.post(
        "/api/eval/token",
        json={"diet": diet, "allergens": ["peanut"], "city": "Mumbai", "budget": 500},
    )
    assert response.status_code == 200
    assert set(response.json()) == {"token"}
    profile = client.get("/api/profile", headers=bearer(response.json()["token"])).json()
    assert (profile["diet"], profile["allergens"], profile["city"], profile["default_budget"]) == (
        diet, ["peanut"], "Mumbai", 500,
    )


def test_every_sample_intent_profile_gets_a_token(client):
    from app.dataset import load_dataset

    for intent in load_dataset().intents:
        body = intent.profile.model_dump(exclude_none=True)
        assert client.post("/api/eval/token", json=body).status_code == 200, intent.id


def test_each_eval_token_is_a_separate_user_without_a_password(client, session):
    body = {"diet": "veg", "allergens": [], "city": "Pune", "budget": 400}
    ids = {read_token(client.post("/api/eval/token", json=body).json()["token"]) for _ in range(3)}
    assert len(ids) == 3
    users = session.scalars(select(User).where(User.id.in_(ids))).all()
    assert [user.password_hash for user in users] == [None] * 3


@pytest.mark.parametrize(
    "change", [{"diet": "keto"}, {"allergens": ["sesame"]}, {"city": "Paris"}, {"budget": 0}]
)
def test_eval_token_rejects_profiles_it_cannot_enforce(client, change):
    body = {"diet": "veg", "allergens": [], "city": "Pune", "budget": 400} | change
    assert client.post("/api/eval/token", json=body).status_code == 422


# Simultaneous requests, using real separate database connections


def test_simultaneous_signups_create_one_account(concurrent_client, engine):
    with ThreadPoolExecutor(5) as pool:
        codes = list(pool.map(lambda _: signup(TestClient(app)).status_code, range(5)))
    assert sorted(codes) == [201, 409, 409, 409, 409]
    with Session(engine) as session:
        assert session.scalar(select(func.count()).select_from(Profile)) == 1


def test_simultaneous_profile_updates_are_all_counted(concurrent_client):
    headers = bearer(signup(concurrent_client).json()["token"])

    def update(budget):
        return TestClient(app).patch(
            "/api/profile", headers=headers, json={"default_budget": budget}
        ).status_code

    with ThreadPoolExecutor(5) as pool:
        assert set(pool.map(update, range(100, 105))) == {200}
    assert concurrent_client.get("/api/profile", headers=headers).json()["version"] == 6
