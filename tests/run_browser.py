"""Browser tests of the built web app, against a temporary backend and database.

  python tests/run_browser.py          failure and safety cases, with a scripted language model
  python tests/run_browser.py --live   the ordering workflow, with the real model in Ollama

Further arguments go to Playwright. Run "npm run build" in frontend first.
"""

import json
import os
import socket
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parent.parent
FRONTEND = ROOT / "frontend"
sys.path.insert(0, str(ROOT / "evals"))

from stack import temporary_twiggy  # noqa: E402


class ScriptedOllama(BaseHTTPRequestHandler):
    """Speaks Ollama's chat API. Tests post {message, steps}; each step is one model answer.

    A step is text, a list of [tool, arguments], or {"status": 500}. {"text": ..., "seconds": ...}
    is written slowly.
    """

    scripts: dict[str, list] = {}
    protocol_version = "HTTP/1.1"

    def do_POST(self) -> None:
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if self.path == "/script":
            self.scripts[body["message"]] = body["steps"]
            return self._send(200, b"{}")
        messages = body["messages"]
        if "format" in body:
            # The second reader for allergies. Here it finds nothing; the phrase rules still work.
            nothing = {"quotes": [], "avoid": [], "other": [], "diet": "none", "unnamed": False,
                       "reason": "none", "request": True}  # fmt: skip
            # The two narrow questions get the answer that leaves everything to the rest of the app.
            if "final" in body["format"].get("properties", {}):
                nothing = {"asks_change": False, "final": []}
            elif "must_not_eat" in body["format"].get("properties", {}):
                nothing = {"must_not_eat": True}
            answer = {"message": {"content": json.dumps(nothing)}, "done": True}
            return self._send(200, json.dumps(answer).encode())
        asked = max(
            index
            for index, message in enumerate(messages)
            if message["role"] == "user" and not message["content"].startswith("[App check")
        )
        done = sum(message["role"] == "assistant" for message in messages[asked:])
        steps = self.scripts.get(messages[asked]["content"], [])
        step = steps[done] if done < len(steps) else "Is there anything else?"
        if isinstance(step, dict) and "status" in step:
            return self._send(step["status"], b"{}")
        text, calls, seconds = step if isinstance(step, str) else "", [], 0.0
        if isinstance(step, dict):
            text, seconds = step["text"], step["seconds"]
        elif isinstance(step, list):
            calls = [{"function": {"name": name, "arguments": args}} for name, args in step]
        self.send_response(200)
        self.send_header("Content-Type", "application/x-ndjson")
        self.send_header("Connection", "close")
        self.end_headers()
        words = text.split(" ")
        for index, word in enumerate(words if text else []):
            self._line({"message": {"content": word + " " * (index < len(words) - 1)}})
            time.sleep(seconds / len(words))
        self._line({"message": {"content": "", "tool_calls": calls}})
        self._line({"message": {"content": ""}, "done": True, "prompt_eval_count": 9, "eval_count": 9})
        return None

    def _line(self, value: dict) -> None:
        self.wfile.write(json.dumps(value).encode() + b"\n")
        self.wfile.flush()

    def _send(self, status: int, body: bytes) -> None:
        self.send_response(status)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *_: object) -> None:
        pass


def _free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


def main() -> int:
    arguments = sys.argv[1:]
    live = "--live" in arguments
    arguments = [argument for argument in arguments if argument != "--live"]
    settings = {"SESSION_COOKIE_SECURE": "false"}
    model = ThreadingHTTPServer(("127.0.0.1", 0), ScriptedOllama)
    model.daemon_threads = True
    threading.Thread(target=model.serve_forever, daemon=True).start()
    model_url = f"http://127.0.0.1:{model.server_port}"
    if not live:
        settings |= {"OLLAMA_URL": model_url, "LLM_PROVIDER": "ollama", "PREVIEW_TTL_SECONDS": "20"}
    with temporary_twiggy(**settings) as stack:
        port = _free_port()
        web = subprocess.Popen(
            ["node_modules/.bin/vite", "preview", "--host", "127.0.0.1", "--port", str(port),
             "--strictPort"],
            cwd=FRONTEND, env=os.environ | {"API_URL": stack.base}, stdout=subprocess.DEVNULL,
        )  # fmt: skip
        try:
            base = f"http://127.0.0.1:{port}"
            while True:
                if web.poll() is not None:
                    raise RuntimeError("the web server did not start")
                try:
                    httpx.get(base).raise_for_status()
                    break
                except httpx.HTTPError:
                    time.sleep(0.1)
            return subprocess.call(
                ["node_modules/.bin/playwright", "test", *arguments],
                cwd=FRONTEND,
                env=os.environ
                | {"WEB_URL": base, "MODEL_URL": model_url, "LIVE": "1" if live else ""},
            )
        finally:
            web.terminate()
            web.wait(10)
            model.shutdown()


if __name__ == "__main__":
    raise SystemExit(main())
