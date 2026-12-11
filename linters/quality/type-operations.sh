#!/usr/bin/env bash
set -euo pipefail

python="$1"
MYPYPATH=scripts "$python" -m mypy --strict --explicit-package-bases scripts/operations/clean_workspace.py scripts/operations/gates
entries=()
for entry in scripts/operations/*.py; do
  if [[ "$entry" != */clean_workspace.py ]]; then
    entries+=("$entry")
  fi
done
MYPYPATH=scripts/operations "$python" -m mypy --strict --explicit-package-bases "${entries[@]}"
