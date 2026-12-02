import asyncio
from contextlib import suppress
import struct
import unittest
from unittest.mock import patch

from dsnative.device import NO_DEVICE, VirtualDevice
from dsnative.diagnostics import exported_dualsense
from dsnative.hid_descriptor import REPORT_DESCRIPTOR
from dsnative.reports import neutral_input
from dsnative.usbip import ImportSession, LoopbackServer, Transfer


def setup(kind, request, value, target, length):
    return struct.pack("<BBHHH", kind, request, value, target, length)


def submit(seq, direction, endpoint, length, control=bytes(8), data=b"", packets=()):
    iso = b"".join(struct.pack(">IIII", offset, size, 0, 0) for offset, size in packets)
    return struct.pack(">IIIIIIiiiI", 1, seq, 0x10001, direction, endpoint, 0,
                       length, 0, len(packets) if packets else -1, 0) + control + data + iso


class UsbIpTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.device = VirtualDevice()
        self.device.set_physical({0x05: b"\x05" + bytes(range(40))})
        self.server = LoopbackServer(self.device)
        self.port = await self.server.start(0)
        self.addAsyncCleanup(self.server.close)

    async def connect(self):
        reader, writer = await asyncio.open_connection("127.0.0.1", self.port)
        self.addAsyncCleanup(self.close_client, writer)
        return reader, writer

    async def close_client(self, writer):
        writer.close()
        with suppress(ConnectionError):
            await writer.wait_closed()

    async def import_device(self):
        reader, writer = await self.connect()
        writer.write(bytes.fromhex("0111800300000000") + b"1-1".ljust(32, b"\0"))
        self.assertEqual(await reader.readexactly(8), bytes.fromhex("0111000300000000"))
        info = await reader.readexactly(312)
        self.assertEqual(info[300:304], bytes.fromhex("054c0ce6"))
        return reader, writer

    async def response(self, reader, sequence, status, actual, direction=0, packet_count=-1, errors=0):
        response = struct.unpack(">IIIIIiiiii8x", await reader.readexactly(48))
        self.assertEqual(response, (3, sequence, 0, 0, 0, status, actual, 0, packet_count, errors))
        return await reader.readexactly(actual) if direction else b""

    async def test_list_and_exclusive_import(self):
        reader, writer = await self.connect()
        writer.write(bytes.fromhex("0111800500000000"))
        reply = await reader.read()
        self.assertEqual(reply[:12], bytes.fromhex("011100050000000000000001"))
        self.assertEqual(reply[-16:], bytes.fromhex("01010000010200000102000003000000"))
        await self.import_device()
        reader, writer = await self.connect()
        writer.write(bytes.fromhex("0111800300000000") + b"1-1".ljust(32, b"\0"))
        self.assertEqual(await reader.read(), bytes.fromhex("0111000300000001"))

    async def test_diagnostic_detects_only_an_available_composite_export(self):
        self.assertTrue(await asyncio.to_thread(exported_dualsense, self.port))
        self.device.set_physical(None)
        self.assertFalse(await asyncio.to_thread(exported_dualsense, self.port))

    async def test_hid_descriptor_features_input_output_unlink_and_reconnect(self):
        reader, writer = await self.import_device()
        writer.write(submit(1, 1, 0, 512, setup(0x81, 6, 0x2200, 3, 512)))
        self.assertEqual(await self.response(reader, 1, 0, len(REPORT_DESCRIPTOR), 1), REPORT_DESCRIPTOR)

        writer.write(submit(2, 1, 0, 41, setup(0xA1, 1, 0x0305, 3, 41)))
        self.assertEqual(await self.response(reader, 2, 0, 41, 1), self.device.features[5])

        report = b"\x02\x0f" + bytes(46)
        writer.write(submit(3, 0, 3, len(report), data=report))
        await self.response(reader, 3, 0, 48)
        self.assertEqual(self.device.outputs.get_nowait(), report)
        writer.write(submit(4, 0, 0, 48, setup(0x21, 9, 0x0202, 3, 48), data=report))
        await self.response(reader, 4, 0, 48)
        self.assertEqual(self.device.outputs.get_nowait(), report)
        self.assertEqual(self.device.rumble_reports, 2)
        self.assertFalse(self.device.haptics.active)

        writer.write(submit(5, 1, 4, 64))
        self.assertEqual(await self.response(reader, 5, 0, 64, 1), neutral_input())
        writer.write(submit(6, 1, 4, 64))
        writer.write(struct.pack(">IIIIII24x", 2, 7, 0x10001, 0, 0, 6))
        reply = struct.unpack(">IIIIIi24x", await reader.readexactly(48))
        self.assertEqual(reply, (4, 7, 0, 0, 0, -104))

        self.device.set_physical(None)
        writer.write(submit(8, 0, 3, 48, data=report))
        await self.response(reader, 8, NO_DEVICE, 0)
        writer.write(submit(9, 1, 4, 64))
        self.assertEqual(await self.response(reader, 9, 0, 64, 1), neutral_input())

        changed = b"\x01\x42" + neutral_input()[2:]
        self.device.set_physical({})
        self.device.publish(changed)
        writer.write(submit(10, 1, 4, 64))
        self.assertEqual(await self.response(reader, 10, 0, 64, 1), changed)

    async def test_audio_packets_feed_haptics(self):
        reader, writer = await self.import_device()
        writer.write(submit(1, 0, 0, 0, setup(1, 11, 1, 1, 0)))
        await self.response(reader, 1, 0, 0)
        frame = struct.pack("<hhhh", 0, 0, 8192, -4096)
        lengths = [384] * 10 + [256]
        sizes = tuple((i * 384, size) for i, size in enumerate(lengths))
        pcm = frame * 512
        writer.write(submit(2, 0, 1, len(pcm), data=pcm, packets=sizes))
        await self.response(reader, 2, 0, len(pcm), packet_count=11)
        results = await reader.readexactly(16 * len(sizes))
        self.assertEqual(tuple(struct.iter_unpack(">IIII", results)),
                         tuple((offset, size, size, 0) for offset, size in sizes))
        self.assertEqual(self.device.audio_urbs, 1)
        self.assertEqual(self.device.audio_packets, 11)
        self.assertEqual(self.device.audio_frames, 512)
        self.assertEqual(self.device.actuator_peaks, [8192, 4096])
        self.assertEqual(self.device.rumble_reports, 0)
        translated = self.device.haptics.poll(100, 0)
        self.assertEqual(translated[13:77], bytes((32, 240)) * 32)

    async def test_capture_returns_silence_without_starting_playback(self):
        reader, writer = await self.import_device()
        writer.write(submit(1, 0, 0, 0, setup(1, 11, 1, 2, 0)))
        await self.response(reader, 1, 0, 0)
        writer.write(submit(2, 1, 2, 392, packets=((0, 196), (196, 196))))
        self.assertEqual(await self.response(reader, 2, 0, 384, direction=1, packet_count=2), bytes(384))
        results = await reader.readexactly(32)
        self.assertEqual(tuple(struct.iter_unpack(">IIII", results)),
                         ((0, 196, 192, 0), (196, 196, 192, 0)))
        self.assertEqual(self.device.capture_packets, 2)
        self.assertEqual(self.device.audio_alt, {1: 0, 2: 1})
        self.assertFalse(self.device.haptics.active)

    async def test_overdue_audio_batch_is_rejected_and_counted(self):
        reader, writer = await self.import_device()
        writer.write(submit(1, 0, 0, 0, setup(1, 11, 1, 1, 0)))
        await self.response(reader, 1, 0, 0)
        self.device.audio_until[1] = asyncio.get_running_loop().time() + 5
        writer.write(submit(2, 0, 1, 384, data=bytes(384), packets=((0, 384),)))
        await self.response(reader, 2, -11, 0, packet_count=1, errors=1)
        self.assertEqual(struct.unpack(">IIIi", await reader.readexactly(16)), (0, 384, 0, -11))
        self.assertEqual(self.device.audio_lost_packets, 1)
        self.assertEqual(self.device.audio_frames, 0)

    async def test_disconnect_during_iso_batch_drops_audio_from_previous_link(self):
        device = self.device
        device.control(setup(1, 11, 1, 1, 0), b"")
        # Leave old data queued as well as in flight, then interrupt the physical link
        # at the scheduling await rather than depending on a real clock.
        effect = struct.pack("<hhhh", 0, 0, 8192, -4096)
        device.haptics.submit(effect * 512)

        async def reconnect(_delay):
            device.set_physical(None)
            device.set_physical({})

        transfer = Transfer(1, 0, 1, 384, 0, 1, bytes(8), effect * 48, ((0, 384),))
        with patch("dsnative.usbip.asyncio.sleep", reconnect):
            status, payload, actual = await ImportSession(device, None).audio(transfer)
        self.assertEqual((status, payload, actual), (0, b"", 384))
        self.assertEqual(device.audio_lost_packets, 1)
        self.assertEqual(device.bt_audio_drops, 1)
        self.assertEqual(device.audio_frames, 0)
        self.assertFalse(device.haptics.active)

    async def test_empty_iso_packet_preserves_time_with_silence(self):
        reader, writer = await self.import_device()
        writer.write(submit(1, 0, 0, 0, setup(1, 11, 1, 1, 0)))
        await self.response(reader, 1, 0, 0)
        frame = struct.pack("<hhhh", 0, 0, 8192, -4096)
        pcm = frame * (512 - 48)
        packets = ((0, 0),) + tuple((index * 384, 384) for index in range(9)) + ((3456, 256),)
        writer.write(submit(2, 0, 1, len(pcm), data=pcm, packets=packets))
        await self.response(reader, 2, 0, len(pcm), packet_count=len(packets))
        await reader.readexactly(16 * len(packets))
        self.assertEqual(self.device.audio_lost_packets, 1)
        self.assertEqual(self.device.audio_frames, 464)
        packet = self.device.haptics.poll(100, 0)
        self.assertEqual(packet[13:77], bytes(6) + bytes((32, 240)) * 29)

    async def test_bad_packet_cannot_consume_unbounded_data(self):
        reader, writer = await self.import_device()
        writer.write(submit(1, 0, 1, 1024 * 1024))
        self.assertEqual(await reader.read(), b"")
        await self.import_device()

    async def test_close_terminates_pending_transfer(self):
        reader, writer = await self.import_device()
        writer.write(submit(1, 1, 4, 64))
        await self.response(reader, 1, 0, 64, 1)
        writer.write(submit(2, 1, 4, 64))
        await asyncio.wait_for(self.server.close(), 1)
        with suppress(ConnectionResetError):
            self.assertEqual(await reader.read(), b"")
