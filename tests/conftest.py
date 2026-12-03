import asyncio
import socket
from collections.abc import Iterator
from pathlib import Path
from typing import NoReturn

import pytest

from server_support import Connect


@pytest.fixture
def refuse_network(monkeypatch: pytest.MonkeyPatch) -> None:
    def refuse(*arguments: object, **options: object) -> NoReturn:
        raise AssertionError("tests must not open network connections")

    monkeypatch.setattr(socket.socket, "connect", refuse)
    monkeypatch.setattr(socket.socket, "connect_ex", refuse)
    monkeypatch.setattr(socket, "create_connection", refuse)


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
