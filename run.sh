#!/usr/bin/env bash
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
args=()
for item in "$@"; do
  if [ -e "$item" ]; then
    args+=("$(cd "$(dirname "$item")" && pwd)/$(basename "$item")")
  else
    args+=("$item")
  fi
done
cd "$here"
python_bin="${PYTHON:-python3}"
if [ ! -x .venv/bin/python ]; then
  echo "Setting up (first run only)..."
  "$python_bin" -m venv .venv
fi
if ! .venv/bin/python -c "import pandas, pyarrow" >/dev/null 2>&1; then
  .venv/bin/python -m pip install -q --upgrade pip
  .venv/bin/python -m pip install -q -r requirements.txt
fi
exec .venv/bin/python -m sahicart ${args[@]+"${args[@]}"}
