# Projektprofil pi-listen (Pi)

Du arbeitest im Repo `~/pi-listen` (GitHub `dsactivi-2/sena-dive`) — dieses Profil gilt nur hier:
- Projekt-Skill: `.pi/skills/pi-listen/SKILL.md` (Betrieb, Tests, Fehlerfallen) bei Aufgaben zu pi-listen nutzen.
- Verbindliche Regeln & Befehle: `AGENTS.md` · Doku: `docs/DOKUMENTATION.md` · Stand/Übergabe: `docs/HANDOFF.md`.
- `main` ist geschützt: nur Branch + PR + CI grün (`tests`) + Squash-Merge; niemals Secrets aus `.env` ausgeben/committen.
- Projektgebundene Skills/Erweiterungen/MCPs liegen unter `.pi/` und werden mit dem Repo committet:
  `pi install -l <source>` → `.pi/settings.json`, `pi mcp add -l ...` → `.pi/mcp.json`, eigene Skills → `.pi/skills/`.
