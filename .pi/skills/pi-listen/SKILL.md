---
name: pi-listen
description: "Arbeiten am pi-listen-Projekt (lokale macOS-Voice-Steuerung: Wake-Word alexa -> Intent Gate -> Deepgram/Soniox STT -> pi-RPC-Agent -> cua-driver). Laden, bevor du in ~/pi-listen Code, Config, Panels, Tests oder Doku änderst, Fehler analysierst oder das System startest/stoppst."
---

# pi-listen — Operator- & Entwickler-Skill

## Was das ist
Lokale Voice-Steuerung für macOS: Mikrofon → **openWakeWord** (lokal, Modell `alexa`) → **Intent Gate**
(Weckwort + 120-s-Fenster) → **Deepgram** Live-STT (`nova-3-general`, de; alternativ Soniox `stt-rt-v6`) →
**eigene pi-RPC-Instanz** (cwd `/Users/Shared/pi-voice`, `--no-skills --no-mcp`, Tools
`desktop_observe,desktop_act,desktop_driver,bash,read`, JEV default ON) → **cua-driver** (Maus/Tastatur/Bildschirm)
oder `bash` (API). Antworten in 3 AppKit-Panels (Verlauf, Antwort 20 s, Fehler-Banner 25 s). Kein Hermes, kein TTS.

## Wo was liegt
| Pfad | Inhalt |
|---|---|
| `~/pi-listen/pi_listen.py` | Bridge: .env, Mikro-Auto-Follow+Watchdog, WakeGate, Deepgram/Soniox, PiRPC, log_error |
| `wake_oww.py` | lokaler Wecker (`.venv-oww`, openWakeWord ONNX) |
| `widget/` | Swift-Panels (`main.swift`, `answer_panel.swift`, `alert_panel.swift`, `build.sh`) |
| `~/pi-listen/.env` | **lokal, gitignored** — Keys + Config (Vorlage `.env.example`, Doku §5) |
| `logs/listen.log` | Live-Log (STT, Gate, pi-Tools, pi sagt) |
| `logs/errors.log` + `runtime/alert.json` | Fehler → rotes Banner |
| `docs/DOKUMENTATION.md` | vollständige Doku (Architektur, ENV, Troubleshooting) |
| `docs/EMPFEHLUNGEN.md` | Roadmap 5 Stufen |
| `docs/HANDOFF.md` | Übergabe/Stand + offene Issues |
| `/Users/Shared/pi-voice/AGENTS.md` | Instruktion der Voice-pi (Kopie `voice-AGENTS.md`) |

## Befehle
```bash
cd ~/pi-listen
./start.sh ; ./stop.sh
tail -f logs/listen.log ; tail -f logs/errors.log
python3 -m unittest discover -s tests -v   # 26 Unit-Tests
./tests/smoke.sh                             # lokal: Syntax + Tests + Wake-Simulation
python3 -m py_compile pi_listen.py wake_oww.py
for f in start.sh stop.sh setup-jev.sh pi-profile.sh install-agent-alias.sh agent-profile-init.sh widget/build.sh widget/run.sh tests/smoke.sh; do bash -n "$f"; done
./widget/build.sh
pip-audit --disable-pip --no-deps -r requirements.txt
pip-audit --disable-pip --no-deps -r requirements-oww.txt
./install-agent-alias.sh    # globaler Alias pi-listen -> ~/.local/bin/pi-listen
pi-agent-init [--name ALIAS] [REPO]   # gleiches Muster in anderem Repo anlegen
```
Audio-Datei-Test (ohne Mikro): `.venv/bin/python pi_listen.py --engine deepgram --audio-file x.pcm --no-pi`
· Wake-Simulation: `.venv-oww/bin/python wake_oww.py --model alexa --audio-file alexa.pcm`.

## Arbeitsweise (Pflicht)
1. `git -C ~/pi-listen status && git -C ~/pi-listen pull` — dann **Branch** anlegen (`git checkout -b typ/name`).
2. Änderung + Tests; Doku (README/docs) mitziehen.
3. `git commit`, `git push -u origin <branch>`, **PR** erstellen (`gh pr create`).
4. CI `tests` abwarten (`gh pr checks <nr>`; grün = pass), **Squash-Merge** (`gh pr merge <nr> --squash --delete-branch`).
   **Nie direkt auf `main`** — Ruleset `main protection` (PR, linear history, thread resolution, required check `tests`).
5. Offene Aufgaben: `gh issue list -R dsactivi-2/sena-dive --state open`.

## Harte Regeln / Fallen
- Keine Secrets aus `.env` ausgeben/committen (Deepgram, Soniox, TypeSafe Keys). `.env` bleibt ignoriert.
- Mikrofon-Index nie fest annehmen: Auto-Follow über `default_input_name()` (system_profiler); Wechsel
  AirPods ↔ MacBook ↔ Microsoft Teams Audio verschiebt Indizes. Watchdog: >6 s kein Audio → Fehler + Neustart.
- `.env` ist autoritativ (überschreibt geerbte ENV-Variablen beim Listener-Start).
- Nicht `pkill -f "<eigener Name>"` nutzen (killt die eigene Shell); `stop.sh` nutzt `pkill -x` + Muster.
- Deepgram: `diarize` + `diarize_model` nie kombinieren (HTTP 400); `keywords` nicht bei Nova 3 (→ `DEEPGRAM_KEYTERMS`);
  `redact`/`dictation` nicht für `de`.
- JEV: TypeSafe direct (`TYPESAFE_API_KEY`, `~/.pi/agent/cua.json`, `setup-jev.sh` patcht cua-core); nach `pi update`
  `./setup-jev.sh` erneut. `AI_GATEWAY_API_KEY`/`CUA_JEV_CLASSIFIER` bewusst leer (401/402).
- Wake-Modus (`PI_STT_ACTIVE=wake`): nur openWakeWord weckt; Transkript-Weckwörter („Pi") nur bei `always`.
- Standard-Engine ist Deepgram; Soniox nur Reserve. `wake`-Modus nur mit Deepgram implementiert.
- Headless Voice-pi: keine Sprachausgabe — Antwort-Panel + Logs beobachten.
