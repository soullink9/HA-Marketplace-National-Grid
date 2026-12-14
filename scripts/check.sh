#!/usr/bin/env bash
# Runs the checks a change must pass, in the order CONTRIBUTING.md lists them: lint and format (ruff), strict type
# checking (mypy, against Home Assistant's own type hints), the tests (pytest, against a real Home Assistant) with
# coverage checked file by file, then building and checking the release zip.
# Used by every workflow that runs the checks, on Gitea and on GitHub, so both run exactly the same thing.
# Run scripts/install_checks.sh first (once).
#   scripts/check.sh          everything
#   scripts/check.sh lint     ruff only (GitHub's CI runs lint and tests as separate jobs)
#   scripts/check.sh tests    types, the tests and the zip (mypy needs Home Assistant, installed with the tests)
set -euo pipefail
cd "$(dirname "$0")/.."
what="${1:-all}"

if [[ "$what" == "all" || "$what" == "lint" ]]; then
  ruff check
  ruff format --check
fi
if [[ "$what" == "all" || "$what" == "tests" ]]; then
  # Settings in pyproject.toml: Home Assistant core's strict ones (the quality scale's "strict-typing" rule).
  python -m mypy
  # The quality scale asks for over 95% coverage in every file and all of the config flow; check_coverage.py
  # checks each file. The report goes in dist/, which is ignored and rebuilt by build_package.py below.
  mkdir -p dist
  python -m pytest -p no:cacheprovider --cov=custom_components/nationalgrid --cov-report=term-missing \
    --cov-report=json:dist/coverage.json
  python scripts/check_coverage.py dist/coverage.json
  python scripts/build_package.py
fi
