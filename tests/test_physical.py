import asyncio
from collections import deque
from contextlib import suppress
from inspect import iscoroutinefunction
from itertools import count
import struct
from threading import Event
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from dsnative.device import VirtualDevice
from dsnative.physical import (
    BLUETOOTH, USB, Controller, confirm_flashing_pad, cross_pressed, enumerate_pads, identify_pad, physical_session,
)
from dsnative.reports import checksum, neutral_input


class FakeHid:
    def __init__(self):
        self.input = asyncio.Queue()
        self.writes = asyncio.Queue()
        self.closed = False

    def open_path(self, path):
        assert path == b"controller"

    def get_feature_report(self, report_id, length):
        body = bytearray(length - 4)
        body[0] = report_id
        if report_id == 0x20:
            body[44:46] = b"\x15\x02"
        return bytes(body) + checksum(0xA3, body)

    async def read(self, length, timeout):
        return (await self.input.get())[:length]

    def write(self, report):
        self.writes.put_nowait(report)
        return len(report)

    def close(self):
        self.closed = True


class PhysicalTests(unittest.IsolatedAsyncioTestCase):
    async def test_hid_session_forwards_effects_and_releases_on_disconnect(self):
        handle = FakeHid()
        hid = SimpleNamespace(device=lambda: handle)
        device = VirtualDevice()

        async def io(function, *args):
            return await function(*args) if iscoroutinefunction(function) else function(*args)

        async def cancel_session(task):
            task.cancel()
            with suppress(asyncio.CancelledError):
                await task

        task = asyncio.create_task(physical_session(hid, device, b"controller", io))
        self.addAsyncCleanup(cancel_session, task)
        body = b"\x31\x00\x55" + bytes(71)
        report = body + checksum(0xA1, body)
        handle.input.put_nowait(report)
        first = await asyncio.wait_for(device.inputs.get(), 1)
        self.assertEqual(first[:2], b"\x01\x55")
        self.assertTrue(device.online)
        self.assertEqual(device.features[5][0], 5)

        usb = b"\x02\x0f\x04" + bytes(42) + b"\x05\x20\x60"
        self.assertEqual(device.output(usb), 0)
        handle.input.put_nowait(report)
        setup = await asyncio.wait_for(handle.writes.get(), 1)
        effect = await asyncio.wait_for(handle.writes.get(), 1)
        self.assertEqual(setup[41], 2)
        self.assertEqual(effect[1], 0x10)
        self.assertEqual(effect[3:5], b"\x0e\x04")
        self.assertEqual(effect[47:50], usb[45:48])

        device.submit_audio(struct.pack("<hhhh", 0, 0, 8192, -4096) * 512)
        handle.input.put_nowait(report)
        haptics = await asyncio.wait_for(handle.writes.get(), 1)
        self.assertEqual(haptics[0], 0x32)
        self.assertEqual(haptics[13:77], bytes((32, 240)) * 32)
        self.assertEqual((device.bt_audio_reports, device.bt_audio_effects), (1, 1))

        await cancel_session(task)
        release = handle.writes.get_nowait()
        self.assertEqual(release[3:5], b"\x0e\x00")
        self.assertEqual(device.latest, neutral_input())
        self.assertFalse(device.online)
        self.assertTrue(handle.closed)

    def test_enumeration_checks_usage_and_bus_type(self):
        def info(path, bus, usage=5):
            return {"path": path, "bus_type": bus, "usage_page": 1, "usage": usage}

        rows = [
            info(b"USB", 1),
            info(b"not-a-controller", 2, usage=2),
            info(b"Bluetooth", 2),
            info(b"legacy-00001124-0000-1000-8000-00805F9B34FB", 0),
            info(b"unknown", 0),
        ]
        result = enumerate_pads(SimpleNamespace(enumerate=lambda _vid, _pid: rows))
        self.assertEqual([item.transport for item in result], [USB, BLUETOOTH, BLUETOOTH])
        self.assertEqual([item.path for item in result], [rows[0]["path"], rows[2]["path"], rows[3]["path"]])

    def test_selection_uses_a_new_press_and_closes_both_handles(self):
        first = Controller(b"first", BLUETOOTH)
        second = Controller(b"second", BLUETOOTH)
        opened = []
        closed = []

        def handle_for(reports):
            reports = deque(reports)
            handle = SimpleNamespace(open_path=opened.append, read=lambda *_: reports.popleft() if reports else b"")
            handle.close = lambda: closed.append(handle)
            return handle

        released = b"\x01" + bytes(9)
        pressed = released[:5] + b"\x20" + released[6:]
        first_handle = handle_for([pressed, pressed])
        second_handle = handle_for([released, pressed])
        devices = iter((first_handle, second_handle))
        hid = SimpleNamespace(device=lambda: next(devices))
        clock = count(step=.02)
        with patch("dsnative.physical.monotonic", side_effect=lambda: next(clock)):
            self.assertEqual(identify_pad(hid, [first, second], Event()), second)
        self.assertEqual(opened, [first.path, second.path])
        self.assertEqual(closed, [second_handle, first_handle])

    def test_cross_bit_in_full_bluetooth_report_requires_valid_checksum(self):
        body = bytearray(74)
        body[0] = 0x31
        body[9] = 0x20
        valid = bytes(body) + checksum(0xA1, body)
        self.assertIs(cross_pressed(valid), True)
        self.assertIsNone(cross_pressed(valid[:-1] + bytes([valid[-1] ^ 1])))

    def test_controller_identity_survives_path_change_when_serial_is_reported(self):
        original = Controller(b"first-path", BLUETOOTH, "020000000001")
        moved = Controller(b"another-path", BLUETOOTH, "020000000001")
        other = Controller(b"first-path", BLUETOOTH, "020000000002")
        self.assertEqual(original.identity, moved.identity)
        self.assertNotEqual(original.identity, other.identity)
        self.assertEqual(Controller(b"PATH", BLUETOOTH).identity, Controller(b"path", BLUETOOTH).identity)

    def test_confirmation_flashes_only_player_indicator_and_cleans_up(self):
        released = b"\x01" + bytes(9)
        pressed = released[:5] + b"\x20" + released[6:]
        reports = iter((pressed, released, pressed))
        handle = FakeHid()
        handle.read = lambda *_: next(reports)
        phases = []
        pad = Controller(b"controller", BLUETOOTH)
        result = confirm_flashing_pad(SimpleNamespace(device=lambda: handle), pad, Event(), lambda: phases.append("flash"))
        self.assertTrue(result)
        self.assertTrue(handle.closed)
        self.assertEqual(phases, ["flash"])
        for mask in (0x24, 0x20):
            packet = handle.writes.get_nowait()
            self.assertEqual(packet[3:50], b"\x00\x10" + bytes(41) + bytes([mask]) + bytes(3))
            self.assertEqual(packet[-4:], checksum(0xA2, packet[:-4]))

    def test_cancelling_the_flash_turns_the_indicator_off(self):
        handle = FakeHid()
        stopped = Event()
        pad = Controller(b"controller", BLUETOOTH)
        self.assertFalse(confirm_flashing_pad(SimpleNamespace(device=lambda: handle), pad, stopped, stopped.set))
        self.assertTrue(handle.closed)
        self.assertEqual([handle.writes.get_nowait()[46] for _ in range(2)], [0x24, 0x20])
