"""Check that TESTS.md and the test suite name the same tests.

    python scripts/check_tests_map.py [--map TESTS.md] [--tests tests]
                                      [--glob 'test_*.py'] [--pattern REGEX] [--name REGEX]

Every test found in the code must appear in the map, every test name in the map must still
exist in the code, and no name may be defined twice, because the map could not tell the two
tests apart. Exits 1 and lists the problems, 0 when there are none.

The defaults fit pytest. For another language change --glob (which files hold tests),
--pattern (a regex whose first group captures a test name in those files) and --name (what a
test name looks like inside backticks in the map).
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--map", default="TESTS.md")
    parser.add_argument("--tests", default="tests")
    parser.add_argument("--glob", default="test_*.py")
    parser.add_argument("--pattern", default=r"^\s*(?:async\s+)?def\s+(test_\w+)")
    parser.add_argument("--name", default=r"test_\w+")
    args = parser.parse_args()

    pattern = re.compile(args.pattern, re.MULTILINE)
    in_code: dict[str, list[Path]] = {}
    for path in sorted(Path(args.tests).rglob(args.glob)):
        for match in pattern.finditer(path.read_text(encoding="utf-8")):
            in_code.setdefault(match.group(1), []).append(path)

    name = re.compile(args.name)
    text = Path(args.map).read_text(encoding="utf-8")
    in_map = {token for token in re.findall(r"`([^`\n]+)`", text) if name.fullmatch(token)}

    missing = sorted(set(in_code) - in_map)
    stale = sorted(in_map - set(in_code))
    repeated = sorted(test for test, paths in in_code.items() if len(paths) > 1)
    for test in missing:
        print(f"not in {args.map}: {test} ({in_code[test][0].as_posix()})")
    for test in stale:
        print(f"in {args.map} but not in the code: {test}")
    for test in repeated:
        places = ", ".join(path.as_posix() for path in in_code[test])
        print(f"defined more than once, rename: {test} ({places})")
    if missing or stale or repeated:
        return 1
    print(f"{args.map} names all {len(in_code)} tests")
    return 0


if __name__ == "__main__":
    sys.exit(main())
