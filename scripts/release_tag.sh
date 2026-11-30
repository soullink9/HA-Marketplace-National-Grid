#!/usr/bin/env bash
# Prints the tag and commit a Gitea release run is for, as "tag=..." and "commit=..." lines for $GITHUB_OUTPUT.
# A pushed tag names itself; a Run workflow start passes the version it was given (a "v" typed by mistake is fine).
# release_notes.py then refuses anything that isn't a date version, before the tag reaches a file name or an API.
#   scripts/release_tag.sh [version typed on the Run workflow form]
set -euo pipefail

if [[ "$GITHUB_EVENT_NAME" == "push" ]]; then
  tag="$GITHUB_REF_NAME"
else
  version="${1:-}"
  tag="v${version#[vV]}"
fi
echo "tag=$tag"
echo "commit=$(git rev-parse HEAD)"
