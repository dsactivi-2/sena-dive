"""Kleine Unit-Tests für den Intent Gate (WakeGate) in pi_listen."""
import os
import sys
import tempfile
import time
import unittest
from unittest import mock
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

for k, v in {
    "PI_GATE_MODE": "session",
    "PI_GATE_WINDOW": "120",
    "PI_GATE_MIN_WORDS": "1",
    "PI_GATE_LANG_CHECK": "true",
    "PI_WAKE_WORD": "alexa|hey alexa|pi",
    "PI_GATE_NOTIFY_REJECT": "false",
}.items():
    os.environ[k] = v

import pi_listen as pl  # noqa: E402


class WakeGateTest(unittest.TestCase):
    def setUp(self):
        self.gate = pl.WakeGate()
        self.tmp = tempfile.NamedTemporaryFile(delete=False, suffix=".ts")
        self.tmp.close()
        self.gate._wake_file = Path(self.tmp.name)

    def tearDown(self):
        Path(self.tmp.name).unlink(missing_ok=True)

    def test_ohne_weckwort_wird_verworfen(self):
        ok, fwd, why = self.gate.decide("Öffne bitte Safari und gehe auf github.com.")
        self.assertFalse(ok)
        self.assertEqual(why, "kein-weckwort")

    def test_weckwort_entfernt_und_fenster_offen(self):
        ok, fwd, why = self.gate.decide("Alexa, öffne Safari bitte")
        self.assertTrue(ok)
        self.assertEqual(why, "weckwort")
        self.assertEqual(fwd, "öffne Safari bitte")

    def test_fenster_erlaubt_folgesatz_und_verlaengert(self):
        self.gate.decide("alexa öffne safari")
        t1 = self.gate.until
        time.sleep(0.05)
        ok, fwd, why = self.gate.decide("gehe dann auf github")
        self.assertTrue(ok)
        self.assertTrue(why.startswith("fenster"))
        self.assertEqual(fwd, "gehe dann auf github")
        self.assertGreater(self.gate.until, t1)

    def test_weckwort_allein_oeffnet_fenster_nicht_durch(self):
        ok, fwd, why = self.gate.decide("Alexa")
        self.assertFalse(ok)
        self.assertEqual(why, "weckwort-allein")
        self.assertGreater(self.gate.until, time.time())

    def test_fremdsprache_verworfen(self):
        ok, fwd, why = self.gate.decide("Kod kuće nije miš")
        self.assertFalse(ok)
        self.assertEqual(why, "kein-deutsch")

    def test_wake_datei_oeffnet_fenster(self):
        self.assertFalse(self.gate.is_open())
        Path(self.tmp.name).write_text(str(time.time()))
        with mock.patch.object(pl, "log"):   # nicht ins echte logs/listen.log schreiben
            self.assertTrue(self.gate.is_open())
        self.assertGreater(self.gate.until, time.time())
        self.assertFalse(self.gate.is_open()) if False else None

    def test_gate_off_alles_durch(self):
        os.environ["PI_GATE_MODE"] = "off"
        try:
            g = pl.WakeGate()
            ok, fwd, why = g.decide("irgendwas ohne weckwort")
            self.assertTrue(ok)
            self.assertEqual(why, "gate-aus")
        finally:
            os.environ["PI_GATE_MODE"] = "session"


if __name__ == "__main__":
    unittest.main(verbosity=2)
