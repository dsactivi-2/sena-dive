# AGENTS.md — pi-listen

**Projekt:** lokale Voice-Steuerung für macOS — Mikro → Wake-Word (openWakeWord, lokal) →
Intent Gate → Deepgram-STT (Default) bzw. Soniox → `pi --mode rpc` (eigene Voice-Instanz) →
cua-driver (Maus/Tastatur/Bildschirm) oder `bash` (API). Kein Hermes, kein TTS.

- **Vollständige Doku:** [`docs/DOKUMENTATION.md`](docs/DOKUMENTATION.md)
- **Analyse & Roadmap:** [`docs/EMPFEHLUNGEN.md`](docs/EMPFEHLUNGEN.md)
- **Übergabe/Stand:** [`docs/HANDOFF.md`](docs/HANDOFF.md)
- **Skill für Agenten:** [`.pi/skills/pi-listen/SKILL.md`](.pi/skills/pi-listen/SKILL.md) (`.claude/skills/pi-listen` ist Symlink dorthin)
- **Pi-Projektprofil:** `.pi/` (Skill, `APPEND_SYSTEM.md`, `settings.json`; Start: `cd ~/pi-listen && pi`, `./pi-profile.sh` oder globaler Alias `pi-listen`; Alias einrichten: `./install-agent-alias.sh [name]`; andere Repos: `pi-agent-init [--name ALIAS] [REPO]`)
- **Offene Aufgaben:** GitHub Issues — `gh issue list -R dsactivi-2/sena-dive`

## Befehle (verifiziert)

```bash
./start.sh                 # Listener + Wecker + Voice-pi + Panels starten
./stop.sh                  # alles stoppen (inkl. Reste: wake_oww, ffmpeg, Panels)
tail -f logs/listen.log    # Live: STT [end]: … / Gate … / pi: tool … / pi sagt: …
tail -f logs/errors.log    # nur Fehler (auch runtime/alert.json → rotes Banner)

python3 -m unittest discover -s tests -v     # 26 Unit-Tests (WakeGate, .env, Deepgram-Params, MicWatchdog)
./tests/smoke.sh            # lokal: Syntax + Tests + Wake-Simulation (TTS-Audio)
python3 -m py_compile pi_listen.py wake_oww.py
for f in start.sh stop.sh setup-jev.sh pi-profile.sh install-agent-alias.sh agent-profile-init.sh widget/build.sh widget/run.sh tests/smoke.sh; do bash -n "$f"; done
./widget/build.sh          # 3 Swift-Panels (pi-voice-panel, pi-answer-panel, pi-alert-panel)
pip-audit --disable-pip --no-deps -r requirements.txt
pip-audit --disable-pip --no-deps -r requirements-oww.txt

# Tests ohne Mikro:
.venv/bin/python pi_listen.py --engine deepgram --audio-file X.pcm --no-pi   # PCM s16le 16k mono
.venv-oww/bin/python wake_oww.py --model alexa --audio-file alexa.pcm        # Wake-Simulation
```

## Regeln (harte Fakten)

- **`main` ist geschützt** (GitHub-Ruleset `main protection`): kein direkter Push, kein Force-Push,
  kein Löschen, `required_linear_history`, Thread-Resolution, required check **`tests`**.
  → Immer **Branch + PR** (`gh pr create`), CI grün abwarten, **Squash-Merge** (`gh pr merge N --squash --delete-branch`).
- **Secrets:** `~/pi-listen/.env` ist gitignored und enthält Deepgram-/Soniox-/TypeSafe-Keys.
  Nichts daraus in Doku, Logs, Commits oder Issues. Vorlage: `.env.example`.
- **Engine exklusiv:** `PI_STT_ENGINE=deepgram` (Default, `nova-3-general`, DE) oder `soniox` (`stt-rt-v6`).
  `PI_STT_ACTIVE=wake` (Standard): Deepgram verbindet erst bei Wake; `always`: dauerhaft.
  `wake` ist nur mit Deepgram implementiert.
- **Mikro:** nie blind Index 0 annehmen (AirPods/Teams Audio verschieben die Indizes). Der Listener
  folgt dem System-Default per `default_input_name()`; bei Wechsel oder >6 s ohne Daten → Watchdog
  killt ffmpeg (SIGKILL) + startet neu (bei keinem Audio: `log_error` → Banner).
- **Nicht `pkill -f "<eigener Name>"`** aus Shell-Kommandos nutzen (killt die eigene zsh-Zeile);
  `stop.sh` nutzt `pkill -x`/gezielte Muster und killt auch ffmpeg/wake_oww/Panels.
- **`.env` ist autoritativ:** `load_dotenv` überschreibt geerbte ENV-Variablen (z. B. `PI_GATE_MODE`).
  Tests mit ENV-Override brauchen angepasste `.env` oder direktes Patch-/Unit-Test-Setup.
- **Voice-pi:** startet mit `pi --mode rpc --no-skills --no-mcp --tools desktop_observe,desktop_act,desktop_driver,bash,read`
  (ENV `PI_VOICE_TOOLS`), cwd `/Users/Shared/pi-voice`, Instruktion `/Users/Shared/pi-voice/AGENTS.md`
  (Kopie: `voice-AGENTS.md`). JEV default ON via `/desktop jev on`; Credential TypeSafe direct
  (`TYPESAFE_API_KEY` + `~/.pi/agent/cua.json` + `setup-jev.sh`-Patch in cua-core).
  Nach `pi update`: `./setup-jev.sh` erneut ausführen.
- **Deepgram:** `diarize` und `diarize_model` NIE kombinieren (HTTP 400); `DEEPGRAM_KEYWORDS` nicht bei
  Nova 3 (→ `DEEPGRAM_KEYTERMS`); `DEEPGRAM_REDACT`/`DEEPGRAM_DICTATION` nicht für `de`.
- **Tests/Panels:** Swift ohne Xcode-Projekt (`widget/build.sh` → `swiftc -O`). Einheitliche Logzeilen
  `HH:MM:SS …`; Deutsch in Kommentaren/Logs.

## Aufbau (Kurz)

| Pfad | Zweck |
|---|---|
| `pi_listen.py` | Bridge: .env, Mikro-Auto-Follow, WakeGate, Deepgram/Soniox, PiRPC, Fehlerlog/Alert |
| `wake_oww.py` | lokaler openWakeWord-Wecker (`.venv-oww`, Modell `alexa`, schreibt `runtime/wake.ts`) |
| `widget/` | AppKit-Panels (`main.swift` Verlauf, `answer_panel.swift`, `alert_panel.swift`) + build.sh |
| `start.sh` / `stop.sh` | Daemon-Steuerung |
| `setup-jev.sh` | JEV-Patch (cua-core → TypeSafe) + `~/.pi/agent/cua.json` |
| `.env.example` | Vorlage aller ENV-Variablen (Doku-Tabelle in `docs/DOKUMENTATION.md` §5) |
| `requirements*.txt` | pip-freeze-Listen (.venv / .venv-oww) für pip-audit |
| `tests/test_wakegate.py` | Unit-Tests Intent Gate |
| `tests/test_core.py` | Unit-Tests .env-Loader, Deepgram-Parameter-Builder, MicWatchdog |
| `tests/smoke.sh` | lokaler Smoke-Test (Syntax, Tests, Wake-Simulation per TTS) |
| `.github/workflows/ci.yml` | CI-Job `tests`: py_compile, bash -n, unittest, Swift-Build, pip-audit |
| `docs/` | Doku, Empfehlungen, Handoff |

## Konventionen

- Änderungen nur auf Branch + PR; Doku (README/docs) mitpflegen; CI muss grün sein.
- Keine Secrets/Logs/`.venv*`/`models`/Binaries committen (`.gitignore`).
- Neue ENV-Variable → in `.env.example` + Doku-Tabelle + im Code dokumentieren.
- getestet: `python3 -m unittest discover -s tests -v` (26 Tests); `./tests/smoke.sh`; Live-Smoke: `./stop.sh && ./start.sh`
  + Logs prüfen; siehe `docs/DOKUMENTATION.md` §11.
