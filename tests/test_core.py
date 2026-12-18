"""Unit-Tests: .env-Loader, Deepgram-Parameter-Builder, MicWatchdog."""
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import pi_listen as pl  # noqa: E402


class TestLoadDotenv(unittest.TestCase):
    def test_loads_and_overrides_existing_env(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / ".env"
            p.write_text(
                "# Kommentar\n"
                "\n"
                "FOO=from_file\n"
                "BAR=\"quoted value\"\n"
                "BAZ='single'\n"
                "SPACED = trim me \n"
                "EMPTY=\n"
                "NOEQUALS\n",
                encoding="utf-8",
            )
            with mock.patch.dict(os.environ, {"FOO": "old", "KEEP": "1"}, clear=True):
                pl.load_dotenv(p)
                self.assertEqual(os.environ["FOO"], "from_file")  # .env ist autoritativ
                self.assertEqual(os.environ["BAR"], "quoted value")
                self.assertEqual(os.environ["BAZ"], "single")
                self.assertEqual(os.environ["SPACED"], "trim me")
                self.assertEqual(os.environ["EMPTY"], "")
                self.assertEqual(os.environ["KEEP"], "1")
                self.assertNotIn("NOEQUALS", os.environ)

    def test_missing_file_is_noop(self):
        with mock.patch.dict(os.environ, {"A": "1"}, clear=True):
            pl.load_dotenv(Path("/nonexistent/pi-listen-test.env"))
            self.assertEqual(dict(os.environ), {"A": "1"})


class DummyGate:
    def __init__(self, variants=None, enabled=True):
        self.variants = variants or []
        self._enabled = enabled

    def enabled(self):
        return self._enabled


def _params(env, lang="de", gate=None):
    with mock.patch.dict(os.environ, env, clear=True):
        params, warnings = pl.build_deepgram_params(lang, gate)
    return params, warnings


class TestDeepgramParams(unittest.TestCase):
    def test_defaults(self):
        params, warnings = _params({})
        d = dict(params)
        self.assertEqual(d["model"], "nova-3-general")
        self.assertEqual(d["language"], "de")
        self.assertEqual(d["encoding"], "linear16")
        self.assertEqual(d["sample_rate"], "16000")
        self.assertEqual(d["channels"], "1")
        self.assertEqual(d["interim_results"], "true")
        self.assertEqual(d["smart_format"], "true")
        self.assertEqual(d["punctuate"], "true")
        self.assertEqual(d["numerals"], "true")
        self.assertEqual(d["vad_events"], "true")
        self.assertEqual(d["profanity_filter"], "false")
        self.assertEqual(d["endpointing"], "300")
        self.assertEqual(d["utterance_end_ms"], "1000")
        self.assertEqual(d["diarize"], "true")
        self.assertNotIn("diarize_model", d)
        self.assertEqual(warnings, [])

    def test_language_multi_for_auto(self):
        params, _ = _params({}, lang="multi")
        self.assertEqual(dict(params)["language"], "multi")

    def test_diarize_model_without_diarize(self):
        params, _ = _params({"DEEPGRAM_DIARIZE_MODEL": "latest"})
        keys = [k for k, _ in params]
        self.assertIn("diarize_model", keys)
        self.assertNotIn("diarize", keys)
        self.assertEqual(dict(params)["diarize_model"], "latest")

    def test_diarize_disabled(self):
        params, _ = _params({"DEEPGRAM_DIARIZE": "false", "DEEPGRAM_DIARIZE_MODEL": "latest"})
        d = dict(params)
        self.assertEqual(d["diarize"], "false")
        self.assertNotIn("diarize_model", d)

    def test_keywords_ignored_for_nova3(self):
        params, warnings = _params({"DEEPGRAM_MODEL": "nova-3-general", "DEEPGRAM_KEYWORDS": "alpha|beta"})
        self.assertNotIn("keywords", dict(params))
        self.assertTrue(any("Nova 3" in w for w in warnings))

    def test_keywords_allowed_for_other_models(self):
        params, warnings = _params({"DEEPGRAM_MODEL": "nova-2-general", "DEEPGRAM_KEYWORDS": "alpha|beta"})
        self.assertEqual(dict(params)["keywords"], "alpha,beta")
        self.assertEqual(warnings, [])

    def test_de_ignores_dictation_and_redact(self):
        params, warnings = _params({"DEEPGRAM_DICTATION": "true", "DEEPGRAM_REDACT": "pci"}, lang="de")
        d = dict(params)
        self.assertNotIn("dictation", d)
        self.assertNotIn("redact", d)
        self.assertTrue(any("DICTATION" in w and "Deutsch" in w for w in warnings))
        self.assertTrue(any("REDACT" in w and "Deutsch" in w for w in warnings))

    def test_en_allows_dictation_and_redact(self):
        params, warnings = _params({"DEEPGRAM_DICTATION": "true", "DEEPGRAM_REDACT": "pci"}, lang="en")
        d = dict(params)
        self.assertEqual(d["dictation"], "true")
        self.assertEqual(d["redact"], "pci")
        self.assertEqual(warnings, [])

    def test_splits_pipe_and_newline_lists(self):
        params, _ = _params({
            "DEEPGRAM_KEYTERMS": "pi|alexa\nHey Pi",
            "DEEPGRAM_SEARCH": "wort1|wort2",
            "DEEPGRAM_REPLACE": "a:b|c:d",
        })
        self.assertEqual([v for k, v in params if k == "keyterm"], ["pi", "alexa", "Hey Pi"])
        self.assertEqual([v for k, v in params if k == "search"], ["wort1", "wort2"])
        self.assertEqual([v for k, v in params if k == "replace"], ["a:b", "c:d"])

    def test_gate_variants_added_as_keyterms_without_duplicates(self):
        gate = DummyGate(["pi", "hey pi"])
        params, warnings = _params({"DEEPGRAM_KEYTERMS": "pi"}, gate=gate)
        self.assertEqual([v for k, v in params if k == "keyterm"], ["pi", "hey pi"])
        self.assertTrue(any("Keyterm" in w for w in warnings))

    def test_disabled_gate_adds_no_keyterms(self):
        params, warnings = _params({}, gate=DummyGate(["pi"], enabled=False))
        self.assertEqual([v for k, v in params if k == "keyterm"], [])
        self.assertEqual(warnings, [])

    def test_flag_overrides(self):
        params, _ = _params({
            "DEEPGRAM_PROFANITY_FILTER": "true",
            "DEEPGRAM_SMART_FORMAT": "false",
            "DEEPGRAM_ENDPOINTING": "500",
            "DEEPGRAM_UTTERANCE_END_MS": "1200",
        })
        d = dict(params)
        self.assertEqual(d["profanity_filter"], "true")
        self.assertEqual(d["smart_format"], "false")
        self.assertEqual(d["endpointing"], "500")
        self.assertEqual(d["utterance_end_ms"], "1200")


class FakeProc:
    def __init__(self):
        self.killed = 0

    def kill(self):
        self.killed += 1


class TestMicWatchdog(unittest.TestCase):
    def test_device_switch_kills_capture(self):
        proc = FakeProc()
        names = ["Mikro A", "Mikro B"]
        logs, errors = [], []
        wd = pl.MicWatchdog(get_name=lambda: names.pop(0), log_fn=logs.append, error_fn=errors.append)
        wd.attach(proc, "Mikro A")
        wd.last = 100.0
        self.assertIsNone(wd.check(now=101.0))
        self.assertEqual(proc.killed, 0)
        self.assertEqual(wd.check(now=102.0), "switch")
        self.assertEqual(proc.killed, 1)
        self.assertEqual(wd.device_name, "Mikro B")
        self.assertEqual(len(logs), 1)
        self.assertIn("Mikrofon-Wechsel erkannt: Mikro A -> Mikro B", logs[0])
        self.assertEqual(errors, [])

    def test_no_data_timeout_logs_error_and_kills(self):
        proc = FakeProc()
        logs, errors = [], []
        wd = pl.MicWatchdog(get_name=lambda: "Mikro A", log_fn=logs.append, error_fn=errors.append)
        wd.attach(proc, "Mikro A")
        wd.last = 100.0
        self.assertIsNone(wd.check(now=105.9))
        self.assertEqual(proc.killed, 0)
        self.assertEqual(wd.check(now=106.1), "timeout")
        self.assertEqual(proc.killed, 1)
        self.assertEqual(len(errors), 1)
        self.assertIn("keine Daten", errors[0])
        self.assertIn("Mikro A", errors[0])
        self.assertEqual(logs, [])

    def test_touch_resets_timeout(self):
        wd = pl.MicWatchdog(get_name=lambda: "Mikro A", log_fn=lambda *_: None, error_fn=lambda *_: None)
        wd.last = time.time() - 10
        wd.touch()
        self.assertIsNone(wd.check(now=time.time()))

    def test_no_proc_no_error(self):
        errors = []
        wd = pl.MicWatchdog(get_name=lambda: "Mikro A", log_fn=lambda *_: None, error_fn=errors.append)
        wd.last = 0.0
        self.assertIsNone(wd.check(now=100.0))
        self.assertEqual(wd.device_name, "Mikro A")
        self.assertEqual(errors, [])

    def test_detach_stops_timeout_monitoring(self):
        proc = FakeProc()
        wd = pl.MicWatchdog(get_name=lambda: "Mikro A", log_fn=lambda *_: None, error_fn=lambda *_: None)
        wd.attach(proc, "Mikro A")
        wd.detach(proc)
        wd.last = 0.0
        self.assertIsNone(wd.check(now=100.0))
        self.assertEqual(proc.killed, 0)


if __name__ == "__main__":
    unittest.main()
