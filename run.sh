#!/usr/bin/env bash
# Launch APC Mini LED controller (GTK window when DISPLAY is set)
set -euo pipefail
DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
export PYTHONPATH="${DIR}${PYTHONPATH:+:$PYTHONPATH}"
export PYTHONUNBUFFERED=1
exec python3 -m apc_mini "$@"
