"""Starts Twiggy Genie on a host: updates and seeds the database, then serves.

One process does it all, because a small free host needs many seconds to load Python and the packages.
If a step fails, the program ends, and the host keeps the previous version running.
"""

import os
from pathlib import Path

PORT = int(os.environ.get("PORT") or 10000)
# The agent calls this same server, directly and not through the internet.
os.environ.setdefault("MCP_URL", f"http://127.0.0.1:{PORT}/mcp")
# Render names its public host here. Elsewhere, set MCP_ALLOWED_HOSTS.
_HOSTS = ["127.0.0.1", "127.0.0.1:*", os.environ.get("RENDER_EXTERNAL_HOSTNAME", "")]
os.environ.setdefault("MCP_ALLOWED_HOSTS", ",".join(filter(None, _HOSTS)))

import uvicorn  # noqa: E402
from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402

from app.config import get_agent_settings, get_auth_settings  # noqa: E402
from app.dataset import load_dataset  # noqa: E402
from app.db import new_session  # noqa: E402
from app.main import app  # noqa: E402
from app.seed import seed  # noqa: E402


def prepare_database() -> None:
    command.upgrade(Config(Path(__file__).with_name("alembic.ini")), "head")
    with new_session() as session, session.begin():
        result = seed(session, load_dataset())
    print(f"Catalog: {result.inserted} inserted, {result.updated} updated, {result.unchanged} unchanged", flush=True)


if __name__ == "__main__":
    # Wrong settings end the program before it touches the database.
    get_auth_settings()
    get_agent_settings()
    prepare_database()
    # One process only: chats and rate limits are kept in its memory. The host's proxy headers are not
    # believed; CLIENT_IP_HEADER names the one that counts.
    uvicorn.run(
        app, host="0.0.0.0", port=PORT, proxy_headers=False, server_header=False, timeout_graceful_shutdown=20
    )
