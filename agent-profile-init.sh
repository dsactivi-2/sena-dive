#!/bin/bash
# Richtet das Pi-Projektprofil (.pi/) + Start-Wrapper + globalen Alias für ein Repo ein.
# Aufruf: pi-agent-init [--name ALIAS] [--no-alias] [--no-skill] [REPO_PFAD]
# Idempotent: vorhandene Dateien werden nicht überschrieben.
set -euo pipefail
NAME=""
NO_ALIAS=0
NO_SKILL=0
REPO=""
while [ $# -gt 0 ]; do
  case "$1" in
    --name) NAME="${2:?--name braucht einen Wert}"; shift 2 ;;
    --no-alias) NO_ALIAS=1; shift ;;
    --no-skill) NO_SKILL=1; shift ;;
    -h|--help) sed -n '2,5p' "$0"; exit 0 ;;
    *) REPO="$1"; shift ;;
  esac
done
REPO="$(cd "${REPO:-.}" && pwd)"
NAME="${NAME:-$(basename "$REPO")}"
command -v pi >/dev/null || { echo "FEHLER: pi nicht im PATH" >&2; exit 1; }
mkdir -p "$REPO/.pi/skills"

written=""; skipped=""
put() { # put <datei> <<<inhalt
  local dest="$1" content; content="$(cat)"
  if [ -e "$dest" ]; then skipped="$skipped $dest"; return; fi
  printf '%s\n' "$content" > "$dest"; written="$written $dest"
}

put "$REPO/.pi/settings.json" <<'EOF'
{
  "packages": []
}
EOF

put "$REPO/.pi/APPEND_SYSTEM.md" <<EOF
# Projektprofil ${NAME} (Pi)

Du arbeitest im Repo \`${REPO}\` — dieses Profil gilt nur hier:
- Regeln: \`AGENTS.md\` / \`CLAUDE.md\` (falls vorhanden) · Doku: \`README.md\` / \`docs/\`
- Projekt-Skill: \`.pi/skills/${NAME}/SKILL.md\` (bei Bedarf mit Projektdetails füllen)
- Projektgebundene Skills/Erweiterungen/MCPs liegen unter \`.pi/\` und werden mit dem Repo committet:
  \`pi install -l <source>\` → \`.pi/settings.json\`, \`pi mcp add -l ...\` → \`.pi/mcp.json\`, eigene Skills → \`.pi/skills/\`.
- Niemals Secrets ausgeben/committen; vor Push Tests/CI prüfen.
EOF

if [ "$NO_SKILL" -eq 0 ]; then
  mkdir -p "$REPO/.pi/skills/${NAME}"
  put "$REPO/.pi/skills/${NAME}/SKILL.md" <<EOF
---
name: ${NAME}
description: "Arbeiten im Projekt ${NAME} (${REPO}). Laden, bevor du in diesem Repo Code, Config, Tests oder Doku änderst, Fehler analysierst oder das System startest/stoppst."
---

# ${NAME}

- **Projektregeln:** \`AGENTS.md\` / \`CLAUDE.md\` (falls vorhanden) zuerst lesen; Doku \`README.md\` / \`docs/\`.
- **Profil:** Dieses Verzeichnis \`.pi/\` gilt nur für dieses Repo (\`pi-agent-init\` hat es angelegt).
- **Arbeitsweise:** Branch anlegen → Änderung + Tests → PR/CI-Regeln des Repos beachten → keine Secrets ausgeben/committen.
- **Projektspezifische Details hier ergänzen:** Architektur, wichtige Befehle, Fallen, Anlaufstellen.
EOF
fi

put "$REPO/pi-profile.sh" <<EOF
#!/bin/bash
# Startet pi im Repo mit dem Projektprofil (.pi/).
set -euo pipefail
cd "\$(dirname "\$0")"
exec pi "\$@"
EOF

put "$REPO/install-agent-alias.sh" <<'EOF'
#!/bin/bash
# Erstellt einen globalen Agent-Alias in ~/.local/bin/<name>, der von jedem Pfad aus
# pi im Repo mit dem Projektprofil (.pi/) startet. Aufruf: ./install-agent-alias.sh [name]
set -euo pipefail
REPO="$(cd "$(dirname "$0")" && pwd)"
NAME="${1:-$(basename "$REPO")}"
BIN="$HOME/.local/bin"
TARGET="$BIN/$NAME"
mkdir -p "$BIN"
if [ -e "$TARGET" ] && ! grep -q "^# Agent-Alias:" "$TARGET" 2>/dev/null; then
  echo "FEHLER: $TARGET existiert bereits und ist kein Agent-Alias (nicht überschrieben)" >&2
  exit 1
fi
cat > "$TARGET" <<WRAPPER
#!/bin/bash
# Agent-Alias: startet pi im Repo $REPO mit dem Projektprofil (.pi/).
exec "$REPO/pi-profile.sh" "\$@"
WRAPPER
chmod +x "$TARGET"
echo "Alias installiert: $TARGET"
echo "  -> cd $REPO && pi (Projektprofil .pi/)"
EOF
chmod +x "$REPO/pi-profile.sh" "$REPO/install-agent-alias.sh"

if [ -f "$REPO/.gitignore" ]; then
  if ! grep -q '^\.pi/npm/$' "$REPO/.gitignore"; then
    printf '\n.pi/npm/\n' >> "$REPO/.gitignore"
    written="$written $REPO/.gitignore(.pi/npm/)"
  fi
elif [ -d "$REPO/.git" ]; then
  printf '.pi/npm/\n' > "$REPO/.gitignore"
  written="$written $REPO/.gitignore"
fi

if [ "$NO_ALIAS" -eq 0 ]; then
  "$REPO/install-agent-alias.sh" "$NAME" >/dev/null
fi

echo "Repo: $REPO"
if [ "$NO_ALIAS" -eq 0 ]; then echo "Alias: $NAME (~/.local/bin/$NAME)"; else echo "Alias: keiner (--no-alias)"; fi
[ -n "$written" ] && echo "Neu:$written"
[ -n "$skipped" ] && echo "Vorhanden (nicht überschrieben):$skipped"
echo "Nächste Schritte: Skill .pi/skills/${NAME}/SKILL.md projektspezifisch füllen, dann committen."
