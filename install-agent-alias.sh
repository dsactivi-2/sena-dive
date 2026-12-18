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
case ":$PATH:" in
  *":$BIN:"*) ;;
  *) echo "Hinweis: $BIN ist nicht im PATH — in ~/.zshrc ergänzen: export PATH=\"\$HOME/.local/bin:\$PATH\"" ;;
esac
