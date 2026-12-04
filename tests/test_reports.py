import struct
import unittest

from dsnative.device import VirtualDevice
from dsnative.device_options import apply_input, apply_output, settings
from dsnative.haptics import PERIOD, HapticsStream
from dsnative.hid_descriptor import REPORT_DESCRIPTOR
from dsnative.physical import restore_test_output
from dsnative.reports import battery, bt_output, checksum, neutral_input, rumble_v2, usb_feature, usb_input


class ReportTests(unittest.TestCase):
    def test_profile_maps_buttons_without_touching_other_report_fields(self):
        report = bytearray(neutral_input())
        report[1:7] = bytes((130, 128, 255, 128, 25, 255))
        report[8] = 0xB3
        report[9] = 0xA4
        config = settings({"remaps": {"X": "Quadrado", "Quadrado": "Círculo"},
                           "sticks": {"left": 12}, "triggers": {"left": {"point": 40}, "right": {"point": 100}}})
        result = apply_input(report, config)
        self.assertEqual(result[1:7], bytes((128, 128, 255, 128, 0, 255)))
        self.assertEqual(result[8:10], bytes((0xD3, 0xA8)))
        self.assertEqual(result[10:], report[10:])

    def test_profile_overrides_only_requested_lights_and_trigger(self):
        report = bytes((2, 3, 0)) + bytes(range(45))
        config = settings({"color": "#ff8030", "brightness": 50,
                           "triggers": {"right": {"mode": "light"}}})
        result = apply_output(report, config)
        self.assertEqual(result[1:3], bytes((7, 4)))
        self.assertEqual(result[3:11], report[3:11])
        self.assertEqual(result[11:14], bytes((1, 48, 45)))
        self.assertEqual(result[22:45], report[22:45])
        self.assertEqual(result[45:48], bytes((128, 64, 24)))

    def test_trigger_preview_restores_only_the_tested_side(self):
        game = bytearray(48)
        game[1] = 12
        game[11:14] = bytes((1, 10, 20))
        game[22:25] = bytes((1, 50, 60))
        restored = restore_test_output("left", game, False)
        self.assertEqual(restored[1], 8)
        self.assertEqual(restored[11:22], bytes(11))
        self.assertEqual(restored[22:25], bytes((1, 50, 60)))
        self.assertEqual(restore_test_output("left", None, False)[22:33], bytes(11))

    def test_input_preserves_gamepad_touch_motion_and_battery_bytes(self):
        body = bytes((0x31, 0x00)) + bytes(range(72))
        self.assertEqual(usb_input(body + checksum(0xA1, body)), b"\x01" + bytes(range(63)))
        self.assertIsNone(usb_input(body + bytes(4)))
        self.assertIsNone(usb_input(b"\x01" + bytes(63)))
        mic = bytes((0x31, 0x02)) + body[2:]
        self.assertIsNone(usb_input(mic + checksum(0xA1, mic)))

    def test_output_flags_and_checksum(self):
        usb = bytes([2, 3]) + bytes(range(46))
        modern = bt_output(usb, 0x2F, True)
        self.assertEqual(modern[:4], bytes.fromhex("31 f0 10 02"))
        self.assertEqual(modern[4:41], usb[2:39])
        self.assertEqual(modern[41], usb[39] | 4)
        self.assertEqual(modern[42:50], usb[40:48])
        self.assertEqual(modern[-4:].hex(), "3544efd4")
        self.assertEqual(bt_output(usb, 0, False)[3], 3)
        self.assertEqual(bt_output(bytes([2, 1]) + bytes(46), 0, True)[3], 1)
        with self.assertRaises(ValueError):
            bt_output(b"\x02", 0)

    def test_feature_validation_firmware_and_battery(self):
        body = bytearray(60)
        body[0] = 0x20
        struct.pack_into("<H", body, 44, 0x0215)
        feature = usb_feature(0x20, bytes(body) + checksum(0xA3, body))
        self.assertEqual(feature, bytes(body) + bytes(4))
        self.assertTrue(rumble_v2(feature))
        self.assertIsNone(usb_feature(0x20, bytes(body) + checksum(0xA2, body)))
        neutral = neutral_input()
        self.assertEqual(battery(neutral), (None, "unknown"))
        self.assertEqual((neutral[8], neutral[33], neutral[37]), (8, 128, 128))

    def test_haptics_uses_actuator_channels_and_plays_silence_tail(self):
        stream = HapticsStream()
        now = 20
        stream.submit(struct.pack("<hhhh", 30000, -30000, 0, 0) * 512)
        self.assertIsNone(stream.poll(now, 0))
        frame = struct.pack("<hhhh", 7000, -7000, 8192, -4096)
        stream.submit(frame * 50)
        stream.submit(frame * 462)
        out = stream.poll(now, 15)
        self.assertEqual(len(out), 142)
        self.assertEqual(out[:13].hex(), "32f09107fe0000000020009240")
        self.assertEqual(out[13:77], bytes((32, 240)) * 32)
        self.assertEqual(out[-4:], checksum(0xA2, out[:-4]))
        self.assertIsNone(stream.poll(now + 0.005, 0))
        for i in range(1, 25):
            silent = stream.poll(now + i * 0.011, i)
            self.assertEqual(silent[10], i)
            self.assertEqual(silent[13:77], bytes(64))
        self.assertIsNone(stream.poll(now + 1, 0))
        stream.submit(frame * 512)
        self.assertEqual(stream.poll(now + 2, 0)[10], 0)

    def test_profile_intensity_applies_only_to_native_actuators(self):
        pcm = struct.pack("<hhhh", 30000, -30000, 8192, -4096) * 512
        quiet = HapticsStream(50)
        quiet.submit(pcm)
        self.assertEqual(quiet.poll(2, 0)[13:77], bytes((16, 248)) * 32)
        muted = HapticsStream(0)
        muted.submit(pcm)
        self.assertIsNone(muted.poll(2, 0))

    def test_late_output_uses_bounded_queue_without_back_to_back_reports(self):
        stream = HapticsStream()
        for amplitude in range(2, 9):
            stream.submit(struct.pack("<hhhh", 0, 0, 256 * amplitude, 0) * 512)
        self.assertEqual(stream.drops, 3)
        self.assertEqual(stream.poll(2, 0)[13], 5)
        self.assertEqual(stream.poll(2.1, 1)[13], 6)
        self.assertIsNone(stream.poll(2.1 + PERIOD * 0.5, 2))
        self.assertEqual(stream.poll(2.1 + PERIOD, 2)[13], 7)

    def test_usb_composite_descriptor_structure(self):
        device = VirtualDevice()
        descriptor = device.descriptor(2, 0, 0x80, 0)
        self.assertEqual(int.from_bytes(descriptor[2:4], "little"), len(descriptor))
        interfaces = []
        endpoints = {}
        cursor = 0
        while cursor < len(descriptor):
            size, kind = descriptor[cursor:cursor + 2]
            self.assertGreaterEqual(size, 2)
            item = descriptor[cursor:cursor + size]
            if kind == 4:
                interface = (item[2], item[3], item[5], item[6])
                interfaces.append(interface)
            if kind == 5:
                endpoints[item[2]] = (*interface[:2], item[3] & 3, item[6])
            if kind == 0x21:
                self.assertEqual(int.from_bytes(item[-2:], "little"), len(REPORT_DESCRIPTOR))
            cursor += size
        self.assertEqual(cursor, len(descriptor))
        self.assertEqual(interfaces, [
            (0, 0, 1, 1), (1, 0, 1, 2), (1, 1, 1, 2),
            (2, 0, 1, 2), (2, 1, 1, 2), (3, 0, 3, 0),
        ])
        self.assertEqual(endpoints, {0x01: (1, 1, 1, 1), 0x82: (2, 1, 1, 1),
                                     0x84: (3, 0, 3, 6), 0x03: (3, 0, 3, 6)})
        self.assertEqual(len({item[0] for item in interfaces}), descriptor[4])
        self.assertIn(bytes.fromhex("0a 24 01 00 01 49 00 02 01 02"), descriptor)
        self.assertIn(bytes.fromhex("0b 24 02 01 04 02 10 01 80 bb 00"), descriptor)


if __name__ == "__main__":
    unittest.main()
