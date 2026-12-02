from contextlib import redirect_stdout
import io
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from dsnative.diagnostics import TRACE_LINE, TRACE_START, diagnose, inspect_trace


class DiagnosticsTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "trace.log"

    def test_trace_reports_effects_rumble_and_losses_as_distinct_counters(self):
        line = TRACE_LINE % (1, 0, 4, 8, 384, 0, 512, 1024, 5, 2, 1, 3)
        self.path.write_text(f"2026-12-01 08:01:01 {TRACE_START}\nINFO {line} | perdas OUT=7\n")
        self.assertEqual(inspect_trace(self.path), {
            "out": 1, "packets": 8, "frames": 384, "c3": 512, "c4": 1024,
            "reports": 5, "effects": 2, "drops": 1, "rumble": 3, "loss": 7,
        })

        output = io.StringIO()
        with redirect_stdout(output), patch("dsnative.diagnostics.sys.platform", "darwin"):
            self.assertEqual(diagnose(3240, self.path), 0)
        self.assertIn("2 com efeito", output.getvalue())
        self.assertIn("perdas OUT 7 | rumble HID 3", output.getvalue())

    def test_latest_session_ignores_old_samples_and_accepts_utf16_legacy_logs(self):
        line = TRACE_LINE % (1, 0, 1, 2, 96, 0, 11, 12, 1, 0, 0, 4)
        self.path.write_text(f"{line}\n{TRACE_START}\n", encoding="utf-16")
        self.assertIsNone(inspect_trace(self.path))
        self.path.write_text(f"{line}\n", encoding="utf-16")
        self.assertIsNone(inspect_trace(self.path)["loss"])
        self.assertEqual(inspect_trace(self.path)["rumble"], 4)

    def test_windows_diagnose_runs_every_check_before_returning_a_failure(self):
        checks = [(False, "Controle", "ausente"), (True, "USB/IP", "composto")]
        output = io.StringIO()
        with (
            patch("dsnative.diagnostics.sys.platform", "win32"),
            patch("dsnative.diagnostics.inspect_windows", return_value=checks) as windows,
            redirect_stdout(output),
        ):
            self.assertEqual(diagnose(4321, None), 1)
        windows.assert_called_once_with(4321)
        self.assertIn("[PENDENTE] Controle", output.getvalue())
        self.assertIn("[OK] USB/IP", output.getvalue())
