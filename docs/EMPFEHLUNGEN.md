# pi-listen — Analyse & Empfehlungen (5 Stufen)

Stand: 2026-12-18 · Basis: `4c2ece4`

---

## Stufe 1 — Was wir haben (Ist-Stand)

- **Voice-Bridge** (Mikro → Deepgram-STT (default) oder Soniox → Intent Gate → pi-RPC → cua-driver)
- **Wake-Modus**: openWakeWord lokal (Modell `alexa`), Deepgram nur bei Wake (`PI_STT_ACTIVE=wake`),
  120-s-Fenster rollierend; `always` als Alternative.
- **Intent Gate** (Weckwörter, Fenster, Sprach-Check), Deepgram-Feature-Matrix aus ENV.
- **Eigene Voice-pi** (headless RPC, eigene Session, Allowlist `desktop_observe/desktop_act/desktop_driver/bash/read`,
  `--no-skills --no-mcp`, JEV default ON (TypeSafe direct), AGENTS.md gestrafft).
- **3 Fenster** (Verlauf, Antwort-Panel 20 s, rotes Alert-Banner 25 s).
- **Fehler-Log** (`logs/errors.log`, `runtime/alert.json`, Notification), Mikro-Auto-Follow + Daten-Watchdog.
- **Tempo**: cua-Cursor `fitts`, fast_path, badges minimal, `open -a`/`run_steps` in AGENTS.
- **Schutz**: `main` mit GitHub-Ruleset (deletion, non_fast_forward, pull_request mit Thread-Resolution,
  required_linear_history, required_status_checks `tests`); `.env` gitignored; Doku in `docs/`.
- **Tests/CI**: 26 Unit-Tests (`tests/test_wakegate.py` + `tests/test_core.py`), lokaler Smoke (`tests/smoke.sh`), GitHub-Actions-CI (`tests`), pip-audit
  (`--disable-pip --no-deps` auf `requirements.txt`/`requirements-oww.txt`).

**Ehrlicher Status:** Der Happy-Path funktioniert (Wake → Deepgram → pi → Aktion).
Der Ausfall eben (Mikro-Index-Wechsel + hängender ffmpeg) hat gezeigt: Robustheit ist der Hauptschwachpunkt.

---

## Stufe 2 — Must-have (jetzt als Nächstes)

1. **Automatisierte Tests + CI** — ✅ erledigt
   - ✅ WakeGate-Unit-Tests (`tests/test_wakegate.py`, 7 Tests) + `tests/test_core.py` (19 Tests: .env-Loader,
     Deepgram-Param-Builder inkl. `diarize`-Konflikt, MicWatchdog-Wechsel/Timeout mit Fake-Prozess).
   - ✅ Lokaler Smoke `tests/smoke.sh` (Syntax, alle Tests, Wake-Simulation per TTS-Audio).
   - ✅ CI-Job `tests` (py_compile, `bash -n`, `unittest discover`, Swift-Build, pip-audit) + required check.
   - ⬜ offen (optional): automatisierter Cloud-E2E (Deepgram→pi) nur mit Test-Key/Guard.
2. **Alert-Banner verifizieren / zeigen lassen bei echten Fehlern**
   - ⬜ `pi-alert-panel` beim nächsten echten Fehler prüfen (sichtbar/lesbar?).
   - ✅ `PI_ALERT_HIDE_S` in `.env`/`.env.example` aufgenommen.
3. **Secrets rotieren**, die im Chat/Tool-Output sichtbar wurden (TypeSafe/Cloudflare-Keys). — ⬜ offen
4. **Setup/Bootstrap script** (`install.sh`): venvs + pip + openWakeWord-Modelle + brew-Deps + setup-jev +
   `.env`-Vorlage + cua-config setzen — reproduzierbarer Neuaufbau. — ⬜ offen
5. **Abhängigkeiten pinnen** — ✅ erledigt (`requirements.txt`, `requirements-oww.txt` aus `pip freeze`,
   pip-audit in CI). Offen: Versionen `pi`/`pi-cua`/`cua-driver` in Doku festhalten.
6. **Aufräumen** — ✅ erledigt: `stop.sh` sauber, Watchdog; Vosk-Modell (91 MB, ungenutzt) entfernt,
   `widget/build.sh`-Echo korrigiert (nennt alle 3 Panels).
7. **Log-Rotation**: `logs/*.log` wachsen → Rotation/Compact. — ⬜ offen
8. **Mikro-Watchdog-Reporting**: ✅ umgesetzt (`log_error` → `errors.log` + `alert.json` → Banner).

## Stufe 3 — Gut zu haben (Nice-to-have)

- **TTS/Sprach-Rückkanal** (Antwort vorlesen; z. B. Gemini/Edge/ElevenLabs) — optional als Schalter.
- **Wake-Wort „Hey Pi"** via Porcupine (Picovoice AccessKey, de) oder eigenes openWakeWord-Training.
- **Partial-Transkript im Antwort-Panel** (zeigt mit, was gerade erkannt wird).
- **Antwort-Panel**: „Kopieren"-Button, Farbe je Status (läuft/ok/Fehler).
- **Gate-Fenster** optional so lange offen halten, wie pi arbeitet (statt nur 120 s Timer).
- **Konfig-Validierung** beim Start (.env unbekannte/fehlende Werte prüfen, Fehler ins Alert).
- **Logging strukturieren** (JSONL events, Korrelation Session-ID/utterance) + `logs` cleanup.
- **Mehr Weckwörter / Sprachumschaltung** direkt am Gate (Liste `PI_WAKE_WORD` pflegen mit UI-Hilfe).
- **Kurzbefehle** („Alexa, stopp" / „Pause" → Gate schließen, pi abbrechen).
- **Widget-Position/Größe merken** (Frame persistence), Multi-Screen-Handling.
- **Deepgram-Kosten-/Nutzungsanzeige** grob (min/wake, Sessions) aus Events.
- **Doku-Diagramm als Mermaid/Archify** (zusätzlich zur ASCII-Skizze).

---

## Stufe 4 — Erweiterungen

- **Self-Learning / Skills** (Punkt 2 aus der Diskussion):
  - cua-driver `start_recording` → `stop_recording` (Trajektorie) für erfolgreiche Abläufe;
    daraus Markdown-Skills (z. B. „GitHub-Issues prüfen") bauen und der Voice-pi via `--skill`
    oder `PI_VOICE_TOOLS`-Erweiterung (skills-Tool) verfügbar machen.
  - Skill-Library im Repo (`skills/`), Versionierung, „Replay"-Option für Wiederholung („mach das nochmal").
- **Intent-Klassifikator (Clef/JEV) statt/neben Heuristik**: entscheidet „Befehl / Steer / Gerede",
  normalisiert STT-Fehler anhand Termliste (z. B. „StepSales2 V2" → korrekt).
- **API-Trigger ohne Voice**: lokaler HTTP-Endpoint (z. B. `POST /prompt` auf 127.0.0.1) → Prompt an
  Voice-pi; Webhook/Shortcuts-Integration (iOS-Kurzbefehl → Mac-Prompt).
- **Multi-Instanz + Orchestrator**: mehrere pi-Instanzen mit eigenen cua-Sessions/Agent-Cursor,
  Aufgaben-Verteilung (z. B. ein Controller pro virtueller `agent_display`, getrennte Fenster/Apps),
  Warteschlange; „one controller per shared desktop"-Regel beachten.
- **Barge-in / Follow-up-Steuerung**: Während pi arbeitet, neue Sätze priorisieren (`steer`), „stop" →
  abort; Partial-Trigger.
- **Fallback-Kette**: Deepgram fällt aus → automatischer lokaler Fallback (whisper.cpp/WhisperKit/Vosk),
  mit Alert und Rückkehr; bei Soniox/Deepgram-Ausfall automatisch umschalten.
- **Nachrichten-/Datei-Brücke**: pi-Antworten optional als Clipboard/Notes/Telegram/Datei ausgeben;
  „Ergebnis in Zwischenablage".
- **Konfigurations-UI** (kleines Settings-Panel für `.env`: Engine, Wakeword, Gate-Window, Hide-Zeiten).

---

## Stufe 5 — Fortgeschrittene Verbesserungen

- **Vollständige Automatisierungs-/Evalschleife**: jede Voice-Session wird bewertet (Erfolg/Latenz/Fehler);
  wöchentlicher Review, der Skills/AGENTS/Keyterms verbessert (Self-Improvement mit Freigabe).
- **Latenz-Messung & -Optimierung**: Zeitstempel-Kette (Wake → Connect → Endpoint → Prompt → erster Tool-Call
  → Antwort) als Metriken im Log; Modellwahl/Session-Tuning drawn messen (Voice-pi-Modell ggf. wechseln,
  Rundenanzahl senken, JEV nur bei Bedarf).
- **Multi-Agent-Orchestrierung über Macs**: Mac + VPS/andere Macs per Orchestrator (Aufgaben-Lanes);
  Voice-pi als „Operator", weitere pi-Workers für Coding/API.
- **Voll-duplex Voice**: echtes Streaming (Speech-to-Speech/Gemini Live oder Realtime-STT) mit Barge-in,
  optionaler TTS-Ausgabe; lokale STT+Wake-Kombination als Offline-Fallback.
- **Proaktives Verhalten**: pi erinnert an laufende Aufträge / beendete Jobs („Prozess fertig"),
  wartet auf „Wake" oder Push-Notification; Erinnerungen/Cron.
- **Sicherheits-Härtung**: Secrets in Keychain statt Datei, verschlüsselte .env, Audit-Log jeder Aktion,
  Bestätigungs-Banner für destruktive Aktionen („Wirklich senden? sag Ja"), Mikrofon-Indikator.
- **Produktisierung**: One-Liner-Install, Launch-Agent-Autostart (Bootstrap), Update-Mechanismus,
  Health-Check-Skript, Release-Tags, GitHub-Releases.

---

## Kurz-Fazit

Das Projekt ist ein funktionierender, spannender Prototyp. Der größte Hebel liegt jetzt in
**Robustheit + automatisierten Tests (Stufe 2)**, danach **TTS/Wakeword-Komfort und Self-Learning-Skills (3–4)**
und langfristig in **Latenz- und Multi-Agent-Orchestrierung (5)**.
