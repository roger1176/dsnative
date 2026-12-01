"""DualSense standard-model USB and Bluetooth report framing."""

import struct
import zlib

VID = 0x054C
PID = 0x0CE6
USB_INPUT_SIZE = 64
USB_OUTPUT_SIZE = 48
BT_HID_SIZE = 78
FEATURE_LENGTHS = {0x05: 41, 0x09: 20, 0x20: 64}


def checksum(seed, body):
    return struct.pack("<I", zlib.crc32(bytes((seed,)) + body))


def usb_input(report):
    if (
        len(report) != BT_HID_SIZE
        or report[0] != 0x31
        or report[1] & 0x0F == 2
        or report[-4:] != checksum(0xA1, report[:-4])
    ):
        return None
    return b"\x01" + report[2:65]


def neutral_input():
    report = bytearray(USB_INPUT_SIZE)
    report[:5] = b"\x01\x80\x80\x80\x80"
    report[8] = 8  # D-pad released
    report[33] = report[37] = 0x80  # Both touch contacts inactive
    report[53] = 0xF0  # Unknown battery state
    return bytes(report)


def usb_feature(report_id, report):
    size = FEATURE_LENGTHS[report_id]
    if len(report) != size or report[0] != report_id:
        return None
    if report[-4:] != checksum(0xA3, report[:-4]):
        return None
    return report[:-4] + bytes(4)


def rumble_v2(firmware):
    return None if firmware is None else int.from_bytes(firmware[44:46], "little") >= 0x0215


def bt_output(report, sequence, vibration_v2=None):
    if not USB_OUTPUT_SIZE <= len(report) <= 64 or report[0] != 2:
        raise ValueError("Invalid USB output report")
    body = bytearray(BT_HID_SIZE - 4)
    body[:3] = bytes((0x31, (sequence & 15) << 4, 0x10))
    body[3:50] = report[1:USB_OUTPUT_SIZE]
    # Only rewrite rumble flags if the game actually selected classic rumble.
    if vibration_v2 is not None and body[3] & 2 and (body[3] & 1 or body[41] & 4):
        body[3] = (body[3] & 0xFE) | int(not vibration_v2)
        body[41] = (body[41] & 0xFB) | (4 if vibration_v2 else 0)
    return bytes(body) + checksum(0xA2, body)


def battery(report, wired=False):
    value = report[53]
    mode = value >> 4
    state = {0: "discharging", 1: "charging", 2: "full"}.get(mode, "unknown")
    if mode > 2 or (wired and value == 0x10):
        return None, state
    return (100 if mode == 2 else min(100, 10 * (value & 15))), state
