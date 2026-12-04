"""DSNative command-line entry point."""

import argparse
import asyncio
from collections import Counter
import ctypes
import json
import logging
import os
from pathlib import Path
import sys
from time import monotonic
import webbrowser

from .device import VirtualDevice
from .desktop_worker import run_worker, supervise
from .diagnostics import TRACE_LINE, TRACE_START, diagnose
from .physical import BLUETOOTH, USB, confirm_flashing_pad, enumerate_pads, identify_pad, probe_wired, relay
from .profiles import valid_controller_id
from .reports import battery
from .session_status import Phase, Status
from .usbip import HOST, LoopbackServer
from .windows_session import WindowsSession, WindowsTools, connect_lock

LOG = logging.getLogger("dsnative")


def tcp_port(text):
    port = int(text)
    if not 1024 <= port <= 65535:
        raise argparse.ArgumentTypeError("A porta deve estar entre 1024 e 65535")
    return port


def controller_id(text):
    if not valid_controller_id(text):
        raise argparse.ArgumentTypeError("Perfil de controle inválido")
    return text


def arguments():
    parser = argparse.ArgumentParser(prog="dsnative", description="Ponte DualSense para Windows 11")
    parser.add_argument("--verbose", action="store_true", help="Ativa logs de diagnóstico")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("list", help="Lista coleções HID dos controles DualSense padrão")
    probe = commands.add_parser("probe-usb", help="Mostra entradas de um DualSense USB")
    probe.add_argument("--index", type=int)
    bridge = commands.add_parser("bridge", help="Inicia uma ponte Bluetooth para USB/IP local")
    connect = commands.add_parser("connect", help="Gerencia automaticamente a conexão e a restauração do filtro")
    commands.add_parser("recover", help="Restaura o filtro de uma sessão interrompida")
    app = commands.add_parser("app", help="Abre a janela do DSNative")
    app.add_argument("--worker-exe", type=Path, help="Executável dedicado da ponte em builds de desenvolvimento")
    app.add_argument("--check-renderer", action="store_true", help="Verifica o painel HTML e o encerra")
    worker = commands.add_parser("worker", help="Executa a ponte controlada pela janela")
    worker_mode = worker.add_mutually_exclusive_group()
    worker_mode.add_argument("--profile", type=controller_id)
    worker_mode.add_argument("--add-controller", action="store_true")
    worker.add_argument("--device-settings")
    worker.add_argument("--enroll-target", type=controller_id)
    worker.add_argument("--haptics-intensity", type=int, choices=range(101), default=100, metavar="0-100")
    worker.add_argument("--known-controller", type=controller_id, action="append", default=[])
    for command, port in ((bridge, 3240), (connect, 0), (worker, 0)):
        command.add_argument("--index", type=int, help="Índice mostrado pelo comando list")
        command.add_argument("--port", type=tcp_port, default=port, metavar="1024-65535")
        command.add_argument("--trace-audio", action="store_true", help="Registra contadores de USB Audio e háptica")
        command.add_argument("--trace-log", type=Path, help="Também grava os contadores de áudio em um arquivo UTF-8")
    diagnostic = commands.add_parser("diagnose", help="Verifica a bancada Windows e resume um registro de áudio")
    diagnostic.add_argument("--port", type=tcp_port, default=3240, metavar="1024-65535")
    diagnostic.add_argument("--trace-log", type=Path, help="Arquivo de contadores gerado por bridge --trace-log")
    preview = commands.add_parser("preview", help="Abre a prévia navegável com dados simulados")
    preview.add_argument("--print-url", action="store_true", help="Mostra o endereço local sem abrir o navegador")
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


async def bridge(hid, options, selected, managed=None, emit=None, identity=None):
    from .device_options import settings

    options_json = getattr(options, "device_settings", None)
    configuration = settings(json.loads(options_json) if options_json else getattr(options, "haptics_intensity", 100))
    device = VirtualDevice(configuration["haptics"], configuration)
    device.effect_commands = getattr(options, "effect_commands", None)
    server = LoopbackServer(device)
    port = await server.start(options.port)
    LOG.info("USB/IP em %s:%d | DualSense composto | HID e USB Audio", HOST, port)
    timer = None
    period_set = False
    audio_logger = LOG.getChild("audio")
    handler = None
    try:
        if options.trace_log is not None:
            handler = logging.FileHandler(options.trace_log, encoding="utf-8")
            handler.setFormatter(logging.Formatter("%(asctime)s %(message)s"))
            audio_logger.addHandler(handler)
        timer = ctypes.WinDLL("winmm")
        period_set = timer.timeBeginPeriod(1) == 0
        async with asyncio.TaskGroup() as group:
            group.create_task(relay(hid, device, selected))
            if options.trace_audio or handler is not None:
                audio_logger.info(TRACE_START)
                group.create_task(trace_audio(device, audio_logger))
            if managed is not None:
                await managed.attach_when_ready(device, port, lambda phase: emit(Status(phase)) if emit else None)
                if emit is not None:
                    group.create_task(report_bridge(device, server, emit, identity))
    finally:
        if handler is not None:
            audio_logger.removeHandler(handler)
            handler.close()
        if period_set:
            timer.timeEndPeriod(1)
        await server.close()


async def report_bridge(device, server, emit, identity):
    previous = None
    while True:
        ready = device.online and server.importer is not None
        percent, charge = battery(device.latest) if ready else (None, None)
        phase = Phase.READY if ready else Phase.USB_LOST if device.online else Phase.LINK_LOST
        status = Status(phase, percent, charge == "charging", device.bt_audio_effects,
                        controller_id=identity, rumble=device.rumble_reports, usb_audio=device.audio_packets,
                        input_state=bytes(device.raw_input[1:10]).hex() if device.online else "")
        if status != previous:
            emit(status)
            previous = status
        await asyncio.sleep(.25)


def connect_windows(hid, options, emit=None, stopped=None):
    app = Path(sys.executable)
    source_runtime = sys.flags.isolated and app.name.casefold().startswith("dsnative")
    if not getattr(sys, "frozen", False) and not source_runtime:
        raise OSError("A conexão automática requer um executável dedicado do DSNative para o filtro de acesso.")
    state_dir = Path(os.environ["LOCALAPPDATA"]) / "DSNative"
    session = WindowsSession(WindowsTools.installed(), state_dir, app)
    with connect_lock(state_dir):
        session.recover()
        try:
            run = managed_bridge(hid, options, session, emit, stopped)
            if stopped is not None:
                run = supervise(run, stopped, emit)
            asyncio.run(run, loop_factory=asyncio.SelectorEventLoop)
        finally:
            session.cleanup()


def recover_windows():
    state_dir = Path(os.environ["LOCALAPPDATA"]) / "DSNative"
    if not state_dir.exists():
        return
    with connect_lock(state_dir):
        if (state_dir / "connection.json").exists():
            WindowsSession(WindowsTools.installed(), state_dir, Path(sys.executable)).recover()


def add_controller(hid, options, emit, stopped):
    state_dir = Path(os.environ["LOCALAPPDATA"]) / "DSNative"
    known = set(options.known_controller)
    target = getattr(options, "enroll_target", None)
    with connect_lock(state_dir):
        emit(Status(Phase.SEARCHING))
        deadline = monotonic() + 45
        while not stopped.is_set() and monotonic() < deadline:
            pads = [pad for pad in enumerate_pads(hid) if pad.transport == BLUETOOTH]
            if target is not None:
                pads = [pad for pad in pads if pad.identity == target]
            identities = Counter(pad.identity for pad in pads)
            candidates = [pad for pad in pads if pad.identity not in known and identities[pad.identity] == 1]
            if pads and not stopped.is_set() and all(pad.identity in known for pad in pads):
                identity = pads[0].identity if len(pads) == 1 else None
                emit(Status(Phase.ALREADY_SAVED, controller_id=identity))
                return
            if not candidates:
                stopped.wait(.5)
                continue
            for position, pad in enumerate(candidates, 1):
                if stopped.is_set() or monotonic() >= deadline:
                    break

                def flash():
                    emit(Status(Phase.BLINKING, position=position, total=len(candidates)))

                try:
                    confirmed = confirm_flashing_pad(hid, pad, stopped, flash)
                except OSError:
                    LOG.debug("DualSense indisponível durante a identificação")
                    continue
                if confirmed:
                    emit(Status(Phase.CONFIRMED, controller_id=pad.identity))
                    return
            if not stopped.is_set():
                emit(Status(Phase.SEARCHING))
                stopped.wait(.5)
        if not stopped.is_set():
            raise OSError("Ligue um DualSense ainda não cadastrado e aperte X quando os LEDs piscarem.")


async def managed_bridge(hid, options, session, emit=None, stopped=None):
    profile = getattr(options, "profile", None)
    waiting = False
    if emit is not None:
        emit(Status(Phase.WAITING_PROFILE if profile else Phase.WAITING))
    while True:
        pads = await asyncio.to_thread(enumerate_pads, hid)
        connected = [pad for pad in pads if pad.transport == BLUETOOTH]
        if profile is not None:
            matches = [pad for pad in connected if pad.identity == profile]
            if len(matches) > 1:
                raise OSError("Dois controles correspondem ao perfil. Identifique o DualSense pelo botão X.")
            if matches:
                controller = matches[0]
                break
        elif emit is not None and stopped is not None and options.index is None and len(connected) > 1:
            emit(Status(Phase.SELECTING))
            try:
                controller = await asyncio.to_thread(identify_pad, hid, connected, stopped)
            except OSError as error:
                raise OSError("Confira se os controles continuam conectados e tente novamente.") from error
            if stopped.is_set():
                return
            if controller is None:
                raise OSError("Clique em Conectar e aperte X em um único DualSense.")
            break
        elif options.index is not None or connected:
            controller = select(pads, options.index, BLUETOOTH)
            break
        if not waiting:
            LOG.info("Ligue o DualSense e conecte-o ao Windows via Bluetooth.")
            waiting = True
        await asyncio.sleep(1)
    if stopped is not None and stopped.is_set():
        return
    if emit is not None:
        emit(Status(Phase.FILTERING))
    session.prepare(controller.path)
    await bridge(hid, options, controller.path, session, emit, controller.identity)


async def trace_audio(device, logger):
    while True:
        await asyncio.sleep(5)
        logger.info(
            TRACE_LINE + " | perdas OUT=%d",
            device.audio_alt[1], device.audio_alt[2], device.audio_urbs, device.audio_packets,
            device.audio_frames, device.capture_packets, *device.actuator_peaks,
            device.bt_audio_reports, device.bt_audio_effects,
            device.bt_audio_drops + device.haptics.drops, device.rumble_reports, device.audio_lost_packets,
        )
        device.actuator_peaks[:] = [0, 0]


def main():
    options = arguments()
    logging.basicConfig(
        level=logging.DEBUG if options.verbose else logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
    )
    if options.command == "diagnose":
        return diagnose(options.port, options.trace_log)
    if options.command == "preview":
        url = Path(__file__).with_name("preview").joinpath("index.html").resolve().as_uri()
        if options.print_url or not webbrowser.open(url):
            print(url)
        return 0
    if options.command == "app":
        if sys.platform != "win32":
            LOG.error("Abra a janela do controle no Windows 11.")
            return 2
        from .desktop import open_desktop

        return open_desktop(options.worker_exe, options.check_renderer)
    if sys.platform != "win32":
        LOG.error("A interface HID deste protótipo requer Windows 11")
        return 2
    if options.command == "recover":
        try:
            recover_windows()
        except OSError as error:
            LOG.error("%s", error)
            return 1
        return 0
    try:
        import hid
    except ImportError:
        if options.command == "worker":
            print(Status(Phase.ERROR, detail="A biblioteca HID está ausente neste build.").encode(), flush=True)
            return 2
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
        elif options.command == "connect":
            connect_windows(hid, options)
        elif options.command == "worker":
            return run_worker(hid, options, add_controller if options.add_controller else connect_windows)
        else:
            selected = None
            if options.index is not None:
                selected = select(enumerate_pads(hid), options.index, BLUETOOTH).path
            # The Windows USB/IP client can reset its TCP connection while detaching.
            # Selector sockets handle that reset without Proactor's shutdown callback error.
            asyncio.run(bridge(hid, options, selected), loop_factory=asyncio.SelectorEventLoop)
    except KeyboardInterrupt:
        return 0
    except (OSError, ValueError) as error:
        LOG.error("%s", error)
        return 1
    except ExceptionGroup as error:
        known, unexpected = error.split((OSError, ValueError))
        if unexpected is not None:
            raise unexpected
        for item in known.exceptions:
            LOG.error("%s", item)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
