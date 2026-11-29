#!/bin/sh
# Synthetic StateLore session. Unix shell only; the same CLI commands work on Windows.
# The script creates a temporary project, writes one decision and one handoff, then deletes the temp directory.
set -eu

ROOT=$(CDPATH= cd -- "$(dirname "$0")/.." && pwd)
export PYTHONPATH="${ROOT}/src${PYTHONPATH:+:$PYTHONPATH}"

if command -v python3 >/dev/null 2>&1; then
  PY=python3
elif command -v python >/dev/null 2>&1; then
  PY=python
else
  echo "Python 3.11+ is required." >&2
  exit 1
fi

WORK=$(mktemp -d)
cleanup() {
  rm -rf "$WORK"
}
trap cleanup EXIT

mkdir "$WORK/project"
printf 'Synthetic project notes for the demo.\n' > "$WORK/project/notes.txt"
cd "$WORK/project"

"$PY" -m statelore init --local
"$PY" -m statelore note \
  --kind decision \
  --confidence verified \
  --topic storage \
  --title "Keep notes in Markdown" \
  --evidence "The record is a file in .statelore/records" \
  --body "The source of truth stays readable without the CLI." \
  --no-git
"$PY" -m statelore handoff \
  --task demo-task \
  --summary "Recorded the storage decision" \
  --achieved "Saved one verified decision" \
  --evidence "The note command exited 0" \
  --next-step "Run statelore check" \
  --no-git
"$PY" -m statelore brief --task demo-task
"$PY" -m statelore check
"$PY" -m statelore search "Markdown"
