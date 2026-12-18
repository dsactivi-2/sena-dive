# CLAUDE.md — pi-listen

@AGENTS.md

## Kurz

Dieses Repo ist die lokale Voice-Steuerung für den Mac (Mikro → Wake-Word „alexa" →
Deepgram-STT → pi-Agent → cua-driver). Die vollständigen Regeln stehen in **AGENTS.md**;
diese Datei verweist nur darauf.

- Vollständige Doku: `docs/DOKUMENTATION.md`
- Analyse & Roadmap: `docs/EMPFEHLUNGEN.md`
- Übergabe/Stand: `docs/HANDOFF.md`
- Offene Issues: `gh issue list -R dsactivi-2/sena-dive`
- Skill: `.claude/skills/pi-listen/SKILL.md` (Symlink auf `.pi/skills/pi-listen/SKILL.md`)
- Pi-Projektprofil: `.pi/` — Start im Repo mit `pi` oder `./pi-profile.sh`

**Vor jeder Änderung:** `git status` prüfen, Branch von `main` anlegen (main ist per Ruleset
geschützt: PR + linear history + required check `tests` → Squash-Merge), Tests laufen lassen
(`python3 -m unittest discover -s tests -v`, `./tests/smoke.sh`, `bash -n`, `./widget/build.sh`) und niemals
Secrets aus `.env` ausgeben oder committen.
