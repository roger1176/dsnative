from pathlib import Path
import runpy
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch


setup = runpy.run_path(str(Path(__file__).resolve().parents[1] / "scripts" / "windows-setup-entry.py"))
SetupSession = setup["SetupSession"]


class SetupTests(unittest.TestCase):
    def test_success_retains_normal_launch_and_restart_is_a_separate_state(self):
        for code, phase in ((0, "installed"), (3010, "restart")):
            with self.subTest(code=code), TemporaryDirectory() as directory:
                root = Path(directory)
                session = SetupSession(root / "engine.exe", root)
                app = root / "Programs" / "DSNative" / "DSNative.exe"
                app.parent.mkdir(parents=True)
                app.touch()
                with patch("subprocess.run", return_value=Mock(returncode=code)) as run:
                    session._run()
                self.assertEqual(session.snapshot()["phase"], phase)
                args = run.call_args.args[0]
                self.assertIn("/NORESTART", args)
                self.assertIn("/RESTARTEXITCODE=3010", args)
                self.assertIn(f"/DIR={app.parent}", args)

    def test_setup_failure_can_be_reported_without_launching_the_app(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            session = SetupSession(root / "engine.exe", root)
            with patch("subprocess.run", return_value=Mock(returncode=5)):
                session._run()
            self.assertEqual(session.snapshot()["phase"], "error")
            self.assertIn("Código 5", session.snapshot()["error"])
            with patch("subprocess.Popen") as popen:
                self.assertEqual(session.launch()["phase"], "error")
                popen.assert_not_called()

    def test_driver_timeout_requires_closing_before_retry(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            session = SetupSession(root / "engine.exe", root)
            session._log.parent.mkdir()
            session._log.write_text("2026-12-02 12:30:00.255   Driver timeout: HidHide\n", encoding="utf-8")
            with patch("subprocess.run", return_value=Mock(returncode=7)) as run:
                session._run()
                state = session.install()
            run.assert_called_once()
            self.assertEqual(state["phase"], "driver_timeout")
            self.assertIn("HidHide", state["error"])
            self.assertTrue(session._can_close())

    def test_silent_install_preserves_engine_arguments_and_result(self):
        args = ["/VERYSILENT", "/NORESTART", "/DIR=C:\\Example Apps\\DSNative"]
        with patch("subprocess.run", return_value=Mock(returncode=3010)) as run:
            self.assertEqual(setup["main"](args), 3010)
        self.assertEqual(run.call_args.args[0][1:], args)
