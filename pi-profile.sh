#!/bin/bash
# Startet pi im Repo mit dem Projektprofil (.pi/): Skill, APPEND_SYSTEM, settings/packages, mcp.
set -euo pipefail
cd "$(dirname "$0")"
exec pi "$@"
