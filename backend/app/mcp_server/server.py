"""The remote MCP server at /mcp, over Streamable HTTP.

It is stateless: there are no MCP sessions, so there is none to steal or mix up.
Every request carries its own bearer token, which alone decides who the user is.
"""

import json
import logging
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

import anyio.to_thread
from mcp.server import Server, ServerRequestContext
from mcp.server.auth.provider import AccessToken, TokenVerifier
from mcp.server.auth.settings import AuthSettings
from mcp.server.transport_security import TransportSecuritySettings
from mcp.shared.exceptions import MCPError
from mcp.types import (
    INVALID_PARAMS,
    CallToolRequestParams,
    CallToolResult,
    ListToolsResult,
    PaginatedRequestParams,
    TextContent,
)
from mcp.types import Tool as ToolDescription
from pydantic import ValidationError
from starlette.types import ASGIApp, Receive, Scope, Send

from app.auth.tokens import InvalidToken, read_token
from app.config import get_settings
from app.db import new_session
from app.mcp_server.tools import INSTRUCTIONS, TOOLS, Tool
from app.models import User
from app.services.errors import NotFound, Refused

logger = logging.getLogger(__name__)

MAX_REQUEST_BYTES = 256 * 1024
_TOOLS_BY_NAME = {tool.name: tool for tool in TOOLS}


class UserTokenVerifier(TokenVerifier):
    """Accepts the same bearer tokens as the REST API."""

    async def verify_token(self, token: str) -> AccessToken | None:
        user_id = await anyio.to_thread.run_sync(self._existing_user, token)
        if user_id is None:
            return None
        # The token itself is not kept, so nothing later can log or return it.
        return AccessToken(token="", client_id=str(user_id), subject=str(user_id), scopes=[])

    @staticmethod
    def _existing_user(token: str) -> uuid.UUID | None:
        try:
            user_id = read_token(token)
        except InvalidToken:
            return None
        with new_session() as session:
            return user_id if session.get(User, user_id) else None


async def _list_tools(
    _: ServerRequestContext, params: PaginatedRequestParams | None
) -> ListToolsResult:
    return ListToolsResult(
        tools=[
            ToolDescription(
                name=tool.name,
                title=tool.title,
                description=tool.description,
                input_schema=tool.arguments.model_json_schema(),
                output_schema=tool.result.model_json_schema(mode="serialization"),
                annotations=tool.annotations,
            )
            for tool in TOOLS
        ]
    )


async def _call_tool(ctx: ServerRequestContext, params: CallToolRequestParams) -> CallToolResult:
    tool = _TOOLS_BY_NAME.get(params.name)
    if tool is None:
        raise MCPError(INVALID_PARAMS, f"Unknown tool. Available: {', '.join(_TOOLS_BY_NAME)}")
    # Taken from this HTTP request's verified token, and from nowhere else.
    user_id = uuid.UUID(ctx.request.user.access_token.subject)
    return await anyio.to_thread.run_sync(_run_tool, tool, user_id, params.arguments or {})


def _run_tool(tool: Tool, user_id: uuid.UUID, arguments: dict[str, Any]) -> CallToolResult:
    try:
        parsed = tool.arguments.model_validate(_decode_nested(arguments))
    except ValidationError as error:
        return _failure(_explain(error), ["invalid_arguments"])
    try:
        with new_session() as session:
            result = tool.run(session, user_id, parsed)
    except NotFound as error:
        return _failure(f"{error}. {tool.not_found_hint}".strip(), ["not_found"])
    except Refused as error:
        return _failure(str(error), error.reasons, **error.details)
    except Exception:
        logger.exception("Tool %s failed unexpectedly", tool.name)
        return _failure(
            "Something went wrong on the server. Check view_cart before trying again.",
            ["internal_error"],
        )
    content = result.model_dump(mode="json")
    return CallToolResult(content=[_json_text(content)], structured_content=content)


def _decode_nested(arguments: dict[str, Any]) -> dict[str, Any]:
    """Decode lists and objects that some assistants send as JSON text."""
    decoded = dict(arguments)
    for name in ("restrictions", "exclude_allergens", "approvals"):
        value = decoded.get(name)
        if isinstance(value, str):
            try:
                decoded[name] = json.loads(value)
            except (ValueError, RecursionError):
                pass  # Validation will explain what is expected.
    return decoded


def _explain(error: ValidationError) -> str:
    """Name each bad argument and what is wrong with it, without repeating its value."""
    problems = (
        f"{'.'.join(str(part) for part in item['loc']) or 'arguments'}: {item['msg']}"
        for item in error.errors(include_input=False, include_context=False, include_url=False)
    )
    return "Invalid arguments. " + "; ".join(problems)


def _failure(detail: str, reasons: list[str], **details: Any) -> CallToolResult:
    """An error as JSON text only. Some clients check structured content against the tool's
    success schema even for errors, and would then hide the real reason from the user."""
    content = {"detail": detail, "reasons": reasons} | details
    return CallToolResult(content=[_json_text(content)], is_error=True)


def _json_text(content: dict[str, Any]) -> TextContent:
    return TextContent(type="text", text=json.dumps(content, ensure_ascii=False))


def _build_app() -> tuple[Server, ASGIApp]:
    hosts = get_settings().mcp_allowed_hosts
    server = Server(
        "twiggy",
        title="Twiggy",
        version="1.0.0",
        instructions=INSTRUCTIONS,
        on_list_tools=_list_tools,
        on_call_tool=_call_tool,
    )
    app = server.streamable_http_app(
        streamable_http_path="/mcp",
        stateless_http=True,
        json_response=True,
        max_request_body_size=MAX_REQUEST_BYTES,
        token_verifier=UserTokenVerifier(),
        # The SDK needs an issuer to turn authentication on. It is not published, because
        # tokens come from this app's own login and not from an OAuth server.
        auth=AuthSettings(issuer_url="http://localhost", resource_server_url=None),
        transport_security=TransportSecuritySettings(
            allowed_hosts=list(hosts),
            allowed_origins=[f"{scheme}://{host}" for host in hosts for scheme in ("http", "https")],
        ),
    )
    return server, app


@asynccontextmanager
async def running_mcp_app() -> AsyncIterator[ASGIApp]:
    server, app = _build_app()
    async with server.session_manager.run():
        yield app


class _McpEndpoint:
    """Passes /mcp requests to the MCP app started with this server process."""

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        await scope["state"]["mcp_app"](scope | {"path": "/mcp", "raw_path": b"/mcp"}, receive, send)


mcp_endpoint = _McpEndpoint()
