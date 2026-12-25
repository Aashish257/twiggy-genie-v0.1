"""Calls the MCP server as the signed-in user, like any other MCP client."""

import asyncio
import json
from dataclasses import dataclass
from typing import Any

import httpx2
from mcp import Client
from mcp.client.streamable_http import streamable_http_client
from mcp.shared.exceptions import MCPError
from mcp.types import Tool as ToolDescription
from mcp_types.version import LATEST_MODERN_VERSION

TOOL_TIMEOUT_SECONDS = 10


class ToolUnavailable(Exception):
    """No answer arrived, so it is unknown whether the tool ran."""


@dataclass(frozen=True)
class ToolResult:
    ok: bool
    data: dict[str, Any]

    @property
    def reasons(self) -> list[str]:
        return [] if self.ok else self.data.get("reasons", [])


class McpTools:
    """Uses a new connection for each call, so one failure cannot affect the next call.

    The server keeps no sessions, and naming the protocol version avoids a handshake.
    """

    def __init__(self, url: str, token: str) -> None:
        self._url, self._token = url, token

    async def list(self) -> list[ToolDescription]:
        return (await self._run(lambda client: client.list_tools())).tools

    async def call(self, name: str, arguments: dict[str, Any]) -> ToolResult:
        result = await self._run(lambda client: client.call_tool(name, arguments))
        try:
            data = result.structured_content or json.loads(result.content[0].text)
        except (ValueError, IndexError, AttributeError) as error:
            raise ToolUnavailable("the MCP server sent an unreadable result") from error
        if "internal_error" in data.get("reasons", []):
            raise ToolUnavailable("the MCP server had an internal error")
        return ToolResult(not result.is_error, data)

    async def _run(self, action: Any) -> Any:
        headers = {"Authorization": f"Bearer {self._token}"}
        try:
            async with (
                asyncio.timeout(TOOL_TIMEOUT_SECONDS),
                httpx2.AsyncClient(headers=headers, timeout=TOOL_TIMEOUT_SECONDS) as web,
                Client(
                    streamable_http_client(self._url, http_client=web), mode=LATEST_MODERN_VERSION
                ) as client,
            ):
                return await action(client)
        except (MCPError, httpx2.HTTPError, OSError, RuntimeError, ExceptionGroup) as error:
            raise ToolUnavailable(type(error).__name__) from error
