# pi-voice-widget

Schwebendes Panel für den Live-Voice-Modus von pi. Es liest die laufende
pi-Session (`PI_SESSION_FILE`, JSONL) und zeigt den Gesprächsverlauf live an:
**DU** (blau) und **PI** (grün).

Das Fenster liegt immer im Vordergrund, ist auf allen Spaces sichtbar und
verschwindet nicht hinter anderen Fenstern. Damit ist es ein dauerhaft
verfügbares "Widget" für den Voice-Betrieb.

## Warum kein echtes macOS-Widget?

Ein Desktop-/Notification-Center-Widget (WidgetKit) aktualisiert nur nach
Zeitplan – realistisch alle paar Minuten. Für Live-Diktat ist das zu langsam.
Ein schwebendes Fenster aktualisiert im Sekundentakt.

## Bauen & Starten

```bash
./build.sh          # kompiliert alle 3 Panels (pi-voice-panel, pi-answer-panel, pi-alert-panel)
./run.sh            # startet das Panel für PI_SESSION_FILE
./run.sh /pfad/zur/session.jsonl
```

Log: `/tmp/pi-voice-panel.log`

## Bedienung

- Ziehen: am Fensterhintergrund verschieben
- Schließen: rotes Fensterkreuz (beendet die App)
- Beenden: `pkill -f pi-voice-panel`

## Dateien

| Datei | Zweck |
| --- | --- |
| `main.swift` | AppKit-Panel, liest die Session-JSONL und rendert den Verlauf |
| `build.sh` | Build (swiftc) |
| `run.sh` | Start/Neustart des Panels |
