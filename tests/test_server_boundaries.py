import asyncio
import json
import os
import subprocess
import sys
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from mcp import Client, StdioServerParameters
from mcp.client.stdio import stdio_client
from qdrant_client import QdrantClient

from cognitive_agent.processing.embedding import AzureEmbedder
from cognitive_agent.server.app import build_server
from notes_support import FakeEmbedder, write_note
from server_support import Connect, ServerClient, connect, error_of, home, text_of

__all__ = ["connect", "home"]

SOURCE_ROOT = Path(__file__).parents[1] / "src"
SECRET = "s3cr3t-marker"
FAILING_SERVER = f"""
from pydantic import TypeAdapter

from cognitive_agent.server.__main__ import main

calls = []

def broken():
    calls.append(None)
    if len(calls) == 1:
        raise RuntimeError("{SECRET} in an unexpected exception")
    TypeAdapter(int).validate_python("{SECRET} outside the arguments")

raise SystemExit(main(make_embedder=broken))
"""


def environment(project: Path | None) -> dict[str, str]:
    kept = {
        name: value
        for name, value in os.environ.items()
        if name != "COGNITIVE_AGENT_HOME" and not name.startswith("AZURE_")
    }
    kept["PYTHONPATH"] = str(SOURCE_ROOT)
    if project is not None:
        kept["COGNITIVE_AGENT_HOME"] = str(project)
    return kept


def request(identifier: int, method: str, params: Mapping[str, Any]) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": identifier, "method": method, "params": params}


def test_only_protocol_reaches_standard_output(home: Path) -> None:
    handshake = {
        "protocolVersion": "2025-06-18",
        "capabilities": {},
        "clientInfo": {"name": "test", "version": "1"},
    }
    exchanges = [
        request(1, "initialize", handshake),
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        request(2, "tools/list", {}),
        request(3, "tools/call", {"name": "read_note", "arguments": {"name": SECRET}}),
        request(4, "tools/call", {"name": "search_notes", "arguments": {"query": SECRET}}),
        request(5, "tools/call", {"name": "unknown", "arguments": {}}),
    ]
    with subprocess.Popen(
        [sys.executable, "-m", "cognitive_agent.server"],
        env=environment(home),
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        encoding="utf-8",
    ) as server:
        assert server.stdin and server.stdout and server.stderr
        replies = []
        for message in exchanges:
            server.stdin.write(json.dumps(message) + "\n")
            server.stdin.flush()
            if "id" in message:
                replies.append(json.loads(server.stdout.readline()))
        rest, errors = server.communicate("not a protocol message\n", timeout=30)

    assert [reply["id"] for reply in replies] == [1, 2, 3, 4, 5]
    assert all(json.loads(line)["jsonrpc"] == "2.0" for line in rest.splitlines())
    assert errors == ""


def test_errors_and_logs_show_no_content(home: Path, tmp_path: Path) -> None:
    write_note(home / "notes", f"{SECRET}.md", f"---\ncategory: {SECRET}\n---\nbody")
    write_note(home / "notes", "figures/text.png", SECRET)
    script = tmp_path / "failing_server.py"
    script.write_text(FAILING_SERVER, encoding="utf-8")
    log = tmp_path / "stderr.txt"
    calls: list[tuple[str, dict[str, Any]]] = [
        ("search_notes", {"query": "q", "limit": SECRET}),
        ("search_notes", {"query": "q", "category": SECRET}),
        ("save_text", {"text": {"deep": SECRET}, "title": [SECRET], "source": "s"}),
        ("save_text", {"text": SECRET, "title": f"{SECRET}\nmore", "source": "s"}),
        ("read_note", {"name": SECRET}),
        ("get_image", {"name": f"../{SECRET}"}),
        ("get_image", {"name": "text.png"}),
        (SECRET.replace("-", "_"), {}),
        ("search_notes", {"query": SECRET}),
        ("search_notes", {"query": SECRET}),
    ]

    async def exchange() -> list[str]:
        parameters = StdioServerParameters(
            command=sys.executable, args=[str(script)], env=environment(home)
        )
        with log.open("w", encoding="utf-8") as errors:
            async with Client(stdio_client(parameters, errlog=errors)) as client:
                results = [await client.call_tool(name, arguments) for name, arguments in calls]
        assert all(result.is_error for result in results)
        return [text_of(result) for result in results]

    messages = asyncio.run(exchange())

    assert "rejected arguments: limit" in messages[0]
    assert "rejected arguments: category" in messages[1]
    assert "rejected arguments: text, title" in messages[2]
    assert "title must be one non-blank line" in messages[3]
    assert "cannot be read" in messages[4]
    assert messages[8:] == ["Error executing tool search_notes"] * 2
    assert all(SECRET not in message for message in messages)
    written = log.read_text(encoding="utf-8")
    assert SECRET not in written and SECRET.replace("-", "_") not in written
    assert "Traceback" not in written


def test_missing_settings_are_named(connect: Connect, home: Path, tmp_path: Path) -> None:
    file = tmp_path / "file"
    file.write_text("x")
    for project in (None, tmp_path / "absent", file):
        ended = subprocess.run(
            [sys.executable, "-m", "cognitive_agent.server"],
            env=environment(project),
            input="",
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )
        assert ended.returncode == 1 and ended.stdout == ""
        (line,) = ended.stderr.splitlines()
        assert "COGNITIVE_AGENT_HOME" in line

    empty = tmp_path / "empty"
    empty.mkdir()
    bare = connect(empty)
    save = {"text": "t", "title": "t", "source": "s"}
    assert "notes/" in error_of(bare.call("read_note", {"name": "a"}))
    assert "notes/" in error_of(bare.call("get_image", {"name": "a.png"}))
    assert "inbox/ folder is missing" in error_of(bare.call("save_text", save))

    server = build_server(home, lambda: AzureEmbedder.from_environment({}))
    unset = ServerClient(connect.runner, server)
    write_note(home / "notes", "a.md")
    assert "AZURE_OPENAI_ENDPOINT" in error_of(unset.call("search_notes", {"query": "q"}))
    assert not unset.call("read_note", {"name": "a"}).is_error
    assert not unset.call("save_text", save).is_error


def test_busy_index_is_reported(connect: Connect, home: Path) -> None:
    client = connect(home, FakeEmbedder())
    holder = QdrantClient(path=str(home / "qdrant_data"))
    try:
        message = error_of(client.call("search_notes", {"query": "q"}))
    finally:
        holder.close()

    assert "in use by another process" in message
