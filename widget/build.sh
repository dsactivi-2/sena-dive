#!/bin/bash
# Baut die Panel-Binaries (Verlauf + Antwort-Panel + Alert-Banner).
set -euo pipefail
cd "$(dirname "$0")"
swiftc -O main.swift -o pi-voice-panel
swiftc -O answer_panel.swift -o pi-answer-panel
swiftc -O alert_panel.swift -o pi-alert-panel
echo "gebaut: $(pwd)/pi-voice-panel + pi-answer-panel + pi-alert-panel"
