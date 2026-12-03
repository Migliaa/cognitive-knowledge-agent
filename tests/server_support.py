import asyncio
from collections.abc import Iterator, Mapping
from pathlib import Path
from typing import Any

import pytest
from mcp import Client
from mcp.server.mcpserver import MCPServer
from mcp_types import CallToolResult, TextContent, Tool

from cognitive_agent.processing.embedding import Embedder
from cognitive_agent.server.app import build_server
from notes_support import FakeEmbedder


class ServerClient:
    """Calls a server through the SDK's in-process client."""

    def __init__(self, runner: asyncio.Runner, server: MCPServer) -> None:
        self._runner = runner
        self._server = server

    def call(self, tool: str, arguments: Mapping[str, Any]) -> CallToolResult:
        async def exchange() -> CallToolResult:
            async with Client(self._server) as client:
                return await client.call_tool(tool, dict(arguments))

        return self._runner.run(exchange())

    def tools(self) -> list[Tool]:
        async def exchange() -> list[Tool]:
            async with Client(self._server) as client:
                return (await client.list_tools()).tools

        return self._runner.run(exchange())


class Connect:
    def __init__(self, runner: asyncio.Runner) -> None:
        self.runner = runner

    def __call__(self, home: Path, embedder: Embedder | None = None) -> ServerClient:
        chosen = embedder or FakeEmbedder()
        return ServerClient(self.runner, build_server(home, lambda: chosen))


@pytest.fixture
def connect(request: pytest.FixtureRequest) -> Iterator[Connect]:
    with asyncio.Runner() as runner:
        # On Windows the event loop connects a socket pair to itself while it is created.
        runner.get_loop()
        request.getfixturevalue("refuse_network")
        yield Connect(runner)


@pytest.fixture
def home(tmp_path: Path) -> Path:
    folder = tmp_path / "home"
    (folder / "notes").mkdir(parents=True)
    (folder / "inbox").mkdir()
    return folder


def text_of(result: CallToolResult) -> str:
    return "\n".join(item.text for item in result.content if isinstance(item, TextContent))


def data_of(result: CallToolResult) -> Any:
    assert not result.is_error, text_of(result)
    assert result.structured_content is not None
    return result.structured_content.get("result", result.structured_content)


def error_of(result: CallToolResult) -> str:
    assert result.is_error
    return text_of(result)
