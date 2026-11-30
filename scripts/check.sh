#!/usr/bin/env bash
# Runs the checks a change must pass, in the order CONTRIBUTING.md lists them: lint and format (ruff), the
# tests (pytest, against a real Home Assistant), then building and checking the release zip.
# Used by every workflow that runs the checks, on Gitea and on GitHub, so both run exactly the same thing.
# Run scripts/install_checks.sh first (once).
#   scripts/check.sh          everything
#   scripts/check.sh lint     ruff only (GitHub's CI runs lint and tests as separate jobs)
#   scripts/check.sh tests    the tests and the zip
set -euo pipefail
cd "$(dirname "$0")/.."
what="${1:-all}"

if [[ "$what" == "all" || "$what" == "lint" ]]; then
  ruff check
  ruff format --check
fi
if [[ "$what" == "all" || "$what" == "tests" ]]; then
  python -m pytest -p no:cacheprovider
  python scripts/build_package.py
fi
