"""USB descriptors, endpoint behavior and current controller state."""

import asyncio
import struct

from .audio_descriptor import AUDIO_INTERFACES
from .haptics import HapticsStream, PcmConverter
from .hid_descriptor import REPORT_DESCRIPTOR
from .reports import PID, VID, neutral_input

STALL = -32
NO_DEVICE = -19
INPUT_EP = 4
OUTPUT_EP = 3
PLAYBACK_EP = 1
CAPTURE_EP = 2
PACKET_BYTES = 392
CAPTURE_BYTES = 192

DEVICE_DESCRIPTOR = bytes.fromhex("12 01 00 02 00 00 00 40") + struct.pack(
    "<HHHBBBB", VID, PID, 0x0100, 1, 2, 0, 1
)
HID_DESCRIPTOR = bytes.fromhex("09 21 11 01 00 01 22") + struct.pack(
    "<H", len(REPORT_DESCRIPTOR)
)

STRINGS = {1: "Sony Interactive Entertainment", 2: "DualSense Wireless Controller"}


def string_descriptor(index, language):
    if index == 0 and language == 0:
        return b"\x04\x03\x09\x04"
    if index in STRINGS and language == 0x0409:
        raw = STRINGS[index].encode("utf-16-le")
        return bytes((len(raw) + 2, 3)) + raw
    return None


class VirtualDevice:
    def __init__(self, haptics_intensity=100, options=None):
        self.options = options
        self.effect_commands = None
        self.raw_input = neutral_input()
        self.haptics_intensity = haptics_intensity
        self.hid_interface = 3
        self.interfaces = [(1, 1, 0), (1, 2, 0), (1, 2, 0), (3, 0, 0)]
        self.features = {}
        self.online = False
        self.latest = neutral_input()
        self.inputs = asyncio.Queue(maxsize=1)
        self.outputs = asyncio.Queue(maxsize=32)
        self.haptics = HapticsStream(self.haptics_intensity)
        self.audio_frames = 0
        self.audio_packets = 0
        self.audio_urbs = 0
        self.audio_lost_packets = 0
        self.capture_packets = 0
        self.actuator_peaks = [0, 0]
        self.rumble_reports = 0
        self.bt_audio_reports = 0
        self.bt_audio_effects = 0
        self.bt_audio_drops = 0
        self.audio_generation = {1: 0, 2: 0}
        self.usb_generation = 0
        self.reset_usb()

    def reset_usb(self):
        self.usb_generation += 1
        self.configuration = 0
        self.audio_alt = {1: 0, 2: 0}
        self.audio_until = {1: 0, 2: 0}
        for interface in self.audio_generation:
            self.audio_generation[interface] += 1
        self.audio_controls = {
            (2, 1): b"\x00", (2, 2): b"\x00\x00",
            (5, 1): b"\x00", (5, 2): b"\x00\x00",
        }
        self.hid_idle = 0
        self.clear_outputs()

    def clear_outputs(self):
        while not self.outputs.empty():
            self.outputs.get_nowait()
        self.bt_audio_drops += self.haptics.drops + len(self.haptics.blocks)
        self.haptics = HapticsStream(self.haptics_intensity)

    def set_physical(self, features):
        self.online = features is not None
        self.features = features or {}
        self.clear_outputs()
        self.publish(neutral_input())

    def publish(self, report):
        self.latest = report
        if self.inputs.full():
            self.inputs.get_nowait()
        self.inputs.put_nowait(report)

    def descriptor(self, dtype, index, recipient, target):
        if recipient == 0x81 and target == self.hid_interface and index == 0:
            return {0x21: HID_DESCRIPTOR, 0x22: REPORT_DESCRIPTOR}.get(dtype)
        if recipient != 0x80:
            return None
        if dtype == 3:
            return string_descriptor(index, target)
        if index or target:
            return None
        if dtype == 1:
            return DEVICE_DESCRIPTOR
        if dtype == 2:
            hid = bytes((9, 4, self.hid_interface, 0, 2, 3, 0, 0, 0))
            endpoints = bytes.fromhex("07 05 84 03 40 00 06 07 05 03 03 40 00 06")
            body = AUDIO_INTERFACES + hid + HID_DESCRIPTOR + endpoints
            return struct.pack("<BBHBBBBB", 9, 2, 9 + len(body), len(self.interfaces),
                               1, 0, 0xC0, 250) + body
        return None

    def output(self, report):
        if not 48 <= len(report) <= 64 or report[0] != 2:
            return STALL
        if not self.online:
            return NO_DEVICE
        if self.outputs.full():
            return -11  # EAGAIN
        self.outputs.put_nowait(report)
        if report[1] & 2 and (report[1] & 1 or report[39] & 4):
            self.rumble_reports += 1
        return 0

    def control(self, setup, data):
        kind, request, value, target, length = struct.unpack("<BBHHH", setup)
        if kind & 0x80 == 0 and len(data) != length:
            return STALL, b""
        if request == 6 and kind in (0x80, 0x81):
            desc = self.descriptor(value >> 8, value & 255, kind, target)
            return (0, desc[:length]) if desc is not None else (STALL, b"")
        if (kind, request) == (0x80, 0) and value == target == 0:
            return 0, b"\x01\x00"[:length]  # Self-powered
        if (kind, request) in ((0x81, 0), (0x82, 0)) and value == 0:
            if (kind == 0x81 and target < len(self.interfaces)) or (
                kind == 0x82 and (target in (0, 0x01, 0x03, 0x82, 0x84))
            ):
                return 0, bytes(2)[:length]
        if (kind, request) == (0x80, 8) and value == target == 0:
            return 0, bytes((self.configuration,))[:length]
        if (kind, request) == (0, 9) and value in (0, 1) and target == length == 0:
            self.reset_usb()
            self.configuration = value
            return 0, b""
        if (kind, request) == (2, 1) and value == length == 0 and target in (0x03, 0x84):
            return 0, b""  # CLEAR_FEATURE ENDPOINT_HALT
        if target < len(self.interfaces):
            alt = self.audio_alt.get(target, 0)
            if (kind, request) == (0x81, 10) and value == 0:
                return 0, bytes((alt,))[:length]
            if (kind, request) == (1, 11) and length == 0:
                if target in self.audio_alt and value in (0, 1):
                    if value != alt:
                        self.audio_generation[target] += 1
                        self.audio_until[target] = 0
                        if target == PLAYBACK_EP:
                            self.haptics.pcm = PcmConverter(self.haptics_intensity)
                            self.haptics.drops += len(self.haptics.blocks)
                            self.haptics.blocks.clear()
                    self.audio_alt[target] = value
                    return 0, b""
                if value == 0:
                    return 0, b""
        if target == self.hid_interface:
            status, result = self.control_hid(kind, request, value, data)
            return status, result[:length]
        if target in (0x0200, 0x0500):
            status, result = self.control_audio(kind, request, value, target >> 8, data)
            return status, result[:length]
        return STALL, b""

    def control_hid(self, kind, request, value, data):
        report_type, report_id = divmod(value, 256)
        if (kind, request) == (0xA1, 1):
            if (report_type, report_id) == (1, 1):
                return 0, self.latest
            if report_type == 3 and report_id in self.features:
                return 0, self.features[report_id]
        if (kind, request) == (0x21, 9) and data[:1] == bytes((report_id,)):
            if (report_type, report_id) == (2, 2):
                return self.output(data), b""
            if (report_type, report_id) == (3, 8) and len(data) == 48:
                return 0, b""  # USB-specific command, acknowledged locally
        if (kind, request) == (0x21, 10) and report_id in (0, 1) and not data:
            self.hid_idle = report_type
            return 0, b""
        if (kind, request) == (0xA1, 2) and value in (0, 1):
            return 0, bytes((self.hid_idle,))
        return STALL, b""

    def control_audio(self, kind, request, value, unit, data):
        selector, channel = divmod(value, 256)
        key = (unit, selector)
        if channel or key not in self.audio_controls:
            return STALL, b""
        if (kind, request) == (0xA1, 0x81):
            return 0, self.audio_controls[key]
        if kind == 0xA1 and selector == 2 and request in (0x82, 0x83, 0x84):
            return 0, struct.pack("<h", {0x82: -0x6000, 0x83: 0, 0x84: 0x100}[request])
        if (kind, request) == (0x21, 1) and len(data) == len(self.audio_controls[key]):
            if selector == 1 and data[0] not in (0, 1):
                return STALL, b""
            if selector == 2 and not -0x6000 <= int.from_bytes(data, "little", signed=True) <= 0:
                return STALL, b""
            self.audio_controls[key] = data
            return 0, b""
        return STALL, b""

    def submit_audio(self, pcm):
        self.audio_packets += 1
        self.audio_frames += len(pcm) // 8
        for _, _, left, right in struct.iter_unpack("<hhhh", pcm):
            self.actuator_peaks[0] = max(self.actuator_peaks[0], abs(left))
            self.actuator_peaks[1] = max(self.actuator_peaks[1], abs(right))
        if not self.online:
            return
        if self.audio_controls[2, 1] == b"\x01":
            pcm = bytes(len(pcm))
        elif self.audio_controls[2, 2] != b"\x00\x00":
            gain = 10 ** (int.from_bytes(self.audio_controls[2, 2], "little", signed=True) / 5120)
            samples = (round(value * gain) for (value,) in struct.iter_unpack("<h", pcm))
            pcm = struct.pack(f"<{len(pcm) // 2}h", *samples)
        self.haptics.submit(pcm)
