#!/usr/bin/env bash
# Installs what the checks need, from PyPI: ruff (pinned by version and wheel hashes) and the test requirements
# (pytest-homeassistant-custom-component, pinned exactly; it brings Home Assistant and pytest).
# Used by every workflow that runs the checks, on Gitea and on GitHub, so both install the same things.
#   scripts/install_checks.sh         everything
#   scripts/install_checks.sh lint    ruff only
set -euo pipefail
cd "$(dirname "$0")/.."

python -m pip install --no-cache-dir --require-hashes --only-binary=:all: -r requirements-ci.txt
if [[ "${1:-all}" != "lint" ]]; then
  python -m pip install --no-cache-dir -r requirements_test.txt
fi
