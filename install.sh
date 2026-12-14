#!/usr/bin/env bash
# Installs the kit for the profile in local/profile.json (or --profile <file>). Run it inside WSL/Linux.
set -euo pipefail
exec python3 "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/tools/install.py" "$@"
