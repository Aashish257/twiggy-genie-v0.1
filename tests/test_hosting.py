"""What changes when the app runs on a public host behind HTTPS, with a cloud model."""

import asyncio
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app import db
from app.agent.cloud_limits import CloudLimits, LimitReached
from app.agent.genie import LLM_DOWN, _llm_down
from app.agent.llm import Busy, LLMError
from app.api.auth import _client_address
from app.config import Settings, get_agent_settings, get_auth_settings, get_settings
from app.main import app
from app.models import DailyUsage
from app.services import usage

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture
def configure(monkeypatch):
    """Change settings for one test."""
    caches = (get_settings, get_auth_settings, get_agent_settings)

    def change(**values):
        for name, value in values.items():
            monkeypatch.setenv(name, str(value))
        for cached in caches:
            cached.cache_clear()

    yield change
    monkeypatch.undo()
    for cached in caches:
        cached.cache_clear()


# The database address


@pytest.mark.parametrize("scheme", ["postgres", "postgresql", "postgresql+psycopg"])
def test_a_neon_address_can_be_pasted_as_it_is(scheme):
    rest = "u:p@ep-cool-1.ap-southeast-1.aws.neon.tech/neondb?sslmode=require&channel_binding=require"

    assert Settings(database_url=f"{scheme}://{rest}").database_url == f"postgresql+psycopg://{rest}"


@pytest.mark.parametrize(("host", "prepares"), [("ep-cool-1-pooler.eu.neon.tech", False), ("ep-cool-1.eu.neon.tech", True)])
def test_no_prepared_statements_through_the_pooler(configure, monkeypatch, host, prepares):
    configure(DATABASE_URL=f"postgresql://u:p@{host}/neondb?sslmode=require")
    seen = {}
    monkeypatch.setattr(db, "create_engine", lambda url, **options: seen.update(options, url=url))

    db.get_engine.__wrapped__()

    assert ("prepare_threshold" not in seen["connect_args"]) is prepares
    assert seen["pool_pre_ping"] and seen["url"].query["sslmode"] == "require"


# The web app on the same address


@pytest.fixture
def site(configure, tmp_path, client):
    (tmp_path / "web" / "assets").mkdir(parents=True)
    (tmp_path / "web" / "index.html").write_text("<title>Twiggy Genie</title>")
    (tmp_path / "web" / "assets" / "index-1.js").write_text("let a")
    (tmp_path / "secret.txt").write_text("secret")
    configure(WEB_DIR=tmp_path / "web")
    return client


def test_the_page_and_its_files(site):
    page, script = site.get("/"), site.get("/assets/index-1.js")

    assert page.status_code == script.status_code == 200 and "Twiggy Genie" in page.text
    assert "default-src 'self'" in page.headers["content-security-policy"]
    assert page.headers["cache-control"] == "no-cache" and "immutable" in script.headers["cache-control"]
    for header, value in {"x-frame-options": "DENY", "x-content-type-options": "nosniff"}.items():
        assert page.headers[header] == value
    assert page.headers["strict-transport-security"]


def test_the_page_has_the_policy_that_the_browser_tests_use(site):
    policy = re.search(r'"(default-src [^"]+)"', (ROOT / "frontend/vite.config.ts").read_text())[1]

    assert site.get("/").headers["content-security-policy"] == policy


def test_the_api_stays_as_it_is(site):
    assert site.get("/api/live").json() == {"status": "ok"}
    assert site.get("/api/live").headers["content-security-policy"].startswith("default-src 'none'")
    assert site.get("/api/nothing").json() == {"detail": "Not Found"}
    assert site.get("/api/auth/login").status_code == 405
    assert site.get("/openapi.json").status_code == 200


@pytest.mark.parametrize("path", ["/docs", "/redoc", "/nothing", "/%2e%2e/secret.txt", "/..%2fsecret.txt", "/assets/../../secret.txt", "/.env"])
def test_nothing_else_is_served(site, path):
    answer = site.get(path)

    assert answer.status_code == 404 and "secret" not in answer.text


def test_the_page_accepts_no_changes(site):
    assert site.post("/").status_code == 405


def test_without_a_web_app_nothing_changes(client):
    assert client.get("/").status_code == 404 and client.get("/docs").status_code == 200


def test_a_web_app_that_is_not_built_stops_the_start(configure, tmp_path):
    configure(WEB_DIR=tmp_path)
    with pytest.raises(ValueError, match="index.html"):
        get_settings()


def test_both_spellings_of_the_mcp_address_need_a_token(catalog):
    with TestClient(app, base_url="http://localhost") as running:
        for path in ("/mcp", "/mcp/"):
            answer = running.post(path, json={}, follow_redirects=False)
            assert answer.status_code == 401  # not a redirect, which could lose the token


# Visitors behind the host's proxy


class _Request:
    def __init__(self, **headers):
        self.headers = {name.replace("_", "-"): value for name, value in headers.items()}
        self.client = type("Client", (), {"host": "10.0.0.1"})


@pytest.mark.parametrize(
    ("header", "sent", "counted"),
    [
        ("", {"cf-connecting-ip": "203.0.113.9"}, "10.0.0.1"),  # not configured: never believed
        ("cf-connecting-ip", {"cf-connecting-ip": "203.0.113.9"}, "203.0.113.9"),
        ("cf-connecting-ip", {"x-forwarded-for": "203.0.113.9"}, "10.0.0.1"),
        ("cf-connecting-ip", {"cf-connecting-ip": "anything"}, "10.0.0.1"),
        ("cf-connecting-ip", {"cf-connecting-ip": "2001:db8:1:2:3::4"}, "2001:db8:1:2::/64"),
    ],
)
def test_who_an_attempt_counts_against(configure, header, sent, counted):
    configure(CLIENT_IP_HEADER=header)

    assert _client_address(_Request(**sent)) == counted


# Any valid address can register


def _sign_up(client, email):
    return client.post(
        "/api/auth/signup", json={"email": email, "password": "a long password", "profile": {"diet": "veg", "city": "Pune"}}
    )


@pytest.mark.parametrize("email", ["someone@gmail.com", "First.Last+food@company.co.in", "made.up@example.com"])
def test_any_valid_address_can_register(configure, client, catalog, email):
    configure(DEMO_EMAILS_ONLY="true")  # The host may still have this old setting. It has no effect.

    assert _sign_up(client, email).status_code == 201
    assert client.post("/api/auth/login", json={"email": email, "password": "a long password"}).status_code == 200


@pytest.mark.parametrize("email", ["", "someone", "someone@", "@gmail.com", "some one@gmail.com", "someone@gmail"])
def test_an_invalid_address_cannot(client, catalog, email):
    answer = _sign_up(client, email)

    assert answer.status_code == 422 and answer.json()["detail"][0]["loc"][-1] == "email"


# The daily count in the database


@pytest.fixture
def counts(engine, monkeypatch):
    monkeypatch.setattr(usage, "new_session", lambda: Session(engine))
    yield engine
    with Session(engine) as session:
        session.execute(DailyUsage.__table__.delete())
        session.commit()


def test_the_limit_holds_when_many_ask_at_once(counts):
    with ThreadPoolExecutor(16) as pool:
        allowed = list(pool.map(lambda _: usage.take("gemini", 25), range(80)))

    assert allowed.count(True) == 25


def test_each_day_and_each_subject_counts_alone(counts, monkeypatch):
    assert usage.take("a", 1) and not usage.take("a", 1) and usage.take("b", 1)
    day = usage.today()
    monkeypatch.setattr(usage, "today", lambda: day + timedelta(days=8))
    assert usage.take("a", 1)
    with Session(counts) as session:
        assert session.scalars(select(DailyUsage.day)).all() == [day + timedelta(days=8)]  # old rows go


def test_a_limit_of_zero_allows_nothing(counts):
    assert not usage.take("gemini", 0)


def _ask_twice(times=2):
    async def run():
        limits = CloudLimits(10, 200_000, 1, 0.0, None)
        for _ in range(times):
            await limits.enter(1, 0.0)

    asyncio.run(run())


def test_the_cloud_model_is_counted_in_the_database(counts):
    with pytest.raises(LimitReached, match="daily limit") as reached:
        _ask_twice()
    assert reached.value.whole_day
    with pytest.raises(LimitReached):  # a new process
        _ask_twice(1)


def test_what_cannot_be_counted_is_not_sent(monkeypatch):
    def broken(*_):
        raise OperationalError("", {}, Exception())

    monkeypatch.setattr(usage, "take", broken)
    with pytest.raises(LimitReached, match="cannot be counted"):
        _ask_twice(1)


# What the user reads


def test_the_reason_is_told():
    assert _llm_down(None) == _llm_down(LLMError("HTTP 500")) == LLM_DOWN
    for error in (LimitReached("x"), Busy("x", None, True)):
        assert re.search(r"limit for today\. Nothing was ordered.*1[23]:30 Indian time", _llm_down(error))
    for error in (LimitReached("x", whole_day=False), Busy("x", None, False)):
        assert "try again in a minute" in _llm_down(error)
