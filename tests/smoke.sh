#!/bin/bash
# Lokaler Smoke-Test (ohne Mikro, ohne Cloud): Syntax + Unit-Tests + Wake-Simulation via TTS-Audio.
# Aufruf: ./tests/smoke.sh
set -uo pipefail
cd "$(dirname "$0")/.."
fail=0

echo "== Syntax =="
python3 -m py_compile pi_listen.py wake_oww.py || fail=1
for f in start.sh stop.sh setup-jev.sh pi-profile.sh install-agent-alias.sh agent-profile-init.sh widget/build.sh widget/run.sh tests/smoke.sh; do
  bash -n "$f" || fail=1
done

echo "== Unit-Tests =="
python3 -m unittest discover -s tests -v || fail=1

echo "== Wake-Simulation (openWakeWord, TTS-Audio) =="
if [ ! -x .venv-oww/bin/python ]; then
  echo "SKIP: .venv-oww fehlt"
elif ! command -v say >/dev/null || ! command -v ffmpeg >/dev/null; then
  echo "SKIP: say/ffmpeg fehlt"
else
  tmp=$(mktemp -d)
  trap 'rm -rf "$tmp"' EXIT
  wake_before=$(cat runtime/wake.ts 2>/dev/null || true)
  if say -v Samantha "Alexa" -o "$tmp/alexa.aiff" 2>/dev/null &&
     ffmpeg -nostdin -hide_banner -loglevel error -y -i "$tmp/alexa.aiff" \
       -ac 1 -ar 16000 -f s16le -acodec pcm_s16le "$tmp/alexa.pcm"; then
    out=$(.venv-oww/bin/python wake_oww.py --model alexa --threshold 0.6 --audio-file "$tmp/alexa.pcm" 2>&1 || true)
    printf '%s\n' "$out" | tail -3
    if printf '%s\n' "$out" | grep -q "WECKWORT erkannt"; then
      echo "OK: Wake erkannt"
    else
      echo "FEHLER: Wake nicht erkannt"
      fail=1
    fi
    wake_after=$(cat runtime/wake.ts 2>/dev/null || true)
    if [ "$wake_before" != "$wake_after" ]; then
      echo "FEHLER: Wake-Simulation hat runtime/wake.ts verändert (würde Live-Listener wecken!)"
      fail=1
    fi
  else
    echo "SKIP: TTS/ffmpeg-Testaudio fehlgeschlagen"
  fi
fi

if [ "$fail" -ne 0 ]; then
  echo "SMOKE: FEHLGESCHLAGEN"
  exit 1
fi
echo "SMOKE: OK"
