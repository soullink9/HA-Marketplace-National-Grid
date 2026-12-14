"""Checks the test coverage that Home Assistant's integration quality scale asks for, file by file.

The Silver rule "test-coverage" wants every module of the integration above 95%, and the Bronze rule
"config-flow-test-coverage" wants the config flow fully covered. A total alone could hide one poorly tested file, so
this reads the JSON report pytest-cov writes (scripts/check.sh asks for it) and checks each file.

    python3 scripts/check_coverage.py dist/coverage.json

Exits non-zero, naming every file below its minimum.
"""

import json
from pathlib import Path
import sys

MINIMUM = 95.0  # percent of statements, for every file
FULL = {"config_flow.py"}  # files that must be covered completely


def problems_in(report):
    """Every file of the integration below its minimum (empty: coverage is fine)."""
    problems = []
    files = report.get("files", {})
    if not files:
        return ["the coverage report lists no files"]
    for path, details in sorted(files.items()):
        covered = details["summary"]["percent_covered"]
        name = Path(path).name
        needed = 100.0 if name in FULL else MINIMUM
        if covered < needed:
            problems.append(f"{path}: {covered:.1f}% covered, needs {needed:.0f}%")
    return problems


def main():
    """Check the report named on the command line."""
    if len(sys.argv) != 2:
        sys.exit("usage: check_coverage.py <coverage.json>")
    problems = problems_in(json.loads(Path(sys.argv[1]).read_text(encoding="utf-8")))
    for problem in problems:
        print(problem, file=sys.stderr)
    if problems:
        sys.exit(1)
    print("Coverage: every file meets the quality scale's minimum.")


if __name__ == "__main__":
    main()
