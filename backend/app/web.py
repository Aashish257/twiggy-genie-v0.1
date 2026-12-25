"""Serves the built web app from the same address as the API, if WEB_DIR is set.

One origin means no cross-origin rules, and a session cookie that never leaves this site.
"""

from pathlib import Path
from typing import Any

from starlette.exceptions import HTTPException
from starlette.responses import JSONResponse, Response
from starlette.staticfiles import StaticFiles
from starlette.types import ASGIApp, Receive, Scope, Send

from app.config import get_settings

# The same policy as in frontend/vite.config.ts, which the browser tests use.
_POLICY = (
    "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; font-src 'self' data:; "
    "object-src 'none'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'"
)
_NOT_FILES = ("/api", "/mcp", "/openapi.json")


class _Files(StaticFiles):
    def file_response(self, *args: Any, **options: Any) -> Response:
        response = super().file_response(*args, **options)
        response.headers["Content-Security-Policy"] = _POLICY
        # The names of files in assets/ change with their content. The page itself must stay fresh.
        lasting = "assets" in Path(args[0]).parts
        response.headers["Cache-Control"] = "public, max-age=31536000, immutable" if lasting else "no-cache"
        return response


class WebApp:
    """Everything that is not the API or MCP is a file. That includes /docs: its scripts come from
    another company's server, and must not run on the site where people are signed in."""

    def __init__(self, app: ASGIApp) -> None:
        self._app = app
        self._files: dict[Path, _Files] = {}

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        directory = get_settings().web_dir if scope["type"] == "http" else None
        path = scope.get("path", "")
        if directory is None or any(path == own or path.startswith(f"{own}/") for own in _NOT_FILES):
            return await self._app(scope, receive, send)
        files = self._files.setdefault(directory, _Files(directory=directory, html=True))
        try:
            await files(scope, receive, send)
        except HTTPException as error:
            await JSONResponse({"detail": error.detail}, error.status_code)(scope, receive, send)
