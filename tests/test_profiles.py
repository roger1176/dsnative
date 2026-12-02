from contextlib import nullcontext
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, Mock, patch

from dsnative.__main__ import add_controller, managed_bridge
from dsnative.physical import BLUETOOTH, Controller
from dsnative.profiles import load_profiles, save_profile
from dsnative.session_status import Phase, Status


class ProfilesTests(unittest.TestCase):
    def test_renames_only_the_selected_controller_and_rejects_duplicate_names(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "profiles.json"
            self.assertEqual(load_profiles(path), {})
            save_profile(path, "a" * 64, "  Sala ")
            save_profile(path, "b" * 64, "Azul")
            with self.assertRaises(ValueError):
                save_profile(path, "b" * 64, "sala")
            save_profile(path, "a" * 64, "Volante")
            self.assertEqual(load_profiles(path), {"a" * 64: "Volante", "b" * 64: "Azul"})

    def test_unreadable_profiles_are_preserved(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "profiles.json"
            path.write_text("damaged", encoding="utf-8")
            with self.assertRaises(ValueError):
                save_profile(path, "a" * 64, "Novo nome")
            self.assertEqual(path.read_text(encoding="utf-8"), "damaged")

    def test_status_rejects_a_raw_controller_path(self):
        status = Status(Phase.READY, controller_id="a" * 64)
        self.assertEqual(Status.decode(status.encode()), status)
        with self.assertRaises(ValueError):
            Status.decode(Status(Phase.READY, controller_id="device-path").encode())


class SavedSelectionTests(unittest.IsolatedAsyncioTestCase):
    async def test_waits_for_the_saved_controller_instead_of_using_another(self):
        selected = Controller(b"saved", BLUETOOTH, "020000000001")
        other = Controller(b"other", BLUETOOTH, "020000000002")
        session = Mock()
        phases = []
        options = SimpleNamespace(index=None, profile=selected.identity)
        stopped = Event()
        with (
            patch("dsnative.__main__.enumerate_pads", side_effect=[[other], [other, selected]]),
            patch("dsnative.__main__.asyncio.sleep", new_callable=AsyncMock),
            patch("dsnative.__main__.bridge", new_callable=AsyncMock) as bridge,
        ):
            await managed_bridge(None, options, session, phases.append, stopped)
        session.prepare.assert_called_once_with(selected.path)
        bridge.assert_awaited_once_with(None, options, selected.path, session, phases.append, selected.identity)
        self.assertEqual([status.phase for status in phases], [Phase.WAITING_PROFILE, Phase.FILTERING])


class EnrollmentTests(unittest.TestCase):
    def test_flashes_unsaved_candidates_sequentially_and_confirms_only_one(self):
        known = Controller(b"known", BLUETOOTH, "020000000001")
        first = Controller(b"first", BLUETOOTH, "020000000002")
        second = Controller(b"second", BLUETOOTH, "020000000003")
        flashed = []
        events = []

        def confirm(_hid, controller, _stopped, emit):
            flashed.append(controller)
            emit()
            return controller == second

        with (
            TemporaryDirectory() as directory,
            patch.dict(os.environ, LOCALAPPDATA=directory),
            patch("dsnative.__main__.connect_lock", return_value=nullcontext()),
            patch("dsnative.__main__.enumerate_pads", return_value=[known, first, second]),
            patch("dsnative.__main__.confirm_flashing_pad", side_effect=confirm),
        ):
            add_controller(None, SimpleNamespace(known_controller=[known.identity]), events.append, Event())
        self.assertEqual(flashed, [first, second])
        self.assertEqual(events, [
            Status(Phase.SEARCHING),
            Status(Phase.BLINKING, position=1, total=2),
            Status(Phase.BLINKING, position=2, total=2),
            Status(Phase.CONFIRMED, controller_id=second.identity),
        ])
