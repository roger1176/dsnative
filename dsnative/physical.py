"""Physical HID sessions using the Windows HIDAPI backend."""

import asyncio
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack, closing
from dataclasses import dataclass
from hashlib import sha256
from queue import Empty
import logging
import re
from time import monotonic

from .device_options import apply_input, apply_output
from .haptics import PERIOD, SILENCE, encode_haptics
from .reports import BT_HID_SIZE, FEATURE_LENGTHS, PID, VID, battery, bt_output, rumble_v2, usb_feature, usb_input

USB = 1
BLUETOOTH = 2
BT_HID_SERVICE = b"00001124-0000-1000-8000-00805f9b34fb"
LOG = logging.getLogger(__name__)


@dataclass(frozen=True)
class Controller:
    path: bytes
    transport: int
    serial: str = ""

    @property
    def identity(self):
        serial = self.serial.lower()
        if re.fullmatch(r"[a-f0-9]{12}", serial) and serial != "000000000000":
            return sha256(b"dualsense:bt:serial:" + serial.encode("ascii")).hexdigest()
        return sha256(b"dualsense:bt:path:" + self.path.lower()).hexdigest()


def enumerate_pads(hid):
    controllers = {}
    for info in hid.enumerate(VID, PID):
        if (info["usage_page"], info["usage"]) != (1, 5):
            continue
        path = info["path"]
        transport = info.get("bus_type", 0)
        if BT_HID_SERVICE in path.lower():
            transport = BLUETOOTH
        if transport in (USB, BLUETOOTH):
            controllers[path] = Controller(path, transport, info.get("serial_number") or "")
    return sorted(controllers.values(), key=lambda pad: (pad.transport, pad.path))


def cross_pressed(raw):
    # Bluetooth can supply the simple state before a client requests full HID reports.
    if len(raw) in (10, BT_HID_SIZE) and raw[0] == 1:
        return bool(raw[5] & 0x20)
    report = usb_input(bytes(raw))
    return bool(report[8] & 0x20) if report is not None else None


def identify_pad(hid, pads, stopped, timeout=30):
    states = {}
    candidates = set()
    decide_at = None
    deadline = monotonic() + timeout
    with ExitStack() as scope:
        handles = {}
        for pad in pads:
            handle = hid.device()
            scope.callback(handle.close)
            handle.open_path(pad.path)
            handles[pad] = handle
        while monotonic() < deadline and not stopped.is_set():
            for pad, handle in handles.items():
                pressed = cross_pressed(handle.read(BT_HID_SIZE, 10))
                if pressed is not None:
                    if pressed and states.get(pad) is False:
                        candidates.add(pad)
                        if decide_at is None:
                            decide_at = monotonic() + .15
                    states[pad] = pressed
            if decide_at is not None and monotonic() >= decide_at:
                # Simultaneous input is ambiguous. Wait for a new, unambiguous press.
                if len(candidates) == 1:
                    return candidates.pop()
                candidates.clear()
                decide_at = None
    return None


def confirm_flashing_pad(hid, pad, stopped, on_flash, timeout=8):
    with closing(hid.device()) as handle:
        handle.open_path(pad.path)
        report = bytearray(48)
        report[0] = 2
        report[2] = 0x10  # Update only the white player indicators.
        sequence = 0

        def show(mask):
            nonlocal sequence
            report[44] = 0x20 | mask
            write_report(handle, bt_output(report, sequence))
            sequence = (sequence + 1) & 15

        began = monotonic()
        phase = 0
        released = False
        if stopped.is_set():
            return False
        show(0x04)
        try:
            on_flash()
            while not stopped.is_set() and monotonic() - began < timeout:
                pressed = cross_pressed(handle.read(BT_HID_SIZE, 20))
                if pressed is False:
                    released = True
                elif pressed is True and released and not stopped.is_set():
                    return True
                next_phase = int((monotonic() - began) / .65)
                if next_phase != phase:
                    phase = next_phase
                    show(0 if phase % 2 else 0x04)
        finally:
            show(0)
    return False


def read_features(handle):
    features = {}
    for report_id, size in FEATURE_LENGTHS.items():
        try:
            report = usb_feature(report_id, bytes(handle.get_feature_report(report_id, size)))
        except OSError:
            LOG.debug("Leitura de feature 0x%02x falhou", report_id)
            continue
        if report is not None:
            features[report_id] = report
    return features


def lightbar_setup():
    command = bytearray(48)
    command[0] = 2
    command[39] = command[42] = 2
    return bytes(command)


def stop_effects(vibration_v2):
    command = bytearray(48)
    command[0] = 2
    command[1] = 0x0E if vibration_v2 else 0x0F
    if vibration_v2:
        command[39] = 4
    return bytes(command)


def restore_test_output(effect, previous, vibration_v2):
    """Release the tested output or restore its last command from the game."""
    report = bytearray(48)
    report[0] = 2
    if effect == "identify":
        report[2] = 4
        if previous is not None and previous[2] & 4:
            report[45:48] = previous[45:48]
    elif effect == "rumble":
        report[1] = 2 if vibration_v2 else 3
        if vibration_v2:
            report[39] = 4
        if previous is not None and previous[1] & 2:
            report[1] |= previous[1] & 1
            report[3:5] = previous[3:5]
            report[39] |= previous[39] & 4
    else:
        mask, offset = (8, 22) if effect == "left" else (4, 11)
        report[1] = mask
        if previous is not None and previous[1] & mask:
            report[offset:offset + 11] = previous[offset:offset + 11]
    return report


def write_report(handle, report):
    # HIDAPI on Windows pads short writes to the maximum output-report size.
    if handle.write(report) < len(report):
        raise OSError("Escrita HID incompleta")


async def relay(hid, device, selected=None):
    loop = asyncio.get_running_loop()
    with ThreadPoolExecutor(max_workers=1, thread_name_prefix="dsnative-hid") as worker:
        async def io(function, *args):
            return await loop.run_in_executor(worker, function, *args)

        previous_notice = None
        while True:
            try:
                pads = [pad for pad in await io(enumerate_pads, hid) if pad.transport == BLUETOOTH]
                if selected is None and len(pads) == 1:
                    selected = pads[0].path
                if not any(pad.path == selected for pad in pads):
                    notice = (
                        "Vários controles Bluetooth | selecione um com --index"
                        if selected is None and len(pads) > 1
                        else "Aguardando o DualSense Bluetooth"
                    )
                    if notice != previous_notice:
                        LOG.info("%s", notice)
                    previous_notice = notice
                else:
                    previous_notice = None
                    await physical_session(hid, device, selected, io)
            except OSError as error:
                LOG.debug("HID indisponível: %s", type(error).__name__)
            await asyncio.sleep(1)


async def physical_session(hid, device, path, io):
    loop = asyncio.get_running_loop()
    handle = hid.device()
    features = {}
    sequence = 0
    need_lightbar = True
    active = False
    had_outputs = False
    usb_generation = device.usb_generation
    read_timeout = 2
    options = device.options
    effect = ""
    effect_until = 0
    test_next = 0
    test_counter = 0
    last_game_outputs = {}
    custom_output = options is not None and (
        options["color"] is not None or any(t["mode"] != "game" for t in options["triggers"].values())
    )

    async def send(report):
        nonlocal sequence
        await io(write_report, handle, report)
        sequence = (sequence + 1) & 15

    try:
        await io(handle.open_path, path)
        features = await io(read_features, handle)
        rumble = rumble_v2(features.get(0x20))
        last_valid = loop.time()
        last_battery = None
        while True:
            if active:
                if usb_generation != device.usb_generation:
                    if had_outputs:
                        await send(bt_output(stop_effects(rumble), sequence, rumble))
                    had_outputs = False
                    usb_generation = device.usb_generation
                    last_game_outputs.clear()
                if not device.outputs.empty():
                    report = device.outputs.get_nowait()
                    for key, valid in (("rumble", report[1] & 2), ("left", report[1] & 8),
                                       ("right", report[1] & 4), ("identify", report[2] & 4)):
                        if valid:
                            last_game_outputs[key] = report
                    if custom_output:
                        report = apply_output(report, options)
                    if need_lightbar and report[2] & 4:
                        await send(bt_output(lightbar_setup(), sequence))
                        need_lightbar = False
                    await send(bt_output(report, sequence, rumble))
                    had_outputs = True
                if device.effect_commands is not None:
                    try:
                        requested = device.effect_commands.get_nowait()
                    except Empty:
                        requested = None
                    if requested and not effect:
                        effect = requested
                        effect_until = loop.time() + .5
                        test_next = loop.time()
                        test_counter = 0
                        if effect != "haptics":
                            test_report = bytearray(48)
                            test_report[0] = 2
                            if effect == "rumble":
                                test_report[1], test_report[3], test_report[4] = 3, 70, 70
                            elif effect == "identify":
                                await send(bt_output(lightbar_setup(), sequence))
                                test_report[2] = 4
                                test_report[45:48] = bytes((126, 182, 255))
                            else:
                                offset = 22 if effect == "left" else 11
                                test_report[1] = 8 if effect == "left" else 4
                                test_report[offset:offset + 3] = bytes((1, 48, 80))
                            await send(bt_output(test_report, sequence, rumble))
                            had_outputs = True
                if effect and loop.time() >= effect_until:
                    if effect == "haptics" and not device.haptics.active:
                        await send(encode_haptics(SILENCE, sequence, test_counter))
                    elif effect != "haptics":
                        restore = restore_test_output(effect, last_game_outputs.get(effect), rumble)
                        restore = apply_output(restore, options) if custom_output else restore
                        await send(bt_output(restore, sequence, rumble))
                    effect = ""
                haptics = device.haptics.poll(loop.time(), sequence)
                if haptics is not None:
                    await send(haptics)
                    device.bt_audio_reports += 1
                    device.bt_audio_effects += any(haptics[13:77])
                    had_outputs = True
                elif effect == "haptics" and loop.time() >= test_next:
                    amplitude = round(60 * device.haptics_intensity / 100)
                    tone = bytes((amplitude, amplitude, amplitude, amplitude, (-amplitude) & 255, (-amplitude) & 255))
                    samples = (tone * 11)[:64]
                    await send(encode_haptics(samples, sequence, test_counter))
                    test_counter += 1
                    test_next = loop.time() + PERIOD
                    had_outputs = True
            raw = await io(handle.read, BT_HID_SIZE, read_timeout)
            translated = usb_input(bytes(raw))
            if translated is None:
                if loop.time() - last_valid > 2:
                    raise OSError("Sessão sem relatórios completos")
                continue

            last_valid = loop.time()
            if not active:
                device.set_physical(features)
                active = True
                usb_generation = device.usb_generation
                LOG.info("DualSense físico conectado | Bluetooth")
                if custom_output:
                    if options["color"] is not None:
                        await send(bt_output(lightbar_setup(), sequence))
                        need_lightbar = False
                    report = apply_output(bytes((2,)) + bytes(47), options)
                    await send(bt_output(report, sequence, rumble))
                    had_outputs = True
            device.raw_input = translated
            device.publish(apply_input(translated, options) if options is not None else translated)
            charge = battery(translated)
            if charge != last_battery:
                LOG.info("Bateria | %s | %s", "-" if charge[0] is None else f"{charge[0]}%", charge[1])
                last_battery = charge
    finally:
        if active:
            device.set_physical(None)
            LOG.info("DualSense físico desconectado | Bluetooth")
        try:
            if had_outputs:
                await send(bt_output(stop_effects(rumble), sequence, rumble))
        except OSError:
            pass
        finally:
            await io(handle.close)


def probe_wired(hid, path):
    handle = hid.device()
    try:
        handle.open_path(path)
        last = None
        while True:
            report = bytes(handle.read(64, 500))
            if len(report) != 64 or report[0] != 1:
                continue
            current = report[1:7] + report[8:11] + report[53:54]
            if current == last:
                continue
            last = current
            percent, state = battery(report, wired=True)
            LOG.info("USB | eixos=%s | botões=%s | bateria=%s (%s)",
                     tuple(report[1:7]), report[8:11].hex(), percent, state)
    finally:
        handle.close()
