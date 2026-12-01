"""DSNative command-line entry point."""

import argparse
import asyncio
import ctypes
import logging
import sys

from .device import VirtualDevice
from .physical import BLUETOOTH, USB, enumerate_pads, probe_wired, relay
from .usbip import HOST, LoopbackServer

LOG = logging.getLogger("dsnative")


def tcp_port(text):
    port = int(text)
    if not 1024 <= port <= 65535:
        raise argparse.ArgumentTypeError("A porta deve estar entre 1024 e 65535")
    return port


def arguments():
    parser = argparse.ArgumentParser(prog="dsnative", description="Ponte DualSense para Windows 11")
    parser.add_argument("--verbose", action="store_true", help="Ativa logs de diagnóstico")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("list", help="Lista coleções HID dos controles DualSense padrão")
    probe = commands.add_parser("probe-usb", help="Mostra entradas de um DualSense USB")
    probe.add_argument("--index", type=int)
    bridge = commands.add_parser("bridge", help="Inicia uma ponte Bluetooth para USB/IP local")
    bridge.add_argument("--index", type=int, help="Índice mostrado pelo comando list")
    bridge.add_argument("--port", type=tcp_port, default=3240, metavar="1024-65535")
    bridge.add_argument("--trace-audio", action="store_true", help="Registra contadores de USB Audio e háptica")
    return parser.parse_args()


def select(pads, index, transport):
    if index is None:
        matches = [pad for pad in pads if pad.transport == transport]
        if len(matches) != 1:
            raise ValueError("Use list e informe --index para escolher o controle")
        return matches[0]
    if not 0 <= index < len(pads) or pads[index].transport != transport:
        raise ValueError("Índice inválido para o tipo de conexão")
    return pads[index]


async def bridge(hid, options, selected):
    device = VirtualDevice()
    server = LoopbackServer(device)
    await server.start(options.port)
    LOG.info("USB/IP em %s:%d | DualSense composto | HID e USB Audio", HOST, options.port)
    timer = None
    period_set = False
    try:
        timer = ctypes.WinDLL("winmm")
        period_set = timer.timeBeginPeriod(1) == 0
        async with asyncio.TaskGroup() as group:
            group.create_task(relay(hid, device, selected))
            if options.trace_audio:
                group.create_task(trace_audio(device))
    finally:
        if period_set:
            timer.timeEndPeriod(1)
        await server.close()


async def trace_audio(device):
    while True:
        await asyncio.sleep(5)
        LOG.info(
            "áudio | alt OUT/IN=%d/%d | URBs OUT=%d pacotes OUT=%d quadros OUT=%d "
            "pacotes IN silenciosos=%d | pico C3/C4=%d/%d | 0x32 enviados=%d com efeito=%d "
            "descartes=%d | rumble HID=%d",
            device.audio_alt[1], device.audio_alt[2], device.audio_urbs, device.audio_packets,
            device.audio_frames, device.capture_packets, *device.actuator_peaks,
            device.bt_audio_reports, device.bt_audio_effects,
            device.bt_audio_drops + device.haptics.drops, device.rumble_reports,
        )
        device.actuator_peaks[:] = [0, 0]


def main():
    options = arguments()
    logging.basicConfig(
        level=logging.DEBUG if options.verbose else logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
    )
    if sys.platform != "win32":
        LOG.error("A interface HID deste protótipo requer Windows 11")
        return 2
    try:
        import hid
    except ImportError:
        LOG.error("Instale a dependência do requirements.txt")
        return 2
    try:
        if options.command == "list":
            pads = enumerate_pads(hid)
            for index, pad in enumerate(pads):
                print(f"{index} | DualSense | {'Bluetooth' if pad.transport == BLUETOOTH else 'USB'}")
            if not pads:
                print("Nenhum DualSense detectado")
        elif options.command == "probe-usb":
            probe_wired(hid, select(enumerate_pads(hid), options.index, USB).path)
        else:
            selected = None
            if options.index is not None:
                selected = select(enumerate_pads(hid), options.index, BLUETOOTH).path
            asyncio.run(bridge(hid, options, selected))
    except KeyboardInterrupt:
        return 0
    except (OSError, ValueError) as error:
        LOG.error("%s", error)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
