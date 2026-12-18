#!/usr/bin/env python3
"""Lokaler Wake-Word-Detektor via openWakeWord (ONNX) — läuft in `.venv-oww` (Python 3.12).

Liest Mikro-PCM (16 kHz mono s16le) über `pi_listen.mic_chunks` und schreibt bei
Erkennung einen Zeitstempel nach `runtime/wake.ts`. Der `WakeGate` in `pi_listen`
liest die Datei und öffnet das Gesprächsfenster (120 s).

Modelle (vortrainiert, englisch): alexa | hey_mycroft | hey_jarvis | hey_rhasspy
→ Default: `hey_jarvis` („Hey Jarvis"). Ein fertiges „Hey Pi"-Modell gibt es nicht.
"""
from __future__ import annotations

import argparse
import signal
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import pi_listen as pl  # noqa: E402  (mic_chunks, log, load_dotenv)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default="hey_jarvis", help="openWakeWord-Modell (alexa|hey_mycroft|hey_jarvis|hey_rhasspy)")
    ap.add_argument("--threshold", type=float, default=0.6)
    ap.add_argument("--cooldown", type=float, default=2.0)
    ap.add_argument("--device", default=None, help="AVFoundation-Index (default: automatisch)")
    ap.add_argument("--audio-file", default=None, help="PCM s16le 16k mono Datei (Test; schreibt NICHT runtime/wake.ts)")
    ap.add_argument("--wake-file", default=None, help="Ziel für Wake-Zeitstempel (Default runtime/wake.ts; bei --audio-file ohne Angabe: keine)")
    args = ap.parse_args()

    pl.load_dotenv()
    import numpy as np
    from openwakeword.model import Model

    model = Model(wakeword_models=[args.model], inference_framework="onnx")

    if args.wake_file:
        wake_file = Path(args.wake_file)
    elif args.audio_file:
        wake_file = None   # Testmodus: nie den laufenden Listener wecken
    else:
        wake_file = pl.HERE / "runtime" / "wake.ts"
    if wake_file is not None:
        wake_file.parent.mkdir(parents=True, exist_ok=True)
    last = 0.0

    def _term(*_a):
        raise SystemExit(0)

    signal.signal(signal.SIGTERM, _term)
    signal.signal(signal.SIGINT, _term)

    pl.log(f"openWakeWord: Wecker läuft (Modell {args.model}, threshold {args.threshold}, cooldown {args.cooldown}s)")

    gen = pl.file_chunks(args.audio_file, realtime=True) if args.audio_file else pl.mic_chunks(args.device)
    frame_len = 1280  # 80 ms @ 16 kHz int16
    buf = np.zeros(0, dtype=np.int16)
    try:
        for chunk in gen:
            a = np.frombuffer(chunk, dtype=np.int16)
            buf = np.concatenate([buf, a])
            while len(buf) >= frame_len:
                frame, buf = buf[:frame_len], buf[frame_len:]
                scores = model.predict(frame)
                sc = float(max(scores.values())) if scores else 0.0
                if sc > args.threshold and (time.time() - last) >= args.cooldown:
                    last = time.time()
                    if wake_file is not None:
                        wake_file.write_text(str(last))
                        pl.log(f"openWakeWord: WECKWORT erkannt (score {sc:.2f}) → Gate-Fenster offen")
                    else:
                        pl.log(f"openWakeWord: WECKWORT erkannt (score {sc:.2f}) → Test (keine wake.ts geschrieben)")
    except SystemExit:
        pass
    finally:
        try:
            gen.close()
        except Exception:
            pass
        pl.log("openWakeWord: Wecker beendet")


if __name__ == "__main__":
    main()
