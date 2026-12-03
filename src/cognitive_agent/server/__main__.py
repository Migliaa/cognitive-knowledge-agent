import logging
import os
import sys
from collections.abc import Callable
from pathlib import Path

from cognitive_agent.processing.embedding import AzureEmbedder, Embedder
from cognitive_agent.server.app import build_server

_HOME_VARIABLE = "COGNITIVE_AGENT_HOME"


def main(make_embedder: Callable[[], Embedder] = AzureEmbedder.from_environment) -> int:
    home = os.environ.get(_HOME_VARIABLE, "").strip()
    if not home or not Path(home).is_dir():
        print(f"error: {_HOME_VARIABLE} must name the project folder", file=sys.stderr)
        return 1
    server = build_server(Path(home), make_embedder)
    _drop_traceback_records()
    server.run("stdio")
    return 0


def _drop_traceback_records() -> None:
    """A traceback quotes the exception, whose message may hold note text or a key."""
    for handler in logging.getLogger().handlers:
        handler.addFilter(lambda record: not record.exc_info)


if __name__ == "__main__":
    raise SystemExit(main())
