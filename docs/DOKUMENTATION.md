# pi-listen — Projektdokumentation

Stand: 2026-12-18 · Ausgangs-Commit: `4c2ece4` (Branch `main`)
Remote: `https://github.com/dsactivi-2/sena-dive`

---

## 1. Worum geht es?

**pi-listen** ist eine lokale Voice-Steuerung für den Mac:

> Denis spricht → ein Wake-Wort startet die Erkennung → Speech-to-Text schreibt den Befehl →
> eine eigene **pi**-Instanz (Agent) liest den Text und **handelt** auf dem Mac
> (Maus, Tastatur, Bildschirm über **cua-driver**; API-Aufrufe über `bash`).

Kein Hermes, kein TTS. Die Antwort/Ergebnisse erscheinen in schwebenden Textfenstern
(Verlauf, Antwort-Panel, Fehler-Banner) und im Log.

**Beteiligte Systeme**

| System | Rolle |
|---|---|
| `pi_listen.py` | Listener/Bridge: Mikro → STT → Intent Gate → pi-RPC; startet Widgets + Wecker |
| Deepgram (Cloud) | Standard-STT (`nova-3-general`, live WebSocket, Deutsch) |
| Soniox (Cloud) | Alternativ-STT (`stt-rt-v6`, umschaltbar, exklusiv) |
| openWakeWord (lokal) | Weck-Wort-Erkennung (`alexa`, ONNX, offline) |
| pi (`pi --mode rpc`) | Voice-Agent (eigene Session, Tool-Allowlist) |
| cua-driver / pi-cua | Desktop-Steuerung: Screenshot/AX-Baum, Maus, Tastatur, JEV-Targeting |
| JEV (TypeSafe) | Entscheidungsmodell: wählt UI-Element zu `target`-Beschreibung (default ON) |

---

## 2. Architektur & Datenfluss

```
 ┌──────────── macOS Mikrofon (System-Default) ────────────┐
 │  ffmpeg (avfoundation :idx) 16 kHz mono s16le → PCM-Stream│
 └───────────────┬───────────────────────────┬───────────────┘
                 │ (Listener-reader)         │ (openWakeWord eigtl. eigener ffmpeg)
                 ▼                           ▼
     ┌──────────────────────┐      ┌──────────────────────────┐
     │ pi_listen.py         │◀──── │ wake_oww.py (.venv-oww)   │
     │  - Intent Gate       │wake. │  openWakeWord-Modell alexa│
     │  - Deepgram WS (nur  │.ts   │  schreibt runtime/wake.ts │
     │    bei Gate offen)   │      └──────────────────────────┘
     │  - WakeGate (Fenster │
     │    120 s rollierend) │
     └───────┬──────────────┘
             │ finaler Text (Gate durch)
             ▼
     pi --mode rpc  (cwd /Users/Shared/pi-voice)
       --no-skills --no-mcp
       --tools desktop_observe,desktop_act,desktop_driver,bash,read
             │
             ├─► desktop_observe / desktop_act / desktop_driver → cua-driver → macOS
             │        (JEV default ON: desktop_act(target="…") statt Index)
             └─► bash (curl/python, `open -a Safari`, …)

     Fenster (AppKit, immer vorn):
       pi-voice-panel   Verlauf DU/PI (liest Session-JSONL)
       pi-answer-panel  letzte pi-Antwort groß, löscht sich nach PI_ANSWER_HIDE_S
       pi-alert-panel   rotes Fehler-Banner (liest runtime/alert.json)
```

**Ablauf im Wake-Modus (`PI_STT_ACTIVE=wake`, Standard):**

1. openWakeWord hört lokal (immer) → erkennt „Alexa" → schreibt Zeitstempel in `runtime/wake.ts`.
2. `WakeGate.is_open()` konsumiert `wake.ts` → öffnet Fenster (120 s).
3. Deepgram-WebSocket verbindet, schickt ~2 s Ringpuffer + Live-Audio.
4. Deepgram liefert Tokens; bei `speech_final`/`UtteranceEnd` → `flush()` → `gate.decide(text)`.
5. Wenn durchgelassen (Fenster offen / Weckwort entfernt / Deutsch) → Prompt an pi-RPC.
6. pi führt aus (Tools), Antwort → Session-JSONL → Panels.
7. 120 s ohne durchgelassenen Satz → Gate schließt → Deepgram trennt wieder.

Im Modus `PI_STT_ACTIVE=always` bleibt Deepgram dauerhaft verbunden; Wecken auch per
Transkript-Weckwort (Liste `PI_WAKE_WORD`) möglich.

---

## 3. Komponenten

### 3.1 `pi_listen.py` (Listener, ~1000 Zeilen)

- **Start:** `.env` laden (überschreibt geerbte Shell-Werte), `PI_LANG`, Geräte-Autoerkennung (Logzeile
  „Mikrofon (System-Default…)"), `pi --mode rpc` starten, JEV per `/desktop jev on` im Voice-pi aktivieren.
- **Widgets:** startet `pi-voice-panel`, `pi-answer-panel`, `pi-alert-panel` (aus `widget/`).
- **Wecker:** startet `wake_oww.py` (`.venv-oww`) außer bei `--audio-file`.
- **Mikrofon** (`mic_chunks(None)`): ffmpeg-Capture mit **Auto-Follow** – Watcher pollt jede Sekunde
  `default_input_name()` (system_profiler); bei Wechsel oder ausbleibenden Daten (>6 s) wird ffmpeg
  **SIGKILL** get → Neustart auf neuem Index. Log: `Mikrofon: <Name> [Index N]`,
  `Mikrofon-Wechsel erkannt: A -> B`, FEHLER bei Watchdog.
- **pi-RPC** (`PiRPC`): startet `pi --mode rpc … (cwd /Users/Shared/pi-voice)`, holt `sessionFile` per
  `get_state`, schickt `/desktop jev on`, sendet Prompts (`{"type":"prompt","message":…}`; bei laufendem
  Agent `"streamingBehavior":"steer"`), liest Events (loggt „pi: tool …", „pi sagt: …", „pi: fertig").
- **Fehler/Aalerting:** `log_error(msg)` → `logs/errors.log`, `runtime/alert.json` (Banner-Trigger),
  macOS-Notification. Wired in: Audio-Reader-Fehler, Deepgram-Fehler/-Verbindungsfehler, Mic-Watchdog,
  Top-Level-Listener-Exception.

### 3.2 `wake_oww.py` + `.venv-oww` (openWakeWord)

- Eigene Python-3.12-Venv mit `openwakeword` (onnxruntime, numpy …).
- Liest PCM über `pi_listen.mic_chunks(None)` (eigener ffmpeg-Capture, Auto-Follow), ONNX-Modell
  (`--model`, ENV `PI_WAKE_OWW_MODEL`, hier `alexa`), 80-ms-Frames (1280 Samples), Threshold 0.6,
  Cooldown 2 s.
- Bei Erkennung: `runtime/wake.ts` = Zeitstempel; Log `openWakeWord: WECKWORT erkannt (score …)`.
- Vortrainierte Modelle: `alexa`, `hey_mycroft`, `hey_jarvis`, `hey_rhasspy` (+ timer/weather).
  Kein fertiges „Pi"-Modell. Eigenes Modell → Porcupine (Picovoice AccessKey) oder Training.
- Erkennung nutzt denselben Timing-Trick: bei `---audio-file` für Tests (`wake_oww.py --audio-file x.pcm`).
  **Testmodus isoliert:** `--audio-file` schreibt standardmäßig NICHT `runtime/wake.ts` (sonst würde der
  laufende Listener ohne Wakeword wecken); Schreiben nur explizit via `--wake-file <pfad>`.

### 3.3 Intent Gate (`WakeGate` in `pi_listen.py`)

Entscheidet pro Transkript, ob es an pi geht.

| ENV | Default | Bedeutung |
|---|---|---|
| `PI_GATE_MODE` | `session` | `session` = Weckwort öffnet Fenster; `wake` = jede Äußerung braucht Weckwort; `off` = alles durch |
| `PI_WAKE_WORD` | Liste | Weckwort-Varianten, `|`-getrennt, Normalisierung + Fuzzy (>=0.8 bei längeren); z. Zt. `pi`, `hey pi`, `hallo pi`, `ok pi`, `hey jarvis`(-Varianten), `alexa`, `hey alexa`, `alexia` |
| `PI_GATE_WINDOW` | 120 | Sekunden, die das Fenster nach dem letzten durchgelassenen Satz offen bleibt (rollierend) |
| `PI_GATE_MIN_WORDS` | 1 | Wörter nach dem Weckwort nötig; Weckwort allein = nur Fenster öffnen |
| `PI_GATE_LANG_CHECK` | true | Heuristik (deutsche Funktionswörter) verwirft fremdsprachigen Hintergrund, wenn kein Weckwort |
| `PI_GATE_NOTIFY_REJECT` | false | verworfene Sätze als Notification anzeigen |

- `decide(text)`: (1) `_consume_external_wake()` (wake.ts), (2) Norm, Weckwort-Match → Fenster, Resttext
  (ohne Weckwort) durch, (3) sonst: kein Deutsch → verwerfen; Fenster zu → verwerfen; sonst durch + Fenster verlängern.
- `is_open()` (für Deepgram-wake-Schleife) konsumiert ebenfalls `wake.ts` → öffnet Fenster.
- Vergleich/Normalisierung: lowercase, Umlaute → ae/oe/ue/ss, nur a-z0-9.

### 3.4 Deepgram (`run_deepgram` / `_run_always` / `_run_wake`)

- WS: `wss://api.deepgram.com/v1/listen?…` (Token-Auth im Header), `encoding=linear16`,
  `sample_rate=16000`, `channels=1`, `language=de|multi`.
- **Parameter aus ENV:** `DEEPGRAM_MODEL` (default `nova-3-general`), `DEEPGRAM_SMART_FORMAT`,
  `_PUNCTUATE`, `_NUMERALS`, `_INTERIM_RESULTS`, `_VAD_EVENTS`, `_PROFANITY_FILTER`, `_ENDPOINTING` (300),
  `_UTTERANCE_END_MS` (1000), `_DIARIZE`/`_DIARIZE_MODEL` (default `latest`; **nicht kombiniert mit `diarize`**
  → sonst HTTP 400), `_KEYTERMS` (keyterm, `|`-getrennt), `_KEYWORDS` (nur nicht-Nova-3; sonst ignoriert+Log),
  `_SEARCH`, `_REPLACE` (find:replace), `_REDACT` (nicht de → ignoriert), `_DICTATION` (nicht de → ignoriert).
- Gate-Varianten werden zusätzlich als `keyterm` gepromptet (sonst schluckt Deepgram kurze Wörter wie „Pi").
- Events: `Results` (`is_final`→Puffer, `speech_final`→flush), `UtteranceEnd`→flush, `Error`→`log_error`.
- **`_run_always`:** ein Reader-Thread liest PCM in eine Queue → Sender; recv-Loop parst Events.
- **`_run_wake`:** Reader-Thread läuft immer und pflegt ~2 s Ringpuffer (`deque(maxlen=32)`, 2048-B-Blöcke);
  pollt `gate.is_open()`; bei offen: WS verbinden, Snapshot senden, live streamen (nur wenn gate offen),
  bei zu: CloseStream & Ende. Nach 120 s ohne Satz (Gate zu) trennt Deepgram automatisch.

### 3.5 Soniox (falls `PI_STT_ENGINE=soniox`)

- `soniox`-SDK (`.venv`), `SONIOX_API_KEY` (ENV oder `~/.config/soniox/env`), Modell `SONIOX_MODEL`
  (`stt-rt-v6`), `language_hints=[lang]` oder bei `auto`: keine hints + `enable_language_identification`.
- Endpoint Detection → `<end>`-Token → flush; sonst Final-Tokens sammeln; silence-Fallback 1.5 s.
- `PI_STT_ACTIVE=wake` ist nur für Deepgram implementiert (Soniox läuft dauerhaft → Log-Hinweis).
- Seit Deepgram-Default: Soniox ist nur Reserve/Alternative.

### 3.6 Voice-pi (`pi --mode rpc`)

- **Start durch** `PiRPC.start()`:
  `pi --mode rpc --no-skills --no-mcp --tools desktop_observe,desktop_act,desktop_driver,bash,read`
  (ENV `PI_VOICE_TOOLS` überschreibt die Liste), cwd `/Users/Shared/pi-voice`.
- **Instruktionen:** `/Users/Shared/pi-voice/AGENTS.md` (Kopie: `voice-AGENTS.md`):
  einzige Aufgabe = Denis' Befehl auf dem Mac ausführen (Bildschirm/Maus/Tastatur via cua-driver; API via bash);
  Ziel nennen statt Schrittliste; erst beobachten, dann handeln, prüfen; kurz Deutsch; destruktive Aktionen
  vorher fragen; Tempo-Tipps (`open -a`, `run_steps`, wenig lesen).
- **JEV default ON:** `pi_listen` schickt nach Start des RPC-Kinds `/desktop jev on` (Extension-Command,
  Antwort `disposition: handled`) → `desktop_act` akzeptiert `target: "…"`.
- **JEV-Credential:** TypeSafe direkt (nicht Vercel Gateway/Cloudflare):
  - `~/.pi/agent/cua.json`: `{"jevApiKey": "!printf %s \"$TYPESAFE_API_KEY\""}`
  - `setup-jev.sh` patcht `@edlsh/cua-core/dist/jev.js`:
    `JEV_URL = "https://api.typesafe.ai/v1/systemone"`, `JEV_MODEL = "jev-latest"`
    (beide Kopien: `~/.pi/agent/npm/…` und Projekt `AI Agent runs/pi/cua/.pi/npm/…`).
  - `.env`: `TYPESAFE_API_KEY=…`; `AI_GATEWAY_API_KEY=`/`CUA_JEV_CLASSIFIER=` leer (401/402).
  - Nach `pi update` ggf. `./setup-jev.sh` erneut ausführen.
- **cua-driver Konfig (Tempo):** `~/.cua-driver/config.json` via `cua-driver call set_config`:
  `cursor.motion.timing=fitts` (vorher steady = min. 600 ms/Move), `cursor.badges=minimal`,
  `cursor.float=off`, `fast_path=on`.
- **JEV braucht Session:** `set_agent_cursor…`/je ca. 0,3–0,4 s pro Target-Entscheid; Index-Klicks sind schneller.

### 3.7 Fenster (`widget/`, Swift/AppKit, `swiftc`, kein Xcode-Projekt)

| Binary | Quelle | Funktion |
|---|---|---|
| `pi-voice-panel` | `main.swift` | Verlauf DU (blau) / PI (grün), liest Session-JSONL, 0,6 s Poll, immer vorn |
| `pi-answer-panel` | `answer_panel.swift` | letzte Assistant-Antwort groß (22 pt), erscheint oben mittig, leert + versteckt sich nach `PI_ANSWER_HIDE_S` (20 s) |
| `pi-alert-panel` | `alert_panel.swift` | rotes Banner oben mittig; liest `~/pi-listen/runtime/alert.json` `{ts,text}`; zeigt `⚠ text`; hide nach `PI_ALERT_HIDE_S` (25 s) |

Build: `widget/build.sh` (baut alle 3; Binaries in `.gitignore`). Listener startet alle drei bei `PI_VOICE_WIDGET=true`.

### 3.8 Fehlerbehandlung / Alerting

- `logs/errors.log` (Backend): `HH:MM:SS <msg>` von `log_error()`.
- `runtime/alert.json`: letzter Fehler `{ts, text}` → `pi-alert-panel` zeigt Banner; Notification via osascript.
- Quellen: Listener-Exception, Audio-Reader-Fehler, Deepgram-Fehler/-Verbindung, Mikro-Watchdog (>6 s kein Audio).
- Fehler stehen auch (mit „FEHLER:") in `logs/listen.log`.

### 3.9 Scripts

| Datei | Zweck |
|---|---|
| `start.sh` | startet `pi_listen.py` via nohup, PID in `listen.pid` |
| `stop.sh` | killt Listener, Kinder, Panels, wake_oww, alle ffmpeg-AVFoundation-Reste |
| `setup-jev.sh` | cua-core-JEV-Patch + `~/.pi/agent/cua.json` (idempotent) |
| `widget/build.sh` | `swiftc -O` für die 3 Panel-Binaries |

---

## 4. Dateien & Verzeichnisse

```
~/pi-listen/
├── pi_listen.py            Bridge (Listener, Gate, Engines, PiRPC, Fehlerlog)
├── wake_oww.py             lokaler openWakeWord-Wecker
├── start.sh / stop.sh      Daemon-Steuerung
├── setup-jev.sh            JEV (TypeSafe) patchen + cua.json
├── README.md               Kurz-Nutzung (ausführlich: docs/DOKUMENTATION.md)
├── AGENTS.md               Instruktionen für programmierende Agenten (best-practice, kurz)
├── CLAUDE.md               Einstieg für Claude-Code (verweist auf AGENTS.md)
├── .pi/                    Pi-Projektprofil (settings.json, APPEND_SYSTEM.md, skills/pi-listen/SKILL.md)
├── .claude/skills/pi-listen -> ../../.pi/skills/pi-listen  (Symlink für Claude-Code)
├── pi-profile.sh           startet `pi` im Repo mit dem Projektprofil (.pi/)
├── docs/HANDOFF.md         Übergabe: Stand, offene Issues, Reihenfolge
├── voice-AGENTS.md         Kopie von /Users/Shared/pi-voice/AGENTS.md
├── docs/DOKUMENTATION.md   dieses Dokument
├── docs/EMPFEHLUNGEN.md    Analyse & 5-Stufen-Roadmap
├── requirements.txt        gepinnte Pakete .venv (pip freeze)
├── requirements-oww.txt    gepinnte Pakete .venv-oww (pip freeze)
├── tests/test_wakegate.py  Unit-Tests Intent Gate
├── tests/test_core.py      Unit-Tests .env-Loader, Deepgram-Params, MicWatchdog
├── tests/smoke.sh          lokaler Smoke-Test (Syntax, Tests, Wake-Simulation)
├── .github/workflows/ci.yml  CI (Tests + pip-audit)
├── .env                    LOKAL (ignoriert) – Keys & Einstellungen
├── .env.example            Vorlage (ohne Secrets)
├── widget/                 AppKit-Panels (main/answer/alert + build.sh/run.sh)
├── .venv/                  Python 3.15: soniox, websockets
├── .venv-oww/              Python 3.12: openwakeword, onnxruntime, numpy
├── logs/                   listen.log, errors.log, wake_oww.err, daemon.out, pi-events.jsonl (ignoriert)
├── runtime/                wake.ts, alert.json, … (ignoriert)
├── workspace/ , listen.pid, __pycache__
└── .gitignore
```

Git: Branch `main` (geschützt durch Ruleset „main protection": deletion, non_fast_forward,
pull_request), Remote `https://github.com/dsactivi-2/sena-dive` (public).
`.env` und `logs/`/`runtime/`/`.venv*`/`models/`/Binaries sind gitignored.

---

## 5. Konfiguration (`.env`-Referenz)

Lokal in `~/pi-listen/.env` (chmod 600, gitignored). Vorlage: `.env.example`.

### Steuerung
| Variable | Default | Bedeutung |
|---|---|---|
| `PI_STT_ENGINE` | `deepgram` (Code-Default) | `deepgram` oder `soniox` — exklusiv |
| `PI_STT_ACTIVE` | `always` (Code) / `.env`=wake | `always` = STT läuft dauerhaft; `wake` = Deepgram erst bei Wake (Fenster) |
| `PI_LANG` | `de` | `de` oder `auto` (`multi` für Deepgram) |
| `PI_VOICE_WIDGET` | `true` | Panels an/aus |
| `PI_ANSWER_HIDE_S` | `20` | Antwort-Panel: Sekunden bis leer/weg |
| `PI_ALERT_HIDE_S` | `25` | Alert-Banner-Dauer (in `.env`/`.env.example`) |
| `PI_VOICE_TOOLS` | `desktop_observe,desktop_act,desktop_driver,bash,read` | Tool-Allowlist der Voice-pi |
| `PI_GATE_*`, `PI_WAKE_WORD` | s. 3.3 | Intent Gate |
| `PI_WAKE_OWW*` | `true` / `alexa` / `0.6` / `2` | lokaler Wecker (an, Modell, Threshold, Cooldown; 0.5 zu fehleranfällig → 0.6) |

### Soniox
`SONIOX_API_KEY`, `SONIOX_MODEL=stt-rt-v6`

### Deepgram
`DEEPGRAM_API_KEY`, `DEEPGRAM_MODEL=nova-3-general`,
`DEEPGRAM_SMART_FORMAT=true`, `DEEPGRAM_PUNCTUATE=true`, `DEEPGRAM_NUMERALS=true`,
`DEEPGRAM_INTERIM_RESULTS=true`, `DEEPGRAM_VAD_EVENTS=true`, `DEEPGRAM_ENDPOINTING=300`,
`DEEPGRAM_UTTERANCE_END_MS=1000`, `DEEPGRAM_DIARIZE=true`, `DEEPGRAM_DIARIZE_MODEL=latest`,
`DEEPGRAM_KEYTERMS=`, `DEEPGRAM_KEYWORDS=`, `DEEPGRAM_SEARCH=`, `DEEPGRAM_REPLACE=`, `DEEPGRAM_REDACT=`,
`DEEPGRAM_PROFANITY_FILTER=false`, `DEEPGRAM_DICTATION=false`.

### Decision-Modelle / JEV
`TYPESAFE_API_KEY`, `CLOUDFLARE_ACCOUNT_ID` (+ Account-ID des Kontos), `CLOUDFLARE_API_KEY` (unbenutzt),
`CUA_JEV_CLASSIFIER=` (leer), `AI_GATEWAY_API_KEY=` (leer).

---

## 6. Betrieb

```bash
cd ~/pi-listen
./start.sh                 # Listener + Wecker + Panels + Voice-pi starten
./stop.sh                  # alles beenden (inkl. Reste)
tail -f logs/listen.log    # Live-Log: STT [end]: … / Gate … / pi sagt: … / pi: tool …
tail -f logs/errors.log    # nur Fehler
cat runtime/alert.json     # letzter Alert
```

**Test ohne Mikro (Datei):** PCM s16le 16k mono
`ffmpeg -i … -ac 1 -ar 16000 -f s16le x.pcm` → `.venv/bin/python pi_listen.py --engine deepgram --audio-file x.pcm`
(Gate ggf. mit `PI_GATE_MODE=off` überschreiben). `wake_oww.py --model alexa --audio-file x.pcm` testet den Wecker.
**Mikro erzwingen:** `--device N` (auto ist Default). **Engine:** `--engine soniox|deepgram` (überschreibt `PI_STT_ENGINE`).

**Ablauf-Szenario erfolgreich:** — Log zeigt nacheinander:
`openWakeWord: WECKWORT erkannt` → `Gate: openWakeWord hat geweckt — Fenster 120s offen` →
`Deepgram verbunden … Wake aktiv` → `STT [end]: …` → (`Gate: durch (…) — an pi: …`) →
`pi prompt akzeptiert` → `pi: tool …` → `pi sagt: …` → `pi: fertig`.
Das Antwort-Panel zeigt die letzte Antwort ~20 s; Verlauf im `pi-voice-panel`.

---

## 7. Installation & Abhängigkeiten

- **macOS**, Apple Silicon (M5 Pro, 48 GB); ffmpeg, sox, whisper.cpp, swiftc (Xcode CLT) vorhanden.
- **pi** (`/Users/activi/.npm-global/bin/pi`, v1.10.0), `@edlsh/pi-cua` global installiert;
  **CuaDriver.app** 0.73.7 mit Accessibility + Screen Recording.
- **Python-Venvs** (nicht in git):
  - `.venv` (3.15): `pip install soniox websockets`
  - `.venv-oww` (3.12): `pip install openwakeword` + `download_models()` (Modelle in der Venv)
- **setup-jev.sh** (JEV-Patch) einmal nach Installation/Update.
- **Externe Keys** in `.env`: Deepgram, Soniox (optional), TypeSafe (JEV).
- **cua-driver Konfig** (siehe 3.6) via `cua-driver call set_config '{…}'`.

---

## 8. Troubleshooting

| Symptom | Ursache / Prüfung | Fix |
|---|---|---|
| „Alexa" wird nicht erkannt | Wecker-ffmpeg hängt auf altem Mikro-Index (z. B. Teams Audio = Stille); oder Mikro stumm | Log auf `Mikrofon: … [Index N]` prüfen; `./stop.sh && ./start.sh`; Watchdog/Alarm prüfen (`logs/errors.log`) |
| Mikro wechselt (AirPods/WLAN) | Default-Input ändert sich → Index verschiebt sich | Auto-Follow greift (Log `Mikrofon: …`); sonst `--device N` fest setzen |
| Deepgram keine Verbindung/HTTP 400 | ungültiger Parameter (z. B. `diarize`+`diarize_model`), Key | Log `Deepgram-Parameter: …` + `Deepgram Fehler` lesen; `DEEPGRAM_DIARIZE_MODEL` leer lassen für `diarize=true` |
| Deeplink-„Wake"-Modus: Weckwort per Text geht nicht | `PI_STT_ACTIVE=wake` → Deepgram aus, bis Wake | nur openWakeWord weckt (Alexa); sonst `always` |
| Antwort-Panel leer | keine neue Assistant-Nachricht (nur Tool-Call) | normal; Verlaufspanel nutzen |
| Alert erscheint | `runtime/alert.json`/`logs/errors.log` lesen | Fehler beheben; `PI_ALERT_HIDE_S` steuert Dauer |
| Orphan-ffmpeg / doppelte Prozesse | alte Reste | `./stop.sh` (killt jetzt alles); keine manuellen kills nötig |
| Widget/Answer nicht sichtbar | App hängt / nicht gestartet | `pgrep -x pi-voice-panel`, Log `Widget gestartet`; `PI_VOICE_WIDGET=true` |

---

## 9. Sicherheit

- `.env` enthält **Secrets** (Deepgram, Soniox, TypeSafe, Cloudflare) → lokal chmod 600, **gitignored**.
  Vorlage `.env.example` ohne Werte.
- Repo ist **public** (`dsactivi-2/sena-dive`): keine Secrets/Logs ins Git; `.gitignore` beachtet.
- Hinweis: Im Chatverlauf wurden u. a. TypeSafe-/Cloudflare-Keys einmal im Tool-Output sichtbar → bei
  Zweifel rotieren.
- macOS-Berechtigungen: CuaDriver (Accessibility, Screen Recording), ffmpeg/Listener Mikrofon (TCC).
- destruktive Aktionen: Voice-pi-AGENTS verlangt Rückfrage vorher; JEV verweigert destruktive Targets
  ohne Index-Bestätigung.

---

## 10. Grenzen / bekannte Einschränkungen

- Voice-pi ist **headless** (kein TTS → keine akustische Antwort). „Du" = diese Session ≠ Voice-pi-Session.
- `PI_STT_ACTIVE=wake`: nur Deepgram; Transkript-Weckwörter funktionieren nur mit `always`.
- openWakeWord: nur vortrainierte Modelle (engl.); `alexa` = aktiv; eigenes Wort aufwändig/Porcupine.
- Gate-Fenster ist rein zeitbasiert (120 s); Pause >120 s → Weckwort nötig.
- STT-Cloud-Abhängigkeit (Deepgram); kein automatischer lokaler Fallback eingebaut (whisper.cpp vorhanden, kein Modell; Vosk-Modell entfernt).
- Automatisierte Tests: 26 Unit-Tests (WakeGate, .env-Loader, Deepgram-Parameter-Builder, MicWatchdog) + GitHub-Actions-CI (py_compile, `bash -n`, Unit-Tests, Swift-Build, pip-audit).
  End-to-End (Mikro→Deepgram→pi→cua) nur manuell/Smoke-Tests (`tests/smoke.sh`, `./stop.sh && ./start.sh`) — kein automatisierter Cloud-E2E-Test.
- JEV-Patch liegt in node_modules → wird von `pi update` überschrieben (setup-jev.sh erneut ausführen).
- Keine Multi-Instanz-Orchestrierung; ein Desktop-Controller (cua-driver-Guide: „one controller for a shared desktop").

---

## 11. Tests (was aktuell geprüft ist)

- **Unit-Tests:** `python3 -m unittest discover -s tests -v` — 26 Tests:
  `tests/test_wakegate.py` (7 Gate-Tests) + `tests/test_core.py` (19: .env-Loader autoritativ,
  Deepgram-Parameter inkl. `diarize`-Konflikt/Nova-3-Keywords/de-Redact, MicWatchdog-Wechsel/Timeout).
- **Lokaler Smoke:** `./tests/smoke.sh` — Syntax (`py_compile`, `bash -n`), alle Unit-Tests,
  Wake-Simulation per TTS-Audio (`say` → `ffmpeg` → `wake_oww.py --audio-file …` → `WECKWORT erkannt`).
- `python3 -m py_compile pi_listen.py wake_oww.py`; `bash -n` aller Shell-Skripte; `swiftc`-Build (`widget/build.sh`).
- Live-Smoke: `./stop.sh && ./start.sh` → Logs zeigen Deepgram-Bereitschaft, Mikro, Wecker.
- Wake-Simulation manuell: `wake_oww.py --model alexa --audio-file alexa.pcm` → `WECKWORT erkannt` → Gate offen →
  `Deepgram verbunden … Wake aktiv`.
- STT-Datei-Test: Deepgram-Transkript → pi-RPC-Prompt → Antwort (Log).
- Fehlerpfad: `log_error(...)` → `errors.log` + `runtime/alert.json` (Banner) getestet.
- **GitHub Actions CI** (`.github/workflows/ci.yml`, Job `tests`, `runs-on: macos-latest`):
  py_compile, `bash -n`, alle Unit-Tests (`discover`), Swift-Build + **pip-audit** (`--disable-pip --no-deps`
  auf `requirements.txt` / `requirements-oww.txt`, gepinnte `pip freeze`-Listen — ohne pip-Installation).
- Siehe auch `docs/EMPFEHLUNGEN.md` (Stufe 2: Test-Automatisierung).


## 12. Pi-Projektprofil (`.pi/`)

Jedes Repo kann sein eigenes Pi-Profil mitliefern — `pi` lädt `.pi/` automatisch, sobald es in diesem
Verzeichnis gestartet wird (Projekt-Trust einmalig; `~/.pi/agent/trust.json`). Dadurch gilt alles hier
nur für dieses Projekt und wird mit dem Repo committet:

| Pfad | Zweck |
|---|---|
| `.pi/skills/pi-listen/SKILL.md` | Projekt-Skill (wird von Pi automatisch als Skill `pi-listen` geladen) |
| `.pi/APPEND_SYSTEM.md` | pi-spezifischer System-Prompt-Zusatz für dieses Projekt |
| `.pi/settings.json` | Projekt-Packages (`pi install -l <source>` schreibt hierher) |
| `.pi/mcp.json` | Projekt-MCP-Server (`pi mcp add -l …`, wird bei Bedarf angelegt) |
| `.pi/extensions/` | eigene Projekt-Extensions (optional) |
| `.pi/prompts/` | eigene Slash-Prompt-Templates (optional) |

- **Start:** `cd ~/pi-listen && ./pi-profile.sh` (oder einfach `pi` im Repo). `--agent-dir` ist nicht nötig;
  Auth/Sessions/globales Modell bleiben in `~/.pi/agent` (Secrets nie ins Repo).
- **Globaler Alias:** `./install-agent-alias.sh [name]` legt `~/.local/bin/<name>` an (Default `pi-listen`),
  das von jedem Verzeichnis aus ins Repo wechselt und `pi` mit dem Projektprofil startet (`pi-listen` eintippen).
  Der Alias ist ein Wrapper-Skript in `~/.local/bin` (im PATH via `~/.zshrc`), kein zsh-Alias — funktioniert in jeder Shell.
- **Andere Repos einrichten:** globaler Befehl `pi-agent-init [--name ALIAS] [--no-alias] [--no-skill] [REPO]` (in `~/.local/bin/pi-agent-init`, Quelle `agent-profile-init.sh` in diesem Repo).
  Legt idempotent an: `.pi/settings.json`, `.pi/APPEND_SYSTEM.md`, `.pi/skills/<name>/SKILL.md` (Starter),
  `pi-profile.sh`, `install-agent-alias.sh`, `.pi/npm/` in `.gitignore` und den Alias `~/.local/bin/<name>`.
  Danach den Skill projektspezifisch füllen und im Repo committen (Regeln des jeweiligen Repos beachten).
- **Installieren:** `pi install -l npm:<pkg>` (Projekt-Package), `pi mcp add -l <name> -- <cmd>` (Projekt-MCP).
  Paket-Cache `.pi/npm/` ist gitignored; die Deklaration in `.pi/settings.json` wird committet.
  Eigene Skills/Extensions direkt unter `.pi/skills/` bzw. `.pi/extensions/` ablegen → vollständig im Git.
- **Claude-Code:** `.claude/skills/pi-listen` ist ein Symlink auf `.pi/skills/pi-listen` (eine Quelle).
- **Sessions:** bleiben in `~/.pi/agent/sessions` (nicht im Repo).
