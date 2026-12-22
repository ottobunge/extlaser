#!/usr/bin/env bash
# Run inside nix develop. The sweep includes low-Z exhaust and grown-frame wiring cases.
set -euo pipefail
cd -- "$(dirname -- "${BASH_SOURCE[0]}")"
exec python -m extlaser.sweep "$@"
