import asyncio
from contextlib import suppress
from inspect import iscoroutinefunction
import struct
from types import SimpleNamespace
import unittest

from dsnative.device import VirtualDevice
from dsnative.physical import BLUETOOTH, USB, enumerate_pads, physical_session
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
