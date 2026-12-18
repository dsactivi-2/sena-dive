# AGENTS.md — pi-listen

## Was das ist

Live-Voice-Bridge für pi: **Mikrofon → Soniox Realtime STT (`stt-rt-v6`, de) →
finaler Satz (`<end>`-Token) → `pi --mode rpc` → pi handelt** mit seinen Tools
(cua-driver/desktop_*, bash, Dateien). Kein Hermes, kein TTS.

## Aufbau

| Datei | Zweck |
|---|---|
| `pi_listen.py` | Bridge: ffmpeg-Mikro → Soniox-WS → Prompt an pi-RPC; startet optional das Widget |
| `start.sh` / `stop.sh` | Daemon-Start/Stopp (PID in `listen.pid`; stoppt auch Kinder + Widget) |
| `.env` | Konfiguration: `PI_VOICE_WIDGET=true\|false` |
| `widget/` | `pi-voice-widget`: AppKit-Schwebepanel (immer vorn), liest die RPC-pi-Session (JSONL) → zeigt DU (blau) / PI (grün) live |
| `logs/` | `listen.log` (Transkript + pi-Aktionen), `daemon.out`, `pi-events.jsonl` — nicht in git |
| `.venv/` | Python-Umgebung mit `soniox`-SDK — nicht in git |
| `/Users/Shared/pi-voice/AGENTS.md` | Kontext der Voice-pi-Session (cwd von pi RPC): Deutsch, direkt handeln, destruktive Aktionen vorher fragen |

## Betrieb

```bash
./start.sh                     # startet Listener (Mikro auto = System-Default)
./stop.sh                      # stoppt Listener, ffmpeg, pi-RPC, Widget
tail -f logs/listen.log        # Live-Log: STT [end]: … / pi sagt: …
.venv/bin/python pi_listen.py --audio-file /tmp/vt.pcm   # Test ohne Mikro (PCM s16le 16k mono)
.venv/bin/python pi_listen.py --device 2                 # Mikro-Index erzwingen
```

## Wichtige Details

- **Mikrofon:** Default = System-Standardeingabe (Name aus `system_profiler SPAudioDataType`
  → ffmpeg-AVFoundation-Index). Nie blind Index 0 — Geräte-Reihenfolge ändert sich
  (AirPods/Teams Audio)!
- **Auto-Follow:** solange `--device` nicht gesetzt ist, prüft ein Watcher jede Sekunde den
  System-Default-Input; bei Wechsel (z. B. AirPods ↔ MacBook-Mikrofon) oder Geräteverlust wird
  der ffmpeg-Capture automatisch neu gestartet. Test: `SwitchAudioSource -s "<Name>" -t input`.
- **Soniox:** Key aus `~/.config/soniox/env` (`SONIOX_API_KEY`), `RealtimeSTTConfig(model="stt-rt-v6",
  audio_format="pcm_s16le", sample_rate=16000, num_channels=1, language_hints=["de"],
  enable_endpoint_detection=True)`. `<end>`-Token → flush; Fallback nach 1.5 s Stille.
- **pi-RPC:** `pi --mode rpc` (cwd `/Users/Shared/pi-voice`). Prompt = `{"type":"prompt","message":…}`;
  läuft pi schon → `streamingBehavior: "steer"`. `agent_settled` = fertig. Session-Datei via `get_state` → `sessionFile`.
- **Widget:** wird bei `PI_VOICE_WIDGET=true` automatisch mit der `sessionFile` des RPC-pi gestartet;
  bei `false` wird ein laufendes Panel beendet (pkill `pi-voice-panel`).
  Session-Dateien: `~/.pi/agent/sessions/--Users-Shared-pi-voice--/*.jsonl`.

## STT-Engines / .env

- `.env` (lokal, nicht in git; Vorlage `.env.example`): `PI_STT_ENGINE=soniox|deepgram` — **exklusiv**, es läuft immer nur eine Engine.
- **Soniox:** `stt-rt-v6`, Endpoint Detection → `<end>`-Token. Key aus `SONIOX_API_KEY` oder `~/.config/soniox/env`.
- **Deepgram:** `wss://api.deepgram.com/v1/listen` (WebSocket), `nova-3-general`, `language=de`, `linear16/16000/1`. Endpoint via `speech_final` bzw. `UtteranceEnd`. Schalter: `DEEPGRAM_SMART_FORMAT`, `DEEPGRAM_PUNCTUATE`, `DEEPGRAM_DIARIZE`, `DEEPGRAM_NUMERALS`, `DEEPGRAM_ENDPOINTING`, `DEEPGRAM_UTTERANCE_END_MS`, `DEEPGRAM_KEYWORDS`. Key `DEEPGRAM_API_KEY`.
- **Decision-Modelle:** `CLOUDFLARE_ACCOUNT_ID`, `CLOUDFLARE_API_KEY`, `CUA_JEV_CLASSIFIER=workers-ai`, optional `AI_GATEWAY_API_KEY` in `.env` → werden an das pi-RPC-Kind vererbt (cua-driver JEV).

## Deepgram-Feature-Matrix

Alle Deepgram-Parameter kommen aus `DEEPGRAM_*`-ENV (siehe README-Tabelle). Wichtig:
`diarize_model` **nicht** mit `diarize` kombinieren (HTTP 400) — Code sendet entweder `diarize_model` (wenn `DEEPGRAM_DIARIZE_MODEL` gesetzt, Default `latest`) oder `diarize=true`; `DEEPGRAM_DIARIZE=false` schaltet beides aus. `DEEPGRAM_KEYWORDS` nicht bei Nova 3 (→ `DEEPGRAM_KEYTERMS`); `DEEPGRAM_REDACT` / `DEEPGRAM_DICTATION` nicht für `de` (werden übersprungen + geloggt).

## Sprache

- `PI_LANG` in `.env` (default `de`); `auto` → Soniox ohne `language_hints` + `enable_language_identification`, Deepgram `language=multi`. CLI `--lang` überschreibt.
- Deutsch (`de`) ist die genauere Wahl — Auto-Detect nur für gemischte/andere Sprachen.

## JEV

- Default ON: `pi_listen` schickt beim Start `/desktop jev on` an die pi-RPC-Session (Extension-Command → disposition handled).
- Credential: TypeSafe direkt (`TYPESAFE_API_KEY` in `.env`) über `~/.pi/agent/cua.json` (`jevApiKey` = `!printf %s "$TYPESAFE_API_KEY"`). `AI_GATEWAY_API_KEY` und `CUA_JEV_CLASSIFIER=workers-ai` sind bewusst leer (401/402).
- `setup-jev.sh` patcht cua-core `jev.js` (URL `api.typesafe.ai/v1/systemone`, Modell `jev-latest`) — nach pi-Updates erneut ausführen.

## Lokaler Wecker (openWakeWord)

- `wake_oww.py` (eigene `.venv-oww`, py3.12) liest `mi_chunks` via `pi_listen.mic_chunks`, ONNX-Modell `hey_jarvis` (Modelle: alexa|hey_mycroft|hey_jarvis|hey_rhasspy), threshold 0.5.
- Trigger: schreibt `runtime/wake.ts`; `WakeGate._consume_external_wake()` öffnet das Fenster (120 s) beim nächsten `decide()`.
- `PI_WAKE_WORD` enthält auch `hey jarvis`-Varianten → Deepgram-Transkript kann dasselbe Weckwort erkennen und entfernen; Deepgram bekommt die Varianten als `keyterm`.
- Kein „Pi"-Modell vortrainiert; Custom = Training bzw. Picovoice AccessKey nötig.
- Stop: `stop.sh` killt Listener-Kinder (wake_oww ist direktes Kind; beendet seinen ffmpeg per SIGTERM-Handler).

## STT-Aktivmodus

- `PI_STT_ACTIVE=always|wake` (default always). `wake`: `run_deepgram._run_wake()` wartet auf `gate.is_open()` (pollt; `WakeGate.is_open()` konsumiert auch `runtime/wake.ts`), verbindet dann Deepgram-WS, schickt ~2s Ringpuffer (`hist`, maxlen 32) + Live-Chunks und schließt bei Fenster-Ende (`close`/CloseStream). Nur Deepgram; Soniox warnt.
- Weckwort-Modelle openWakeWord: alexa, hey_mycroft, hey_jarvis, hey_rhasspy. Eigene: `PI_WAKE_WORD` erweitern (Transkript), Porcupine mit Picovoice AccessKey (`train_wake_word_from_phrase`, de möglich), oder openWakeWord-Training.

## Konventionen

- Deutsch in Kommentaren/Logs, Logzeilen `HH:MM:SS …`.
- Keine Secrets ins Git (`.venv`, `logs`, `listen.pid`, Binaries sind ignoriert).
- Tests: `--audio-file` (z. B. via macOS `say` + ffmpeg erzeugt) und Live wie in `README.md` beschrieben.
- Unit-Tests: `python3 -m unittest tests/test_wakegate.py -v`; CI: `.github/workflows/ci.yml` (Job `tests`,
  py_compile, bash -n, unittest, widget/build.sh, pip-audit `--disable-pip --no-deps` auf requirements*.txt).
- `main` ist per Ruleset geschützt (PR, linear history, Thread-Resolution, required check `tests`) →
  Änderungen immer über Branch + PR (squash), nie direkt auf main.
- Widget-Änderungen: `widget/build.sh` (swiftc, kein Xcode-Projekt), danach `./start.sh`.
