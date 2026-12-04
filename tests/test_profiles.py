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
from dsnative.profiles import load_devices, save_configuration, save_device
from dsnative.session_status import Phase, Status


class ProfilesTests(unittest.TestCase):
    def test_renames_only_the_selected_controller_and_rejects_duplicate_names(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "profiles.json"
            self.assertEqual(load_devices(path), {})
            save_device(path, "a" * 64, "  Sala ")
            save_device(path, "b" * 64, "Azul")
            with self.assertRaises(ValueError):
                save_device(path, "b" * 64, "sala")
            save_device(path, "a" * 64, "Volante")
            self.assertEqual({key: device["name"] for key, device in load_devices(path).items()},
                             {"a" * 64: "Volante", "b" * 64: "Azul"})

    def test_unreadable_profiles_are_preserved(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "profiles.json"
            path.write_text("damaged", encoding="utf-8")
            with self.assertRaises(ValueError):
                save_device(path, "a" * 64, "Novo nome")
            self.assertEqual(path.read_text(encoding="utf-8"), "damaged")

    def test_legacy_names_migrate_and_profiles_are_isolated_per_device(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "profiles.json"
            first, second = "a" * 64, "b" * 64
            path.write_text(f'{{"version":1,"profiles":{{"{first}":"Sala","{second}":"Azul"}}}}', encoding="utf-8")
            self.assertEqual(load_devices(path)[first]["profiles"], {"Padrão": 100})
            save_configuration(path, first, "Noite", 35, create=True)
            save_device(path, first, "Sala nova")
            save_configuration(path, second, "Noite", 70, create=True)
            save_configuration(path, first, "Padrão")
            devices = load_devices(path)
            self.assertEqual(devices[first]["name"], "Sala nova")
            self.assertEqual(devices[first]["profiles"], {"Padrão": 100, "Noite": 35})
            self.assertEqual(devices[first]["active"], "Padrão")
            self.assertEqual(devices[second]["profiles"]["Noite"], 70)
            self.assertEqual(devices[second]["active"], "Noite")

    def test_rename_preserves_settings_and_refuses_case_insensitive_duplicates(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "profiles.json"
            key = "a" * 64
            save_device(path, key, "Sala")
            save_configuration(path, key, "Noite", {"haptics": 35, "color": "#7eb6ff"}, create=True)
            with self.assertRaises(ValueError):
                save_configuration(path, key, "padrão", rename="Noite")
            save_configuration(path, key, "Silêncio", rename="Noite")
            record = load_devices(path)[key]
            self.assertEqual(record["active"], "Silêncio")
            self.assertEqual(record["profiles"]["Silêncio"]["color"], "#7eb6ff")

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

    def test_enrollment_identifies_a_saved_pad_without_flashing(self):
        pad = Controller(b"saved", BLUETOOTH, "020000000001")
        events = []
        with (
            TemporaryDirectory() as directory,
            patch.dict(os.environ, LOCALAPPDATA=directory),
            patch("dsnative.__main__.connect_lock", return_value=nullcontext()),
            patch("dsnative.__main__.enumerate_pads", return_value=[pad]),
            patch("dsnative.__main__.confirm_flashing_pad") as flash,
        ):
            add_controller(None, SimpleNamespace(known_controller=[pad.identity]), events.append, Event())
        flash.assert_not_called()
        self.assertEqual(events[-1], Status(Phase.ALREADY_SAVED, controller_id=pad.identity))
