#!/usr/bin/env python3
"""Live-Voice-Bridge: Mikrofon -> Soniox Realtime STT -> pi RPC.

- Hört per ffmpeg (AVFoundation) auf das Mikrofon (16 kHz, mono, s16le).
- Streamt Audio zu Soniox (stt-rt-v6, Endpoint Detection -> <end>-Token).
- Finale Tokens werden gesammelt; bei <end> (oder Stille-Fallback) geht der
  Satz als prompt an eine laufende "pi --mode rpc"-Session.
- Kein TTS, kein Hermes. pi liest/handelt selbst (cua-driver-Tools etc.).
"""
from __future__ import annotations

import argparse
import collections
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
LOGS = HERE / "logs"
LOGS.mkdir(exist_ok=True)
LOG_FILE = LOGS / "listen.log"
EVENTS_FILE = LOGS / "pi-events.jsonl"
VOICE_CWD = Path("/Users/Shared/pi-voice")

_log_lock = threading.Lock()


def log(msg: str) -> None:
    line = f"{time.strftime('%H:%M:%S')} {msg}"
    with _log_lock:
        with open(LOG_FILE, "a", encoding="utf-8") as f:
            f.write(line + "\n")
        print(line, flush=True)


def notify(title: str, text: str) -> None:
    """macOS-Notification (sichtbares Feedback, da pi RPC headless ist)."""
    try:
        t = text.replace('"', "'").replace("\n", " ")[:220]
        tt = title.replace('"', "'")
        subprocess.run(["osascript", "-e", f'display notification "{t}" with title "{tt}"'],
                       timeout=5, capture_output=True)
    except Exception:
        pass


ERROR_FILE = LOGS / "errors.log"
ALERT_FILE = HERE / "runtime" / "alert.json"


def log_error(msg: str, alert: bool = True) -> None:
    """Fehler ins Backend-Log + Alert-Datei (Banner) + Notification."""
    ts = time.time()
    line = f"{time.strftime('%H:%M:%S')} {msg}"
    with _log_lock:
        with open(ERROR_FILE, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    log("FEHLER: " + str(msg)[:300])
    if alert:
        try:
            ALERT_FILE.parent.mkdir(parents=True, exist_ok=True)
            ALERT_FILE.write_text(json.dumps({"ts": ts, "text": str(msg)[:600]}, ensure_ascii=False))
        except Exception:
            pass
        notify("⚠ pi-listen Fehler", str(msg)[:200])


def load_soniox_key() -> str:
    key = os.environ.get("SONIOX_API_KEY")
    if key:
        return key
    envp = Path.home() / ".config/soniox/env"
    if envp.exists():
        for raw in envp.read_text().splitlines():
            if raw.startswith("SONIOX_API_KEY="):
                return raw.split("=", 1)[1].strip().strip('"').strip("'")
    raise SystemExit("SONIOX_API_KEY nicht gefunden")


def load_dotenv(path: Path | None = None) -> None:
    """.env laden (KEY=VALUE); .env ist für den Listener authoritativ und überschreibt geerbte Werte."""
    p = path or (HERE / ".env")
    if not p.exists():
        return
    for raw in p.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        k = k.strip()
        v = v.strip().strip('"').strip("'")
        if k:
            os.environ[k] = v   # .env ist für den Listener authoritativ (überschreibt geerbte Shell-Werte)


WIDGET_DIR = HERE / "widget"


def widget_enabled() -> bool:
    return os.environ.get("PI_VOICE_WIDGET", "true").strip().lower() in ("1", "true", "yes", "on")


def stop_widget() -> None:
    subprocess.run(["pkill", "-x", "pi-voice-panel"], capture_output=True)
    subprocess.run(["pkill", "-x", "pi-answer-panel"], capture_output=True)


def start_widget(session_file: str) -> None:
    exe = WIDGET_DIR / "pi-voice-panel"
    if not exe.exists():
        log("Widget-Binary fehlt – baue ...")
        r = subprocess.run([str(WIDGET_DIR / "build.sh")], cwd=str(WIDGET_DIR),
                           capture_output=True, text=True, timeout=180)
        if r.returncode != 0 or not exe.exists():
            log(f"Widget-Build fehlgeschlagen: {(r.stderr or '')[-200:]}")
            return
    stop_widget()
    time.sleep(0.3)
    subprocess.Popen([str(exe), session_file or ""], cwd=str(WIDGET_DIR),
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    log(f"Widget gestartet (Session: {session_file})")
    aexe = WIDGET_DIR / "pi-answer-panel"
    if not aexe.exists():
        subprocess.run([str(WIDGET_DIR / "build.sh")], cwd=str(WIDGET_DIR), capture_output=True, text=True, timeout=300)
    if aexe.exists():
        subprocess.Popen([str(aexe), session_file or ""], cwd=str(WIDGET_DIR),
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
        log(f"Antwort-Panel gestartet (löscht sich nach {os.environ.get('PI_ANSWER_HIDE_S', '20')}s)")
    alert_exe = WIDGET_DIR / "pi-alert-panel"
    if alert_exe.exists():
        subprocess.Popen([str(alert_exe)], cwd=str(WIDGET_DIR),
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
        log("Alert-Panel gestartet")


def spawn_wake_oww(args) -> None:
    """Startet den lokalen openWakeWord-Wecker (.venv-oww) neben dem Listener."""
    exe = HERE / ".venv-oww" / "bin" / "python"
    script = HERE / "wake_oww.py"
    model = os.environ.get("PI_WAKE_OWW_MODEL", "hey_jarvis")
    if not exe.exists() or not script.exists():
        log("openWakeWord: nicht installiert (.venv-oww/wake_oww.py fehlt) — übersprungen")
        return
    cmd = [str(exe), str(script), "--model", model,
           "--threshold", os.environ.get("PI_WAKE_OWW_THRESHOLD", "0.6"),
           "--cooldown", os.environ.get("PI_WAKE_OWW_COOLDOWN", "2")]
    if args.device is not None:
        cmd += ["--device", str(args.device)]
    try:
        errf = open(LOGS / "wake_oww.err", "a")
        proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=errf)
        log(f"openWakeWord: lokaler Wecker gestartet (PID {proc.pid}, Modell {model})")
    except Exception as e:
        log(f"openWakeWord Start fehlgeschlagen: {e}")


# --------------------------------------------------------------------------
# pi RPC
# --------------------------------------------------------------------------
class PiRPC:
    def __init__(self) -> None:
        self.proc = None
        self.lock = threading.Lock()
        self.busy = False
        self._seq = 0
        self._pending: dict[str, threading.Event] = {}
        self._results: dict[str, dict] = {}
        self._reader = None
        self.session_file: str | None = None
        self._evf = open(EVENTS_FILE, "a", encoding="utf-8")

    def _pi_bin(self) -> str:
        return shutil.which("pi") or "/Users/activi/.npm-global/bin/pi"

    def start(self) -> None:
        tools = os.environ.get("PI_VOICE_TOOLS", "desktop_observe,desktop_act,desktop_driver,bash,read")
        cmd = [self._pi_bin(), "--mode", "rpc", "--no-skills", "--no-mcp", "--tools", tools]
        log(f"starte pi RPC: {' '.join(cmd)} (cwd={VOICE_CWD})")
        self.proc = subprocess.Popen(
            cmd,
            cwd=str(VOICE_CWD),
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            bufsize=1,
        )
        self._reader = threading.Thread(target=self._read_loop, daemon=True)
        self._reader.start()
        res = self._request("init-state", {"id": "init-state", "type": "get_state"}, timeout=8.0)
        if res and res.get("success"):
            self.session_file = (res.get("data") or {}).get("sessionFile")
            log(f"pi Session: {self.session_file}")
        else:
            log(f"pi get_state fehlgeschlagen: {res}")
        jev = self._request("jev-on", {"id": "jev-on", "type": "prompt", "message": "/desktop jev on"}, timeout=10.0)
        if jev and jev.get("success"):
            log("JEV-Targeting: default ON (/desktop jev on)")
        else:
            log(f"JEV konnte nicht aktiviert werden: {jev}")

    def _request(self, rid: str, payload: dict, timeout: float = 5.0):
        assert self.proc and self.proc.stdin
        ev = threading.Event()
        self._pending[rid] = ev
        try:
            self.proc.stdin.write(json.dumps(payload) + "\n")
            self.proc.stdin.flush()
        except Exception as e:
            log(f"pi stdin Fehler: {e}")
            self._pending.pop(rid, None)
            return None
        ev.wait(timeout)
        res = self._results.pop(rid, None)
        self._pending.pop(rid, None)
        return res

    def _read_loop(self) -> None:
        assert self.proc and self.proc.stdout
        for line in self.proc.stdout:
            line = line.strip()
            if not line:
                continue
            try:
                ev = json.loads(line)
            except Exception:
                log(f"pi raw: {line[:200]}")
                continue
            try:
                self._evf.write(line + "\n")
                self._evf.flush()
            except Exception:
                pass
            t = ev.get("type")
            if t == "response":
                rid = ev.get("id")
                evobj = self._pending.get(rid)
                if evobj:
                    self._results[rid] = ev
                    evobj.set()
            elif t == "agent_start":
                self.busy = True
            elif t == "agent_settled":
                self.busy = False
                log(f"pi: fertig (settled aborted={ev.get('aborted')})")
            elif t == "tool_execution_start":
                log(f"pi: tool {ev.get('toolName')}")
            elif t == "tool_execution_end":
                pass
            elif t == "message_end":
                msg = ev.get("message") or {}
                if isinstance(msg, dict) and msg.get("role") == "assistant":
                    content = msg.get("content")
                    texts = []
                    if isinstance(content, list):
                        for c in content:
                            if isinstance(c, dict) and c.get("type") == "text":
                                texts.append(c.get("text", ""))
                    elif isinstance(content, str):
                        texts.append(content)
                    txt = "".join(texts).strip()
                    if txt:
                        log(f"pi sagt: {txt[:300]}")
                        notify("pi sagt", txt)

    def prompt(self, text: str) -> bool:
        if self.proc is None or self.proc.poll() is not None:
            self.start()
            time.sleep(1.0)
        assert self.proc and self.proc.stdin
        with self.lock:
            self._seq += 1
            rid = f"v{self._seq}"
            ev = threading.Event()
            self._pending[rid] = ev
            msg = {"id": rid, "type": "prompt", "message": text}
            if self.busy:
                msg["streamingBehavior"] = "steer"
            try:
                self.proc.stdin.write(json.dumps(msg) + "\n")
                self.proc.stdin.flush()
            except Exception as e:
                log(f"pi stdin Fehler: {e}")
                return False
        ev.wait(timeout=5.0)
        res = self._results.pop(rid, None)
        self._pending.pop(rid, None)
        if res is None:
            log("pi: keine Antwort auf prompt (timeout)")
            return False
        ok = bool(res.get("success"))
        disp = (res.get("data") or {}).get("disposition")
        if ok:
            if disp in ("started",):
                self.busy = True
            log(f"pi prompt akzeptiert (disposition={disp})")
        else:
            log(f"pi prompt abgelehnt: {res}")
        return ok


# --------------------------------------------------------------------------
# Intent Gate (Weckwort-Schranke)
# --------------------------------------------------------------------------
def _norm(s: str) -> str:
    s = s.lower()
    for a, b in (("ä", "ae"), ("ö", "oe"), ("ü", "ue"), ("ß", "ss")):
        s = s.replace(a, b)
    s = re.sub(r"[^a-z0-9\s]", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def _fuzzy(a: str, b: str) -> bool:
    """Kurze Weckwörter exakt, längere tolerant (STT verhört sich: pie/pei/bye)."""
    if not a or not b:
        return False
    if a == b:
        return True
    if len(b) <= 3 or len(a) <= 3:
        return False
    from difflib import SequenceMatcher
    return SequenceMatcher(None, a, b).ratio() >= 0.8


class WakeGate:
    """Nur Sätze mit Weckwort (oder innerhalb des offenen Fensters) gehen an pi.

    ENV:
      PI_GATE_MODE=session|wake|off   (default session)
      PI_WAKE_WORD=pi|hallo pi       (mehrere Varianten mit |)
      PI_GATE_WINDOW=45              Fenster in Sekunden nach einem Weckwort
      PI_GATE_MIN_WORDS=1            ab so vielen Wörtern nach dem Weckwort geht es an pi
      PI_GATE_NOTIFY_REJECT=false    verworfene Sätze als Notification zeigen
    """

    def __init__(self) -> None:
        raw = os.environ.get("PI_WAKE_WORD") or "pi"
        self.variants = [_norm(v) for v in raw.split("|") if _norm(v)] or ["pi"]
        self.mode = (os.environ.get("PI_GATE_MODE") or "session").strip().lower()
        if self.mode not in ("session", "wake", "off"):
            self.mode = "session"
        try:
            self.window = float(os.environ.get("PI_GATE_WINDOW") or 45)
        except ValueError:
            self.window = 45.0
        try:
            self.min_words = max(0, int(os.environ.get("PI_GATE_MIN_WORDS") or 1))
        except ValueError:
            self.min_words = 1
        self.notify_reject = _env_bool("PI_GATE_NOTIFY_REJECT", False)
        self.lang_check = _env_bool("PI_GATE_LANG_CHECK", True)
        self.until = 0.0
        self.lock = threading.Lock()
        self._wake_file = HERE / "runtime" / "wake.ts"
        self._last_wake_seen = 0.0

    def enabled(self) -> bool:
        return self.mode != "off"

    def info(self) -> str:
        if not self.enabled():
            return "Intent Gate: aus (alles geht an pi)"
        if self.mode == "wake":
            return f"Intent Gate: Weckwort {self.variants} — jede Äußerung braucht das Weckwort"
        return (f"Intent Gate: Weckwort {self.variants} — danach {self.window:.0f}s offen "
                f"(nächster Satz verlängert)")

    def _consume_external_wake(self) -> bool:
        """openWakeWord (lokaler Wecker) schreibt runtime/wake.ts -> Fenster oeffnen."""
        try:
            ts = float(self._wake_file.read_text().strip())
        except Exception:
            return False
        if ts <= self._last_wake_seen:
            return False
        self._last_wake_seen = ts
        if time.time() - ts > 15:
            return False
        with self.lock:
            self.until = max(self.until, time.time() + self.window)
        log(f"Gate: openWakeWord hat geweckt — Fenster {self.window:.0f}s offen")
        return True

    def _match(self, norm: str) -> tuple[int, int]:
        """Position des Weckworts in den normierten Tokens -> (start, ende) oder (-1, -1)."""
        toks = norm.split()
        for v in self.variants:
            vlen = len(v.split())
            for i in range(len(toks)):
                for ln in (vlen, 1, 2):
                    cand = " ".join(toks[i:i + ln])
                    if cand and _fuzzy(cand, v):
                        return i, i + ln
        return -1, -1

    # Häufige deutsche Funktions-/Auftragswörter — Gegenprobe gegen fremdsprachigen Hintergrund
    DE_MARKERS = frozenset("""
        der die das den dem des ein eine einen einem eines und oder aber wenn dann also
        bitte mach macht mache mal doch noch schon hier dort dort drüben oben unten links rechts
        ich du mir mich dir dich mein meine dein deine ist sind war waren wird werden kann kannst
        soll sollst muss musst will willst öffne öffnen schließe schliessen zeig zeige gib geben
        nimm setz setze öffne datei ordner fenster terminal maus tastatur klick tippe such suche
        finde find notiere speichere schreib lies lese starte beende liste schick sende antworte
        wie was wo wann warum wer welche welcher welches nicht kein keine mehr jetzt gleich kurz
        plus minus nach vor zurück alles nichts etwas schnell langsam warte stop halt gut fertig
    """.split())

    def _looks_german(self, norm: str) -> bool:
        toks = norm.split()
        if len(toks) < 3:
            return True   # kurze Befehle nicht wegfiltern
        return any(t in self.DE_MARKERS for t in toks)

    def decide(self, text: str) -> tuple[bool, str, str]:
        """(durchlassen?, Text für pi, Grund)."""
        if not self.enabled():
            return True, text, "gate-aus"
        self._consume_external_wake()
        norm = _norm(text)
        start, end = self._match(norm)
        now = time.time()
        if start < 0 and self.lang_check and not self._looks_german(norm):
            return False, "", "kein-deutsch"
        if start >= 0:
            with self.lock:
                self.until = now + self.window
            words = text.split()
            rest = " ".join(words[end:]).strip(" ,;:-–") if end <= len(words) else ""
            if len(_norm(rest).split()) < self.min_words:
                return False, "", "weckwort-allein"
            return True, rest, "weckwort"
        with self.lock:
            left = self.until - now
        if left > 0:
            with self.lock:
                self.until = now + self.window   # offen halten
            return True, text, f"fenster({left:.0f}s)"
        return False, "", "kein-weckwort"

    def is_open(self) -> bool:
        """Fenster offen? Berücksichtigt auch frische openWakeWord-Trigger (runtime/wake.ts)."""
        self._consume_external_wake()
        with self.lock:
            return time.time() < self.until

    def close(self) -> None:
        with self.lock:
            self.until = 0.0


# --------------------------------------------------------------------------
# Audio (Mikro / Datei) -> PCM s16le 16k mono
# --------------------------------------------------------------------------
def default_input_name() -> str | None:
    """Name des System-Standard-Eingabegeräts (system_profiler, ~0,3 s)."""
    try:
        sp = subprocess.run(["system_profiler", "SPAudioDataType"], capture_output=True, text=True, timeout=10).stdout
        cur = None
        for line in sp.splitlines():
            stripped = line.strip()
            if line.startswith("        ") and not line.startswith("            ") and stripped.endswith(":"):
                cur = stripped[:-1]
            elif "Default Input Device: Yes" in line and cur:
                return cur
    except Exception:
        pass
    return None


def detect_input_device() -> tuple[str, str]:
    """Default-Eingabegerät des Systems ermitteln und auf ffmpeg-AVFoundation-Index mappen."""
    name = default_input_name()
    devs: dict[int, str] = {}
    try:
        p = subprocess.run(["ffmpeg", "-hide_banner", "-f", "avfoundation", "-list_devices", "true", "-i", ""],
                           capture_output=True, text=True, timeout=20)
        in_audio = False
        for line in ((p.stderr or "") + (p.stdout or "")).splitlines():
            if "AVFoundation audio devices:" in line:
                in_audio = True
                continue
            if in_audio:
                m = re.search(r"\[(\d+)\]\s+(.*?)\s+\[uid:", line)
                if m:
                    devs[int(m.group(1))] = m.group(2).strip()
    except Exception:
        pass
    if name:
        for idx, nm in devs.items():
            if nm.lower() == name.lower() or name.lower() in nm.lower() or nm.lower() in name.lower():
                return str(idx), nm
    if devs:
        idx = sorted(devs)[0]
        return str(idx), devs[idx]
    return "0", "?"


class MicWatchdog:
    """Überwacht den ffmpeg-Capture: Gerätewechsel oder >timeout s ohne Daten → killt den Prozess."""

    def __init__(self, get_name=None, timeout: float = 6.0, log_fn=log, error_fn=log_error):
        self.get_name = get_name or default_input_name
        self.timeout = timeout
        self.log_fn = log_fn
        self.error_fn = error_fn
        self.proc = None
        self.name = "?"
        self.last = time.time()
        self.device_name: str | None = None

    def attach(self, proc, name: str) -> None:
        self.proc = proc
        self.name = name
        self.last = time.time()

    def detach(self, proc=None) -> None:
        if proc is None or self.proc is proc:
            self.proc = None

    def touch(self) -> None:
        """Datenfluss melden (verhindert Timeout)."""
        self.last = time.time()

    def check(self, now: float | None = None) -> str | None:
        """Ein Prüfschritt: liefert 'switch' | 'timeout' | None."""
        now = time.time() if now is None else now
        cur = self.get_name()
        result: str | None = None
        if cur and self.device_name and cur != self.device_name:
            self.log_fn(f"Mikrofon-Wechsel erkannt: {self.device_name} -> {cur}")
            if self.proc is not None:
                try:
                    self.proc.kill()
                except Exception:
                    pass
            result = "switch"
        if cur:
            self.device_name = cur
        if self.proc is not None and now - self.last > self.timeout:
            self.error_fn(f"Mikrofon liefert seit >{int(self.timeout)}s keine Daten ({self.name}) — Capture wird neu gestartet")
            try:
                self.proc.kill()
            except Exception:
                pass
            result = "timeout"
        return result


def mic_chunks(device: str | None):
    """Mikro-PCM-Stream. device=None → folgt automatisch dem System-Standard-Eingang
    (Wechsel z. B. AirPods <-> MacBook-Mikrofon werden erkannt und der ffmpeg-Capture neu gestartet)."""
    wd: MicWatchdog | None = None
    stop = threading.Event()

    if device is None:
        wd = MicWatchdog()

        def watcher() -> None:
            while not stop.wait(1.0):
                wd.check()

        threading.Thread(target=watcher, daemon=True).start()

    try:
        while not stop.is_set():
            if device is None:
                idx, name = detect_input_device()
                log(f"Mikrofon: {name} [Index {idx}]")
            else:
                idx = device
                log(f"Mikrofon: Index {device} (fix)")
            cmd = [
                "ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error",
                "-f", "avfoundation", "-i", f":{idx}",
                "-ac", "1", "-ar", "16000", "-f", "s16le", "-acodec", "pcm_s16le", "pipe:1",
            ]
            p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
            if wd is not None:
                wd.attach(p, name)
            assert p.stdout
            try:
                while True:
                    b = p.stdout.read(2048)
                    if not b:
                        break
                    if wd is not None:
                        wd.touch()
                    yield b
            finally:
                if wd is not None:
                    wd.detach(p)
                try:
                    p.kill()
                except Exception:
                    pass
            if device is not None:
                break
            time.sleep(0.4)
    finally:
        stop.set()


def file_chunks(path: str, realtime: bool = True):
    data = Path(path).read_bytes()
    step = 2048
    for i in range(0, len(data), step):
        yield data[i:i + step]
        if realtime:
            time.sleep(step / 32000.0)  # 16 kHz * 2 bytes


# --------------------------------------------------------------------------
# Main
# --------------------------------------------------------------------------
def run_soniox(args, state: dict, lock: threading.Lock, flush, stop_timer: threading.Event) -> None:
    """Soniox Realtime STT (stt-rt-v6) — Endpoint Detection liefert <end>-Token."""
    key = load_soniox_key()
    from soniox import SonioxClient
    from soniox.types import RealtimeSTTConfig

    model = args.model or os.environ.get("SONIOX_MODEL") or "stt-rt-v6"
    client = SonioxClient(api_key=key)
    cfg = RealtimeSTTConfig(
        model=model,
        audio_format="pcm_s16le",
        sample_rate=16000,
        num_channels=1,
        language_hints=[] if args.lang == "auto" else [args.lang],
        enable_language_identification=(args.lang == "auto"),
        enable_endpoint_detection=True,
    )
    with client.realtime.stt.connect(config=cfg) as session:
        chunks = file_chunks(args.audio_file, realtime=not args.no_realtime_file) if args.audio_file else mic_chunks(args.device)
        threading.Thread(target=lambda: session.send_bytes(chunks, finish=args.audio_file is not None), daemon=True).start()
        log(f"Soniox verbunden ({model}) — lausche …")
        for event in session.receive_events():
            if getattr(event, "error_code", None):
                log(f"Soniox Fehler: {event.error_code} {event.error_message}")
            for tok in (getattr(event, "tokens", None) or []):
                text = tok.text
                if tok.is_final:
                    if text.strip() == "<end>":
                        flush("end")
                    else:
                        with lock:
                            state["buf"].append(text)
                            state["last_final"] = time.time()
                else:
                    state["partial"] = text
            if getattr(event, "finished", False):
                log("Soniox Session beendet")
                break


def _env_bool(name: str, default: bool) -> bool:
    v = os.environ.get(name)
    if v is None:
        return default
    return v.strip().lower() in ("1", "true", "yes", "on")


def build_deepgram_params(lang: str, gate=None) -> tuple[list[tuple[str, str]], list[str]]:
    """Deepgram-WS-Parameter aus DEEPGRAM_*-ENV bauen. Liefert (params, warnings).

    Diarization: diarize_model und diarize NIEMALS kombinieren (Deepgram HTTP 400).
    """
    warnings: list[str] = []

    def _flag(name: str, default: bool) -> str:
        return "true" if _env_bool(name, default) else "false"

    def _split(env_name: str) -> list[str]:
        raw = os.environ.get(env_name, "").strip()
        return [x.strip() for x in re.split(r"[|\n]", raw) if x.strip()] if raw else []

    model = os.environ.get("DEEPGRAM_MODEL", "nova-3-general").strip()
    params: list[tuple[str, str]] = [
        ("model", model),
        ("language", lang),
        ("encoding", "linear16"),
        ("sample_rate", "16000"),
        ("channels", "1"),
        ("interim_results", _flag("DEEPGRAM_INTERIM_RESULTS", True)),
        ("smart_format", _flag("DEEPGRAM_SMART_FORMAT", True)),
        ("punctuate", _flag("DEEPGRAM_PUNCTUATE", True)),
        ("numerals", _flag("DEEPGRAM_NUMERALS", True)),
        ("vad_events", _flag("DEEPGRAM_VAD_EVENTS", True)),
        ("profanity_filter", _flag("DEEPGRAM_PROFANITY_FILTER", False)),
        ("endpointing", os.environ.get("DEEPGRAM_ENDPOINTING", "300")),
        ("utterance_end_ms", os.environ.get("DEEPGRAM_UTTERANCE_END_MS", "1000")),
    ]
    # Diarization: diarize_model und diarize duerfen NICHT kombiniert werden (Deepgram 400)
    dm = os.environ.get("DEEPGRAM_DIARIZE_MODEL", "").strip()
    if _env_bool("DEEPGRAM_DIARIZE", True):
        if dm:
            params.append(("diarize_model", dm))
        else:
            params.append(("diarize", "true"))
    else:
        params.append(("diarize", "false"))
    for term in _split("DEEPGRAM_KEYTERMS"):
        params.append(("keyterm", term))
    # Weckwort zusätzlich als Keyterm, sonst schluckt Deepgram kurze Wörter wie "Pi"
    if gate is not None and gate.enabled():
        for v in gate.variants:
            if v not in [t for k, t in params if k == "keyterm"]:
                params.append(("keyterm", v))
        warnings.append(f"Deepgram: Weckwort als Keyterm gepromptet: {gate.variants}")
    for phrase in _split("DEEPGRAM_SEARCH"):
        params.append(("search", phrase))
    for item in _split("DEEPGRAM_REPLACE"):
        params.append(("replace", item))
    kws = os.environ.get("DEEPGRAM_KEYWORDS", "").strip()
    if kws:
        if "nova-3" in model.lower():
            warnings.append("Deepgram: DEEPGRAM_KEYWORDS wird bei Nova 3 nicht unterstützt — ignoriert (nutze DEEPGRAM_KEYTERMS)")
        else:
            params.append(("keywords", kws.replace("|", ",")))
    if _env_bool("DEEPGRAM_DICTATION", False):
        if lang == "de":
            warnings.append("Deepgram: DEEPGRAM_DICTATION ist für Deutsch (de) nicht verfügbar — ignoriert")
        else:
            params.append(("dictation", "true"))
    redact = os.environ.get("DEEPGRAM_REDACT", "").strip()
    if redact:
        if lang == "de":
            warnings.append("Deepgram: DEEPGRAM_REDACT ist für Deutsch (de) nicht verfügbar — ignoriert")
        else:
            params.append(("redact", redact))
    return params, warnings


def run_deepgram(args, state: dict, lock: threading.Lock, flush, stop_timer: threading.Event) -> None:
    """Deepgram Live-STT (nova-3) inkl. Zusatzfunktionen — alle über DEEPGRAM_*-ENV steuerbar:
    smart_format, interim_results, endpointing, keyterm, diarize/diarize_model, punctuate,
    profanity_filter, redact, replace, search, keywords, vad_events, dictation, numerals, utterance_end_ms."""
    import asyncio
    from urllib.parse import urlencode
    import websockets

    key = os.environ.get("DEEPGRAM_API_KEY", "").strip()
    if not key:
        raise SystemExit("DEEPGRAM_API_KEY fehlt (in ~/pi-listen/.env setzen)")
    model = os.environ.get("DEEPGRAM_MODEL", "nova-3-general").strip()
    lang = "multi" if args.lang == "auto" else args.lang
    gate = getattr(args, "gate", None)
    params, warnings = build_deepgram_params(lang, gate)
    for w in warnings:
        log(w)
    url = "wss://api.deepgram.com/v1/listen?" + urlencode(params)
    log("Deepgram-Parameter: " + ", ".join(f"{k}={v}" for k, v in params if k not in ("encoding", "sample_rate", "channels")))


    mode = (os.environ.get("PI_STT_ACTIVE", "always").strip().lower() or "always")
    wake_only = mode == "wake"
    log(f"STT-Aktivmodus: {'nur nach Wake (Deepgram erst bei Weckwort, vorher lokal)' if wake_only else 'dauerhaft'} (PI_STT_ACTIVE={mode})")

    def handle_event(ev: dict) -> None:
        t = ev.get("type")
        if t == "Results":
            alts = (ev.get("channel") or {}).get("alternatives") or [{}]
            transcript = ((alts[0] or {}).get("transcript") or "").strip()
            if transcript:
                if ev.get("is_final"):
                    with lock:
                        state["buf"].append(transcript + " ")
                        state["last_final"] = time.time()
                    state["partial"] = ""
                else:
                    state["partial"] = transcript
            if ev.get("speech_final"):
                flush("end")
        elif t == "UtteranceEnd":
            flush("end")
        elif t == "Error":
            log_error(f"Deepgram Fehler: {ev}")

    def _connect_cm():
        headers = {"Authorization": f"Token {key}"}
        try:
            return websockets.connect(url, additional_headers=headers, max_size=None, ping_interval=20)
        except TypeError:
            return websockets.connect(url, extra_headers=headers, max_size=None, ping_interval=20)

    def _audio_gen():
        return file_chunks(args.audio_file, realtime=not args.no_realtime_file) if args.audio_file else mic_chunks(args.device)

    async def _run_always() -> None:
        async with _connect_cm() as ws:
            loop = asyncio.get_running_loop()
            q: asyncio.Queue = asyncio.Queue(maxsize=64)

            def reader() -> None:
                try:
                    for b in _audio_gen():
                        asyncio.run_coroutine_threadsafe(q.put(b), loop)
                    asyncio.run_coroutine_threadsafe(q.put(None), loop)
                except Exception as e:
                    log_error(f"Audio-Reader Fehler: {e!r}")

            threading.Thread(target=reader, daemon=True).start()
            log(f"Deepgram verbunden ({model}) — lausche …")

            async def sender() -> None:
                while True:
                    b = await q.get()
                    if b is None:
                        try:
                            await ws.send(json.dumps({"type": "CloseStream"}))
                        except Exception:
                            pass
                        return
                    await ws.send(b)

            stask = asyncio.create_task(sender())
            try:
                async for message in ws:
                    try:
                        ev = json.loads(message)
                    except Exception:
                        continue
                    handle_event(ev)
            except websockets.ConnectionClosed:
                pass
            finally:
                stask.cancel()

    async def _run_wake() -> None:
        """Deepgram nur, solange das Gate offen ist (nach Wake/Weckwort). Audio-Reader läuft dauerhaft
        und hält einen ~2-s-Ringpuffer, der beim Verbinden mitgeschickt wird."""
        loop = asyncio.get_running_loop()
        q: asyncio.Queue = asyncio.Queue(maxsize=128)
        hist: collections.deque = collections.deque(maxlen=32)
        hlock = threading.Lock()
        active = threading.Event()
        bseq = 0

        def reader() -> None:
            nonlocal bseq
            try:
                for b in _audio_gen():
                    with hlock:
                        bseq += 1
                        seq = bseq
                        hist.append((seq, b))
                        if active.is_set():
                            asyncio.run_coroutine_threadsafe(q.put((seq, b)), loop)
            except Exception as e:
                log_error(f"Audio-Reader Fehler: {e!r}")

        threading.Thread(target=reader, daemon=True).start()
        log("Deepgram-Bereitschaft: warte auf Wake (openWakeWord/Weckwort) …")
        while True:
            while not (gate is not None and gate.is_open()):
                await asyncio.sleep(0.12)
            log(f"Deepgram verbunden ({model}) — Wake aktiv, lausche …")
            try:
                cm = _connect_cm()
                async with cm as ws:
                    with hlock:
                        active.set()
                        snap = list(hist)
                        snap_seq = bseq
                    while not q.empty():
                        try:
                            q.get_nowait()
                        except Exception:
                            break

                    async def sender() -> None:
                        for _seq, b in snap:
                            await ws.send(b)
                        while True:
                            if not (gate is not None and gate.is_open()):
                                break
                            try:
                                seq, b = await asyncio.wait_for(q.get(), timeout=0.25)
                            except asyncio.TimeoutError:
                                continue
                            if seq <= snap_seq:
                                continue
                            await ws.send(b)
                        try:
                            await ws.send(json.dumps({"type": "CloseStream"}))
                        except Exception:
                            pass

                    stask = asyncio.create_task(sender())
                    try:
                        while True:
                            try:
                                message = await asyncio.wait_for(ws.recv(), timeout=0.4)
                            except asyncio.TimeoutError:
                                if not (gate is not None and gate.is_open()):
                                    break
                                continue
                            except websockets.ConnectionClosed:
                                break
                            try:
                                ev = json.loads(message)
                            except Exception:
                                continue
                            handle_event(ev)
                    finally:
                        active.clear()
                        stask.cancel()
            except Exception as e:
                log_error(f"Deepgram Verbindungsfehler: {type(e).__name__} {str(e)[:160]}")
            with hlock:
                active.clear()
            await asyncio.sleep(0.15)

    try:
        asyncio.run(_run_wake() if wake_only else _run_always())
    except KeyboardInterrupt:
        log("Abbruch (KeyboardInterrupt)")
    finally:
        log("Deepgram Session beendet")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--audio-file", help="PCM s16le 16k mono Datei statt Mikro (Test)")
    ap.add_argument("--no-realtime-file", action="store_true", help="Datei ohne Throttle einspeisen")
    ap.add_argument("--device", default=None, help="AVFoundation Audio-Geraeteindex (default: automatisch = System-Default-Input)")
    ap.add_argument("--engine", default=None, help="STT-Engine: soniox | deepgram (default: ENV PI_STT_ENGINE oder deepgram)")
    ap.add_argument("--model", default=None, help="Soniox-Modell (default SONIOX_MODEL oder stt-rt-v6)")
    ap.add_argument("--lang", default=None, help="Sprache: de (default) | auto/multi (automatische Erkennung) — oder ENV PI_LANG")
    ap.add_argument("--silence-flush", type=float, default=1.5, help="Flush nach X s ohne neue finale Tokens")
    ap.add_argument("--no-pi", action="store_true", help="nur STT, kein pi")
    ap.add_argument("--wake-word", default=None, help="Weckwort/Varianten mit | (default PI_WAKE_WORD oder 'pi')")
    ap.add_argument("--gate-mode", default=None, help="Intent Gate: session | wake | off (ENV PI_GATE_MODE)")
    ap.add_argument("--gate-window", type=float, default=None, help="Sekunden offen nach Weckwort (ENV PI_GATE_WINDOW)")
    args = ap.parse_args()

    load_dotenv()
    args.lang = (args.lang or os.environ.get("PI_LANG") or "de").strip().lower()
    if args.lang in ("", "autodetect", "multi"):
        args.lang = "auto"
    if not args.audio_file and args.device is None:
        _idx, devname = detect_input_device()
        log(f"Mikrofon (System-Default, folgt automatisch): {devname} [Index {_idx}]")
    log("=" * 60)
    log(f"pi_listen start (model={args.model}, lang={args.lang}, audio={'file:'+args.audio_file if args.audio_file else 'mic:'+(str(args.device) if args.device is not None else 'auto')})")

    pi = None if args.no_pi else PiRPC()
    if pi:
        pi.start()
        if not args.audio_file:
            if widget_enabled():
                start_widget(pi.session_file or "")
            else:
                stop_widget()
                log("Widget aus (PI_VOICE_WIDGET=false)")
    if not args.audio_file and _env_bool("PI_WAKE_OWW", True):
        spawn_wake_oww(args)

    engine = (args.engine or os.environ.get("PI_STT_ENGINE") or "deepgram").strip().lower()
    if engine not in ("soniox", "deepgram"):
        raise SystemExit(f"Ungültige PI_STT_ENGINE: {engine!r} (erlaubt: soniox | deepgram)")
    log(f"STT-Engine: {engine} (exklusiv — die andere ist aus)")
    if engine != "deepgram" and (os.environ.get("PI_STT_ACTIVE", "always").strip().lower() == "wake"):
        log("Hinweis: PI_STT_ACTIVE=wake ist nur mit Deepgram implementiert — Soniox läuft dauerhaft")

    lock = threading.Lock()
    state = {"buf": [], "last_final": 0.0, "partial": ""}

    if args.wake_word:
        os.environ["PI_WAKE_WORD"] = args.wake_word
    if args.gate_mode:
        os.environ["PI_GATE_MODE"] = args.gate_mode
    if args.gate_window is not None:
        os.environ["PI_GATE_WINDOW"] = str(args.gate_window)
    gate = WakeGate()
    args.gate = gate
    log(gate.info())

    def flush(reason: str) -> None:
        with lock:
            if not state["buf"]:
                return
            text = re.sub(r"\s+", " ", "".join(state["buf"])).strip()
            state["buf"].clear()
        if not text:
            return
        log(f"STT [{reason}]: {text}")
        if args.no_pi:
            allow, forward, why = gate.decide(text)
            log(f"Gate: {'durch' if allow else 'verworfen'} ({why})" +
                (f" — an pi: {forward}" if allow and forward != text else ""))
            return
        allow, forward, why = gate.decide(text)
        if not allow:
            if why == "weckwort-allein":
                notify("🎤 Gate", "Weckwort gehört — sprich weiter")
                log("Gate: Weckwort allein — Fenster offen, warte auf Befehl")
            elif why in ("kein-weckwort", "kein-deutsch"):
                log(f"Gate: verworfen ({why}): {text}")
                if gate.notify_reject:
                    notify("🎤 Gate", f"ignoriert: {text}")
            else:
                log(f"Gate: verworfen ({why})")
            return
        if forward != text:
            log(f"Gate: durch ({why}) — an pi: {forward}")
        notify("🎤 STT", forward)
        if pi is None:
            return
        ok = pi.prompt(forward)
        if not ok:
            log("prompt nicht angenommen")

    stop_timer = threading.Event()

    def timer_loop() -> None:
        while not stop_timer.is_set():
            time.sleep(0.25)
            with lock:
                age = time.time() - state["last_final"]
            if age > args.silence_flush:
                flush("stille")

    t = threading.Thread(target=timer_loop, daemon=True)
    t.start()

    try:
        if engine == "soniox":
            run_soniox(args, state, lock, flush, stop_timer)
        else:
            run_deepgram(args, state, lock, flush, stop_timer)
    except KeyboardInterrupt:
        log("Abbruch (KeyboardInterrupt)")
    except Exception as e:
        import traceback
        log_error(f"Listener-Fehler: {type(e).__name__}: {e}\n{traceback.format_exc()[-900:]}")
        raise
    finally:
        stop_timer.set()
        flush("ende")


if __name__ == "__main__":
    main()
