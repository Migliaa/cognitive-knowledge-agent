import importlib
from pathlib import Path

import pytest

SUBPACKAGES = ["ingestion", "processing", "agent"]


@pytest.mark.parametrize("name", SUBPACKAGES)
def test_subpackage_is_importable(name: str) -> None:
    assert importlib.import_module(f"cognitive_agent.{name}")


def test_no_test_module_declares_all() -> None:
    declaring = [
        path.name
        for path in Path(__file__).parent.glob("*.py")
        if any(line.startswith("__all__") for line in path.read_text("utf-8").splitlines())
    ]

    assert declaring == [], "share fixtures through conftest.py instead of silencing lint"
