import asyncio
import os
from pathlib import Path
from queue import SimpleQueue
import sys
from tempfile import TemporaryDirectory
from threading import Event, Thread
import unittest
from unittest.mock import Mock, patch

from dsnative.desktop import DesktopSession, Exited, WorkerProcess
from dsnative.desktop_worker import supervise, watch_parent
from dsnative.profiles import save_device
from dsnative.session_status import Phase, Status


class StatusTests(unittest.TestCase):
    def test_status_round_trip_and_reject_unknown_state(self):
        signal = Status(Phase.READY, 20, False, 91)
        self.assertEqual(Status.decode(signal.encode()), signal)
        for message in (
            '{"phase": "unrecognized"}',
            '{"phase": "ready", "battery": 101}',
            '{"phase": "ready", "haptics": -1}',
            '{"phase": "ready", "charging": 123}',
            "[]",
        ):
            with self.subTest(message=message), self.assertRaises(ValueError):
                Status.decode(message)

    def test_pipe_close_also_requests_cleanup(self):
        reader, writer = os.pipe()
        stopped = Event()
        thread = Thread(target=watch_parent, args=(reader, stopped))
        thread.start()
        os.close(writer)
        thread.join(1)
        os.close(reader)
        self.assertTrue(stopped.is_set())

    def test_window_sends_stop_and_waits_for_exit_status(self):
        code = (
            "from dsnative.session_status import Phase, Status\n"
            "import sys\n"
            "print(Status(Phase.READY, 35).encode(), flush=True)\n"
            "assert sys.stdin.readline().strip() == 'stop'\n"
            "print(Status(Phase.STOPPED).encode(), flush=True)\n"
        )
        worker = WorkerProcess([sys.executable, "-c", code])
        try:
            self.assertEqual(worker.events.get(timeout=5), Status(Phase.READY, 35))
            worker.stop()
            self.assertEqual(worker.events.get(timeout=5), Status(Phase.STOPPED))
            self.assertEqual(worker.events.get(timeout=5), Exited(0))
        finally:
            worker.stop()
            worker.process.wait(timeout=5)


class SupervisorTests(unittest.IsolatedAsyncioTestCase):
    async def test_stop_waits_for_operation_cleanup(self):
        ended = asyncio.Event()
        received = []
        stopped = Event()

        async def connection():
            try:
                stopped.set()
                await asyncio.Event().wait()
            finally:
                await asyncio.sleep(0)
                ended.set()

        await asyncio.wait_for(supervise(connection(), stopped, received.append), 1)
        self.assertTrue(ended.is_set())
        self.assertEqual(received, [Status(Phase.STOPPING)])

    async def test_failure_during_cleanup_remains_visible(self):
        stopped = Event()

        async def connection():
            try:
                stopped.set()
                await asyncio.Event().wait()
            finally:
                raise OSError("could not restore filter")

        with self.assertRaisesRegex(OSError, "could not restore filter"):
            await asyncio.wait_for(supervise(connection(), stopped, lambda _: None), 1)


class DesktopSessionTests(unittest.TestCase):
    def test_update_notice_does_not_change_the_connection_state(self):
        with TemporaryDirectory() as directory:
            session = DesktopSession(None, Path(directory) / "profiles.json")
            self.assertIsNone(session.snapshot()["update_available"])
            self.assertIsNone(session.snapshot()["update_url"])
            with patch("dsnative.desktop.check_for_update", return_value="0.2.0"):
                session._look_for_update()
            snapshot = session.snapshot()
            self.assertEqual(snapshot["update_available"], "0.2.0")
            self.assertEqual(snapshot["update_url"], "https://github.com/roger1176/dsnative/releases/tag/v0.2.0")
            self.assertEqual(snapshot["phase"], "stopped")

    def test_live_connection_metrics_remain_distinct_and_stop_waits_for_exit(self):
        with TemporaryDirectory() as directory:
            worker = Mock(events=SimpleQueue())
            session = DesktopSession(None, Path(directory) / "profiles.json")
            with patch("dsnative.desktop.worker_command", return_value=["bridge", "worker"]), \
                    patch("dsnative.desktop.WorkerProcess", return_value=worker):
                self.assertEqual(session.connect()["phase"], "waiting")
            worker.events.put(Status(Phase.READY, 80, haptics=11, rumble=4, usb_audio=213))
            snapshot = session.snapshot()
            self.assertEqual((snapshot["haptics"], snapshot["rumble"], snapshot["usb_audio"]), (11, 4, 213))
            self.assertEqual(snapshot["battery"], 80)
            self.assertTrue(session.disconnect()["busy"])
            worker.stop.assert_called_once()
            worker.events.put(Status(Phase.STOPPED))
            worker.events.put(Exited(0))
            self.assertFalse(session.snapshot()["busy"])

    def test_enrollment_confirmation_survives_worker_exit_and_can_be_saved(self):
        with TemporaryDirectory() as directory:
            worker = Mock(events=SimpleQueue())
            session = DesktopSession(None, Path(directory) / "profiles.json")
            with patch("dsnative.desktop.worker_command", return_value=["bridge", "worker"]), \
                    patch("dsnative.desktop.WorkerProcess", return_value=worker):
                session.add_controller()
            worker.events.put(Status(Phase.CONFIRMED, controller_id="a" * 64))
            worker.events.put(Status(Phase.STOPPED))
            worker.events.put(Exited(0))
            self.assertTrue(session.snapshot()["can_save"])
            saved = session.save_device("Sala")
            self.assertEqual(saved["phase"], "stopped")
            self.assertEqual(saved["devices"], [{"id": "a" * 64, "name": "Sala", "active": "Padrão"}])


    def test_theme_persists_for_the_windows_user(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "profiles.json"
            session = DesktopSession(None, path)
            self.assertEqual(session.snapshot()["theme"], "dark")
            self.assertEqual(session.set_theme("light")["theme"], "light")
            self.assertEqual(DesktopSession(None, path).snapshot()["theme"], "light")
            self.assertEqual(session.set_theme("unknown")["theme"], "light")
            self.assertFalse(path.exists())

    def test_startup_selects_the_only_saved_controller(self):
        with TemporaryDirectory() as directory:
            profile_path = Path(directory) / "profiles.json"
            identity = "a" * 64
            save_device(profile_path, identity, "Sala")
            session = DesktopSession(None, profile_path)
            self.assertEqual(session.snapshot()["selected"], identity)
            save_device(profile_path, "b" * 64, "Quarto")
            self.assertIsNone(DesktopSession(None, profile_path).snapshot()["selected"])

    def test_saved_controller_can_be_connected_after_enrollment_worker_exits(self):
        with TemporaryDirectory() as directory:
            profile_path = Path(directory) / "profiles.json"
            identity = "a" * 64
            save_device(profile_path, identity, "Sala")
            session = DesktopSession(None, profile_path)
            worker = Mock(events=SimpleQueue())
            with patch("dsnative.desktop.worker_command", return_value=["bridge", "worker"]), \
                    patch("dsnative.desktop.WorkerProcess", return_value=worker) as start:
                session.add_controller()
                worker.events.put(Status(Phase.ALREADY_SAVED, controller_id=identity))
                worker.events.put(Status(Phase.STOPPED))
                worker.events.put(Exited(0))
                state = session.snapshot()
                self.assertEqual(state["phase"], "already_saved")
                self.assertEqual(state["active_name"], "Sala")
                self.assertFalse(state["busy"])
                session.connect()
            self.assertEqual(start.call_args.args[0][-2:], ["--profile", identity])


    def test_connection_passes_only_the_selected_devices_active_intensity(self):
        with TemporaryDirectory() as directory:
            profile_path = Path(directory) / "profiles.json"
            first, second = "a" * 64, "b" * 64
            save_device(profile_path, first, "Sala")
            save_device(profile_path, second, "Quarto")
            session = DesktopSession(None, profile_path)
            session.select_device(first)
            session.configure(first, "Noite", 35, True)
            session.select_device(second)
            self.assertEqual(session.snapshot()["configurations"], {"Padrão": 100})
            session.select_device(first)
            worker = Mock(events=SimpleQueue())
            with patch("dsnative.desktop.worker_command", return_value=["bridge", "worker"]), \
                    patch("dsnative.desktop.WorkerProcess", return_value=worker) as start:
                session.connect()
            self.assertEqual(start.call_args.args[0][-4:], ["--profile", first, "--haptics-intensity", "35"])


    def test_hiding_keeps_the_worker_and_exiting_waits_for_cleanup(self):
        with TemporaryDirectory() as directory:
            session = DesktopSession(None, Path(directory) / "profiles.json")
            session._window = Mock()
            session._tray = Mock()
            worker = Mock(events=SimpleQueue())
            session._worker = worker
            session.close()

            session._window.hide.assert_called_once()
            worker.stop.assert_not_called()
            self.assertTrue(session.snapshot()["busy"])

            with patch("dsnative.desktop.Thread") as thread:
                session._request_exit()
                session._request_exit()
                worker.stop.assert_called_once()
                session._window.destroy.assert_not_called()
                thread.assert_called_once()
            worker.events.put(Exited(0))
            session._await_cleanup()
            self.assertTrue(session._allow_close)
            session._window.destroy.assert_called_once()
