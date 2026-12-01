"""Physical HID sessions using the Windows HIDAPI backend."""

import asyncio
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
import logging

from .reports import BT_HID_SIZE, FEATURE_LENGTHS, PID, VID, battery, bt_output, rumble_v2, usb_feature, usb_input

USB = 1
BLUETOOTH = 2
BT_HID_SERVICE = b"00001124-0000-1000-8000-00805f9b34fb"
LOG = logging.getLogger(__name__)


@dataclass(frozen=True)
class Controller:
    path: bytes
    transport: int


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
            controllers[path] = Controller(path, transport)
    return sorted(controllers.values(), key=lambda pad: (pad.transport, pad.path))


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
                if not device.outputs.empty():
                    report = device.outputs.get_nowait()
                    if need_lightbar and report[2] & 4:
                        await send(bt_output(lightbar_setup(), sequence))
                        need_lightbar = False
                    await send(bt_output(report, sequence, rumble))
                    had_outputs = True
                haptics = device.haptics.poll(loop.time(), sequence)
                if haptics is not None:
                    await send(haptics)
                    device.bt_audio_reports += 1
                    device.bt_audio_effects += any(haptics[13:77])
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
            device.publish(translated)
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
