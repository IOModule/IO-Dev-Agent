#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
exec python3 -m io_dev_agent.cli gui --port 8765 "$@"
