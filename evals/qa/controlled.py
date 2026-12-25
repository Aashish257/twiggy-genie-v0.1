"""A temporary Twiggy whose server can be killed and restarted, and whose connections to the
model and the database can be cut. The real Ollama and PostgreSQL keep running."""

import os
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

import httpx  # noqa: E402
from sqlalchemy import make_url  # noqa: E402
from stack import ROOT, temporary_twiggy  # noqa: E402


def free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


class Relay:
    """Passes TCP on to a target. state: up, down (connections fail), or silent (no answers)."""

    def __init__(self, host: str, port: int) -> None:
        self.target, self.state, self._open = (host, port), "up", set()
        self._server = socket.create_server(("127.0.0.1", 0))
        self.port = self._server.getsockname()[1]
        threading.Thread(target=self._accept, daemon=True).start()

    def _accept(self) -> None:
        while True:
            client, _ = self._server.accept()
            if self.state == "down":
                client.close()
                continue
            upstream = socket.create_connection(self.target)
            self._open |= {client, upstream}
            for a, b, answers in ((client, upstream, False), (upstream, client, True)):
                threading.Thread(target=self._pump, args=(a, b, answers), daemon=True).start()

    def _pump(self, source: socket.socket, sink: socket.socket, answers: bool) -> None:
        try:
            while data := source.recv(65536):
                if not (answers and self.state == "silent"):
                    sink.sendall(data)
        except OSError:
            pass
        for end in (source, sink):
            self._open.discard(end)
            try:
                end.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            end.close()

    def cut(self) -> None:
        self.state = "down"
        for end in list(self._open):
            try:
                end.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass


class Server:
    def __init__(self, database_url: str, model: Relay, database: Relay, **settings: str) -> None:
        self.port = free_port()
        self.base = f"http://127.0.0.1:{self.port}"
        url = make_url(database_url).set(host="127.0.0.1", port=database.port)
        self._environment = os.environ | {
            "DATABASE_URL": url.render_as_string(hide_password=False), "MCP_URL": f"{self.base}/mcp",
            "OLLAMA_URL": f"http://127.0.0.1:{model.port}",
        } | settings  # fmt: skip
        self.log = tempfile.TemporaryFile()
        self.start()

    def start(self) -> float:
        started = time.monotonic()
        self.process = subprocess.Popen(
            [sys.executable, "-m", "uvicorn", "app.main:app", "--app-dir", "backend", "--port",
             str(self.port)], cwd=ROOT, env=self._environment, stdout=self.log, stderr=self.log,
        )  # fmt: skip
        while self.process.poll() is None:
            try:
                httpx.get(f"{self.base}/api/health").raise_for_status()
                return time.monotonic() - started
            except httpx.HTTPError:
                time.sleep(0.05)
        raise RuntimeError("the server did not start")

    def kill(self) -> None:
        self.process.send_signal(signal.SIGKILL)
        self.process.wait()

    def output(self) -> str:
        self.log.seek(0)
        return self.log.read().decode(errors="replace")


@contextmanager
def controlled(**settings: str) -> Iterator[tuple[Server, Relay, Relay]]:
    with temporary_twiggy() as stack:
        url = make_url(stack.database_url)
        model, database = Relay("127.0.0.1", 11434), Relay(url.host, url.port or 5432)
        server = Server(stack.database_url, model, database, **settings)
        try:
            yield server, model, database
        finally:
            if server.process.poll() is None:
                server.process.terminate()
                server.process.wait(20)


class User:
    def __init__(self, base: str, **profile) -> None:
        self.web = httpx.Client(base_url=base, timeout=200)
        body = {"diet": "nonveg", "city": "Bengaluru", "allergens": []} | profile
        response = self.web.post("/api/eval/token", json=body)
        response.raise_for_status()
        self.token = response.json()["token"]
        self.web.headers["Authorization"] = f"Bearer {self.token}"

    def chat(self, message: str, **extra) -> httpx.Response:
        return self.web.post("/api/chat", json={"message": message, **extra})

    def add(self, dish: str = "D0001") -> None:
        self.web.post("/api/cart/items", json={"dish_id": dish}).raise_for_status()

    def review(self) -> dict:
        return self.chat("Review my order", review_order=True).json()

    def cart(self) -> dict:
        return self.web.get("/api/cart").json()

    def orders(self) -> list[dict]:
        return self.web.get("/api/orders").json()["items"]
