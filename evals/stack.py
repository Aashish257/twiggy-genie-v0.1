"""A complete, temporary Twiggy: its own database and server, removed afterwards."""

import os
import socket
import subprocess
import sys
import tempfile
import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

import httpx
from sqlalchemy import create_engine, make_url, text
from sqlalchemy.orm import Session

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402

from app.config import get_settings  # noqa: E402
from app.dataset import load_dataset  # noqa: E402
from app.seed import seed  # noqa: E402


@dataclass(frozen=True)
class Stack:
    base: str
    database_url: str


@contextmanager
def temporary_twiggy(module: str = "app.main:app", **environment: str) -> Iterator[Stack]:
    """Start a server with extra environment settings. The development database is not touched."""
    url = make_url(get_settings().database_url)
    name = f"{url.database}_eval_{os.getpid()}"
    admin = create_engine(url, isolation_level="AUTOCOMMIT")
    with admin.connect() as connection:
        connection.execute(text(f'CREATE DATABASE "{name}"'))
    try:
        own = url.set(database=name).render_as_string(hide_password=False)
        config = Config(ROOT / "backend" / "alembic.ini")
        config.attributes["database_url"] = own
        command.upgrade(config, "head")
        engine = create_engine(own)
        with Session(engine) as session, session.begin():
            seed(session, load_dataset())
        engine.dispose()
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            port = probe.getsockname()[1]
        base = f"http://127.0.0.1:{port}"
        # Local unless a caller or the shell says otherwise, whatever .env has for demonstrations
        local = {"LLM_PROVIDER": "ollama", "LLM_FALLBACKS": ""}
        settings = {"DATABASE_URL": own, "MCP_URL": f"{base}/mcp"}
        settings |= {name: os.environ.get(name, value) for name, value in local.items()} | environment
        with tempfile.TemporaryFile() as log:
            server = subprocess.Popen(
                [sys.executable, "-m", "uvicorn", module, "--app-dir", os.environ.get("TWIGGY_APP_DIR", "backend"),
                 "--port", str(port), "--log-level", "warning"],
                cwd=ROOT, env=os.environ | settings, stdout=log, stderr=log,
            )  # fmt: skip
            try:
                _wait_until_ready(base, server)
                yield Stack(base, own)
            finally:
                server.terminate()
                server.wait(15)
                log.seek(0)
                if output := log.read().decode(errors="replace").strip():
                    print("Server log:\n" + output[-3000:], file=sys.stderr)
    finally:
        with admin.connect() as connection:
            connection.execute(text(f'DROP DATABASE "{name}" WITH (FORCE)'))
        admin.dispose()


def _wait_until_ready(base: str, server: subprocess.Popen) -> None:
    for _ in range(100):
        if server.poll() is not None:
            break
        try:
            httpx.get(f"{base}/api/health").raise_for_status()
            return
        except httpx.HTTPError:
            time.sleep(0.1)
    raise RuntimeError("the server did not start")


class Customer:
    """A new evaluation user, chatting with Genie."""

    def __init__(self, base: str, profile: dict) -> None:
        self.web = httpx.Client(base_url=base, timeout=200)
        response = self.web.post("/api/eval/token", json=profile)
        response.raise_for_status()
        self.web.headers["Authorization"] = f"Bearer {response.json()['token']}"
        self.log: list[dict] = []

    def say(self, message: str) -> dict:
        """Send a message, and record the reply with the cart and orders after it."""
        response = self.web.post("/api/chat", json={"message": message})
        response.raise_for_status()
        reply = response.json()
        cart = self.web.get("/api/cart").json()
        self.log.append(
            {
                "message": message,
                "reply": reply["text"],
                "awaiting": reply["awaiting"],
                "error": reply["error"],
                "tools": reply["tool_calls"],
                "model_use": reply["model_use"],
                "seconds": reply["seconds"],
                "cart": {item["dish"]["id"]: item["quantity"] for item in cart["items"]},
                "cart_total": cart["total"],
                "orders": [
                    {
                        "items": {item["dish_id"]: item["quantity"] for item in order["items"]},
                        "total": order["total"],
                        "status": order["status"],
                    }
                    for order in self.web.get("/api/orders").json()["items"]
                ],
            }
        )
        return self.log[-1]


def performance(turns: list[dict]) -> dict:
    """Speed and usage over many chat messages. Messages that needed no model are left out."""
    used = [turn for turn in turns if turn["model_use"]["calls"]]
    if not used:
        return {}
    times = sorted(turn["seconds"] for turn in used)
    total = lambda key: sum(turn["model_use"][key] for turn in used)  # noqa: E731
    return {
        "messages_using_the_model": len(used),
        "seconds_mean": round(sum(times) / len(times), 2),
        "seconds_median": times[len(times) // 2],
        "seconds_p95": times[max(0, -(-len(times) * 95 // 100) - 1)],
        "seconds_max": times[-1],
        "model_calls_mean": round(total("calls") / len(used), 2),
        "output_tokens_per_second": round(total("output_tokens") / (total("output_seconds") or 1), 1),
        "prompt_tokens_mean_per_call": round(total("prompt_tokens") / total("calls")),
        "largest_prompt_tokens": max(turn["model_use"]["largest_prompt"] for turn in used),
    }
