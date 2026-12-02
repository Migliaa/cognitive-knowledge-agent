import ast
import importlib.util
from pathlib import Path
from types import ModuleType

ROOT = Path(__file__).resolve().parents[1]
RETRY_PAUSE = "src/cognitive_agent/processing/embedding.py"


def load_hook() -> ModuleType:
    path = ROOT / ".claude" / "hooks" / "post_edit_quality.py"
    spec = importlib.util.spec_from_file_location("post_edit_quality", path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def problems_in(relative: str, source: str) -> list[str]:
    result: list[str] = load_hook().wait_problems(Path("/project") / relative, ast.parse(source))
    return result


def test_sleep_is_reported_outside_the_retry_pause() -> None:
    for call in ("time.sleep(1)", "asyncio.sleep(1)", "sleep(1)"):
        assert len(problems_in("src/other.py", f"def pause():\n    {call}\n")) == 1
    assert problems_in(RETRY_PAUSE, "def _pause():\n    time.sleep(1)\n") == []
    assert problems_in("src/other.py", "def _pause():\n    time.sleep(1)\n") != []


def test_sleep_is_reported_in_other_functions_of_the_same_file() -> None:
    source = "def _pause():\n    time.sleep(1)\n\n\ndef until_ready():\n    time.sleep(1)\n"

    assert len(problems_in(RETRY_PAUSE, source)) == 1


def test_event_wait_is_reported_everywhere() -> None:
    for call in ("threading.Event().wait(1)", "Event().wait(1)"):
        source = f"def pause():\n    {call}\n"
        assert len(problems_in("src/other.py", source)) == 1
        assert len(problems_in(RETRY_PAUSE, source)) == 1
    assert problems_in("src/other.py", "def pause(done):\n    done.wait(1)\n") == []


def test_no_file_waits_without_the_exception() -> None:
    hook = load_hook()
    found = [
        problem
        for folder in ("src", "tests", ".claude/hooks", "scripts")
        for path in sorted((ROOT / folder).rglob("*.py"))
        for problem in hook.wait_problems(
            path, ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        )
    ]

    assert found == []
