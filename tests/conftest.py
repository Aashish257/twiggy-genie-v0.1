import os
import socket
import threading
import time
from contextlib import contextmanager
from pathlib import Path

import pytest
import uvicorn

# Tests rely on these values, whatever the local .env file says.
os.environ.update(
    ETA_SPEED_KMH="20",
    DELIVERY_RADIUS_KM="30",
    PREVIEW_TTL_SECONDS="300",
    SIMULATOR_STAGE_SECONDS="30,60,180,300",
    MCP_ALLOWED_HOSTS="localhost,localhost:*,127.0.0.1,127.0.0.1:*",
    LLM_PROVIDER="ollama",
    LLM_FALLBACKS="",
    LLM_CONTEXT_TOKENS="4096",
    SESSION_COOKIE_SECURE="true",
    GEMINI_API_KEY="",
    GROQ_API_KEY="",
    WEB_DIR="",
    CLIENT_IP_HEADER="",
    DEMO_EMAILS_ONLY="false",
    GEMINI_USAGE_IN_DATABASE="false",
    CHAT_MESSAGES_PER_DAY="0",
)

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from helpers import Shopper
from sqlalchemy import Engine, create_engine, delete, make_url, text
from sqlalchemy.orm import Session

from app import db
from app.auth import rate_limit
from app.config import get_auth_settings, get_settings
from app.dataset import load_dataset
from app.db import get_session
from app.main import app
from app.models import Dish, Order, Restaurant, User
from app.seed import seed

TEST_JWT_SECRET = "test-only-secret-that-is-not-used-anywhere-else"
ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture(scope="session")
def database_url():
    """Create an empty, separate database so tests never touch the development data.

    The process ID in its name lets several test runs work at the same time.
    """
    url = make_url(get_settings().database_url)
    test_name = f"{url.database}_test_{os.getpid()}"
    admin = create_engine(url, isolation_level="AUTOCOMMIT")
    with admin.connect() as connection:
        connection.execute(text(f'DROP DATABASE IF EXISTS "{test_name}" WITH (FORCE)'))
        connection.execute(text(f'CREATE DATABASE "{test_name}"'))
    yield url.set(database=test_name).render_as_string(hide_password=False)
    with admin.connect() as connection:
        connection.execute(text(f'DROP DATABASE "{test_name}" WITH (FORCE)'))
    admin.dispose()


@pytest.fixture(scope="session")
def alembic_config(database_url: str) -> Config:
    config = Config(ROOT / "backend" / "alembic.ini")
    config.attributes["database_url"] = database_url
    return config


@pytest.fixture(scope="session")
def engine(alembic_config: Config, database_url: str):
    command.upgrade(alembic_config, "head")
    engine = create_engine(database_url)
    yield engine
    engine.dispose()


@pytest.fixture
def session(engine: Engine):
    """A session whose work, commits included, is rolled back after each test."""
    with engine.connect() as connection:
        transaction = connection.begin()
        with Session(connection, join_transaction_mode="create_savepoint") as session:
            yield session
        transaction.rollback()


@pytest.fixture(autouse=True)
def isolated_auth(monkeypatch):
    """Use a test signing key and start every test with empty rate limits."""
    monkeypatch.setenv("JWT_SECRET", TEST_JWT_SECRET)
    get_auth_settings.cache_clear()
    rate_limit.reset_all()
    yield
    get_auth_settings.cache_clear()


@pytest.fixture
def client(session: Session):
    app.dependency_overrides[get_session] = lambda: session
    yield TestClient(app)
    app.dependency_overrides.clear()


@pytest.fixture
def shopper(client: TestClient):
    """Return a function that creates a user with the given profile."""
    return lambda **profile: Shopper(client, **profile)


@pytest.fixture(scope="module")
def catalog(engine: Engine):
    """The official catalog, committed for the duration of one test file."""
    with Session(engine) as session, session.begin():
        seed(session, load_dataset())
    yield
    with Session(engine) as session, session.begin():
        session.execute(delete(Dish))
        session.execute(delete(Restaurant))


@pytest.fixture
def concurrent_client(engine: Engine, client: TestClient):
    """A client whose requests each use a separate, committing database connection."""

    def separate_session():
        with Session(engine) as session:
            yield session

    app.dependency_overrides[get_session] = separate_session
    yield client
    with Session(engine) as session, session.begin():
        session.execute(delete(Order))
        session.execute(delete(User))


@pytest.fixture
def http(engine: Engine, monkeypatch):
    """The whole application, including the MCP server, on the test database."""
    monkeypatch.setattr(db, "get_engine", lambda: engine)
    with TestClient(app, base_url="http://localhost") as client:
        yield client
    with Session(engine) as session, session.begin():
        session.execute(delete(Order))
        session.execute(delete(User))


@contextmanager
def running_server(port: int):
    """The application on a real network port."""
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
    thread = threading.Thread(target=server.run)
    thread.start()
    while not server.started and thread.is_alive():
        time.sleep(0.02)
    yield
    server.should_exit = True
    thread.join(10)


@pytest.fixture
def free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


@pytest.fixture
def server_url(http, free_port: int):
    with running_server(free_port):
        yield f"http://127.0.0.1:{free_port}/mcp"
