"""Record exactly what is being evaluated, or check that it has not changed since.

    .venv/bin/python evals/qa/freeze.py            # write freeze.json (refuses to overwrite)
    .venv/bin/python evals/qa/freeze.py --check    # exit code 1 if anything changed
"""

import hashlib
import importlib.metadata
import json
import platform
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[2]
OUT = Path(__file__).with_name("freeze.json")
PARTS = ["backend", "frontend/src", "frontend/public", "frontend/dist", "data", "scripts"]
FILES = ["frontend/index.html", "frontend/package-lock.json", "frontend/vite.config.ts",
         "docker-compose.yml", "evals/stack.py", "evals/run_intents.py", "evals/run_scenarios.py",
         "evals/benchmark_llm.py"]  # fmt: skip
SECRET = ("SECRET", "PASSWORD", "KEY", "DATABASE_URL", "POSTGRES_")


def hashes() -> dict[str, str]:
    paths = [ROOT / name for name in FILES]
    for part in PARTS:
        paths += [p for p in (ROOT / part).rglob("*") if p.is_file() and "__pycache__" not in p.parts]
    return {str(p.relative_to(ROOT)): hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(paths)}


def settings() -> dict[str, str]:
    """The .env settings, with secrets left out."""
    lines = (line.split("=", 1) for line in (ROOT / ".env").read_text().splitlines()
             if "=" in line and not line.startswith("#"))  # fmt: skip
    return {name: value for name, value in lines if not any(word in name for word in SECRET)}


def output(*command: str) -> str:
    return subprocess.run(command, capture_output=True, text=True, check=True).stdout.strip()


def main() -> None:
    files = hashes()
    if "--check" in sys.argv:
        old = json.loads(OUT.read_text())
        changed = sorted(name for name in old["files"].keys() | files.keys()
                         if old["files"].get(name) != files.get(name))  # fmt: skip
        same_settings = old["settings"] == settings()
        print(json.dumps({"files": len(files), "changed": changed, "settings_unchanged": same_settings}))
        sys.exit(bool(changed) or not same_settings)
    if OUT.exists():
        sys.exit("freeze.json exists already; it must not be replaced during an evaluation")
    config = settings()
    ollama = config["OLLAMA_URL"]
    [model] = [m for m in httpx.get(f"{ollama}/api/tags").json()["models"]
               if m["name"] == config["OLLAMA_MODEL"]]  # fmt: skip
    packages = ("fastapi", "sqlalchemy", "psycopg", "pydantic", "mcp", "httpx", "uvicorn", "PyJWT",
                "argon2-cffi", "sse-starlette", "pytest")  # fmt: skip
    combined = hashlib.sha256(json.dumps(files, sort_keys=True).encode()).hexdigest()
    OUT.write_text(json.dumps({
        "frozen_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "combined_sha256": combined,
        "model": {"name": model["name"], "digest": model["digest"], **model["details"]},
        "ollama": httpx.get(f"{ollama}/api/version").json()["version"],
        "gpu": output("nvidia-smi", "--query-gpu=name,driver_version,memory.total", "--format=csv,noheader"),
        "system": {"os": platform.platform(), "python": platform.python_version(),
                   "node": output("node", "--version")},
        "packages": {name: importlib.metadata.version(name) for name in packages},
        "settings": config,
        "files": files,
    }, indent=1) + "\n")  # fmt: skip
    print(f"{len(files)} files, combined {combined}")


if __name__ == "__main__":
    main()
