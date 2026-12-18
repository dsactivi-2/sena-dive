# HANDOFF — pi-listen (Stand: 2026-12-18)

## Kurzstatus

Das Projekt läuft: lokale Voice-Steuerung für macOS — **Wake-Word „Alexa" (openWakeWord, lokal)
→ Intent Gate → Deepgram Live-STT (`nova-3-general`, de) → eigene pi-RPC-Instanz (headless)
→ cua-driver (Desktop) / bash (API)**. Kein Hermes, kein TTS.

- Repo: `~/pi-listen` · GitHub: `https://github.com/dsactivi-2/sena-dive` (public)
- `main` ist geschützt (Ruleset `main protection`: deletion, non_fast_forward, pull_request mit
  Thread-Resolution, `required_linear_history`, required status check `tests`) → nur Branch+PR+Squash.
- CI: `.github/workflows/ci.yml` → Job `tests` (py_compile, `bash -n`, WakeGate-Unittests, Swift-Build,
  pip-audit `--disable-pip --no-deps` auf `requirements*.txt`).
- Laufende Dienste (nach `./start.sh`): Listener `pi_listen.py`, Wecker `wake_oww.py` (`.venv-oww`),
  pi-RPC-Session (cwd `/Users/Shared/pi-voice`), 3 Panels (`pi-voice-panel`, `pi-answer-panel`,
  `pi-alert-panel`).
- Aktive Konfiguration (`.env`, gitignored): `PI_STT_ENGINE=deepgram`, `PI_STT_ACTIVE=wake`,
  `PI_LANG=de`, Wake `alexa` (openWakeWord), Gate-Fenster 120 s, `PI_VOICE_WIDGET=true`,
  `PI_ANSWER_HIDE_S=20`, `PI_ALERT_HIDE_S=25`, JEV default ON (TypeSafe direct).

## Was zuletzt passiert ist

- Mikrofon-Bug (hängender ffmpeg nach Gerätewechsel) behoben: SIGKILL + Daten-Watchdog + sauberes
  `stop.sh`; Error-Log `logs/errors.log`, Alert-Datei `runtime/alert.json`, rotes Banner `pi-alert-panel`.
- Doku + Tests + CI + pip-audit + Ruleset ergänzt (Commits `5c86a26`, `e0e410c`, `899aae0`,
  `f4cd4b7`, `f4cd4b7`/`2184b45`-Historie).
- Alle offenen Punkte als GitHub-Issues dokumentiert (siehe unten).

## So übernimmst du (für den nächsten Agenten)

1. `cd ~/pi-listen && git pull && git log --oneline -10 && git status`
2. Starte mit dem Projektprofil: `pi-listen` (Alias in `~/.local/bin`, von jedem Pfad aus; andere Repos: `pi-agent-init [--name ALIAS] [REPO]`) oder `cd ~/pi-listen && ./pi-profile.sh` (lädt `.pi/` automatisch: Skill,
   APPEND_SYSTEM, settings/packages). Einlesen: **AGENTS.md** (Regeln), **docs/DOKUMENTATION.md** (alles),
   **docs/EMPFEHLUNGEN.md** (Roadmap), **.pi/skills/pi-listen/SKILL.md** (Skill).
3. Offene Aufgaben: `gh issue list -R dsactivi-2/sena-dive --state open`
4. Vor Änderung: Branch anlegen (`git checkout -b <typ/name>`), PR erstellen, CI abwarten
   (`gh pr checks <nr>`), Squash-Merge (`gh pr merge <nr> --squash --delete-branch`).
5. Tests: siehe AGENTS.md / `docs/DOKUMENTATION.md` §11.

## Offene Issues (Stand 18.12.2026)

| # | Thema | Prio |
|---|---|---|
| [#5](https://github.com/dsactivi-2/sena-dive/issues/5) | Secrets rotieren (TypeSafe/Cloudflare — im Chat sichtbar) | **deine Aufgabe** |
| [#6](https://github.com/dsactivi-2/sena-dive/issues/6) | Alert-Banner im Ernstfall prüfen (sichtbar/lesbar?) | mittel |
| [#7](https://github.com/dsactivi-2/sena-dive/issues/7) | Bootstrap `install.sh` (venvs, Modelle, brew, setup-jev, .env, cua-config) | hoch |
| [#8](https://github.com/dsactivi-2/sena-dive/issues/8) | ✅ 26 Unit-Tests + Smoke-Skript (`tests/smoke.sh`) | erledigt |
| [#9](https://github.com/dsactivi-2/sena-dive/issues/9) | ✅ Aufräumen: Vosk-Modell entfernt, `widget/build.sh`-Echo gefixt | erledigt |
| [#10](https://github.com/dsactivi-2/sena-dive/issues/10) | Log-Rotation (`logs/*.log`, `pi-events.jsonl`) | mittel |
| [#11](https://github.com/dsactivi-2/sena-dive/issues/11) | Versionen pi/pi-cua/cua-driver in Doku + Update-Prozedur | klein |
| [#12](https://github.com/dsactivi-2/sena-dive/issues/12) | Optional: wöchentlicher pip-audit-Cron | optional |
| [#13](https://github.com/dsactivi-2/sena-dive/issues/13) | Optional: Dependabot für requirements*.txt | optional |
| [#14](https://github.com/dsactivi-2/sena-dive/issues/14) | Optional: uv-Lock mit Hashes (Variante C) | optional |

**Empfohlene Reihenfolge:** #9 → #8 → #7 → #6 → #10 → #11 → optional #12/#13/#14. #5 ist
Nutzer-Aktion (Keys). **Nicht** Secrets aus `.env` ausgeben; `.env` bleibt gitignored.

## Fallen (aus Erfahrung)

- Mikrofon-Indizes verschieben sich (AirPods ↔ MacBook ↔ Teams Audio): Auto-Follow nutzt
  `default_input_name()` (system_profiler); Wechsel wird erkannt; Watchdog bei >6 s ohne Audio.
- `.env` überschreibt ENV-Variablen (load_dotenv ist autoritativ) — Test-Overrides beachten.
- `pkill -f "<eigener Name>"` killt die eigene Shell-Zeile; `stop.sh` nutzt `pkill -x`/saubere Muster.
- Deepgram: `diarize` + `diarize_model` → 400; `keywords` nicht mit Nova 3; `redact`/`dictation` nicht de.
- JEV-Patch liegt in node_modules (`@edlsh/cua-core/dist/jev.js`) — nach `pi update` `./setup-jev.sh`.
- Voice-pi ist headless (keine Sprachausgabe); Antworten erscheinen im Antwort-Panel (20 s),
  Verlauf im Voice-Panel; Alerts im roten Banner (25 s) + `logs/errors.log`.
- Wake-Modus (`PI_STT_ACTIVE=wake`): nur openWakeWord weckt; Transkript-Weckwörter nur bei `always`.
