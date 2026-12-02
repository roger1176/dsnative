"""Lifecycle management for the installed Windows drivers."""

import asyncio
import base64
from dataclasses import asdict, dataclass
import json
import logging
import os
from pathlib import Path
import re
import subprocess

from .usbip import BUS_ID, HOST
from .session_status import Phase

LOG = logging.getLogger(__name__)
SERVICE = "00001124-0000-1000-8000-00805f9b34fb"
PHYSICAL_DEVICE = re.compile(
    rf"^(?:HID|BTHENUM)\\\{{{SERVICE}\}}_VID&0002054C_PID&0CE6\\[^\\]+$",
    re.IGNORECASE,
)
PORT_BLOCK = re.compile(r"^Port\s+(\d+)\s*:", re.MULTILINE)
HID_ACCESS_PROBE = """
Add-Type @'
using System;
using System.Runtime.InteropServices;
public static class DSNativeHidAccess {
    [DllImport("kernel32.dll", EntryPoint="CreateFileW", SetLastError=true, CharSet=CharSet.Unicode)]
    private static extern IntPtr Open(string path, uint access, uint share, IntPtr security,
                                      uint mode, uint flags, IntPtr template);
    [DllImport("kernel32.dll")]
    private static extern bool CloseHandle(IntPtr handle);
    public static int AccessError(string path) {
        IntPtr handle = Open(path, 0x80000000, 3, IntPtr.Zero, 3, 0, IntPtr.Zero);
        if (handle == new IntPtr(-1)) return Marshal.GetLastWin32Error();
        CloseHandle(handle);
        return 0;
    }
}
'@
[DSNativeHidAccess]::AccessError($env:DSNATIVE_HID_PROBE)
"""


@dataclass(frozen=True)
class FilterState:
    enabled: bool
    inverse: bool
    devices: frozenset
    apps: frozenset

    @classmethod
    def parse(cls, output):
        lines = set(output.splitlines())
        for choices in (("--cloak-on", "--cloak-off"), ("--inv-on", "--inv-off")):
            if len(lines.intersection(choices)) != 1:
                raise OSError("O HidHide não retornou um estado de filtro reconhecível.")
        return cls("--cloak-on" in lines, "--inv-on" in lines,
                   cls.entries(lines, "dev-hide"), cls.entries(lines, "app-reg"))

    @staticmethod
    def entries(lines, command):
        entries = set()
        for line in lines:
            if line.startswith(f"--{command} "):
                match = re.fullmatch(r'--' + command + r' "([^"]+)"', line)
                if match is None:
                    raise OSError("O HidHide retornou uma entrada inválida.")
                entries.add(match[1])
        return frozenset(entries)


@dataclass(frozen=True)
class FilterChanges:
    devices: tuple
    app: str | None
    enabled_cloak: bool

    @classmethod
    def plan(cls, before, requested, executable):
        if before.inverse:
            raise OSError("O HidHide está em modo inverso. A configuração atual foi preservada.")
        existing = {path.casefold() for path in before.devices}
        if not before.enabled and existing - {path.casefold() for path in requested}:
            raise OSError("O HidHide tem outros controles cadastrados. Revise a lista antes de ativá-lo.")
        devices = tuple(path for path in requested if path.casefold() not in existing)
        app = None if executable.casefold() in {path.casefold() for path in before.apps} else executable
        return cls(devices, app, not before.enabled)

    def enable(self):
        args = []
        if self.app:
            args.extend(("--app-reg", self.app))
        for device in self.devices:
            args.extend(("--dev-hide", device))
        if self.enabled_cloak:
            args.append("--cloak-on")
        return args

    def restore(self, current):
        args = []
        remaining = {path.casefold() for path in current.devices}
        for device in self.devices:
            if device.casefold() in remaining:
                args.extend(("--dev-unhide", device))
                remaining.remove(device.casefold())
        if self.app and self.app.casefold() in {path.casefold() for path in current.apps}:
            args.extend(("--app-unreg", self.app))
        if self.enabled_cloak and current.enabled and not remaining and not current.inverse:
            args.append("--cloak-off")
        # If another tool added a controller while DSNative was active, leave its
        # global filter state alone.
        return args


def physical_instances(groups, hid_path):
    expected = hid_path.decode().casefold()
    for group in groups:
        for device in group["devices"]:
            if not device["present"] or device["symbolicLink"].casefold() != expected:
                continue
            node = device["deviceInstancePath"]
            parent = device["baseContainerDeviceInstancePath"]
            if node.upper().startswith("HID\\") and PHYSICAL_DEVICE.fullmatch(node):
                if parent and PHYSICAL_DEVICE.fullmatch(parent):
                    return (node, parent)
                return (node,)
    raise OSError("Não foi possível identificar com segurança o DualSense Bluetooth no HidHide.")


def imported_port(output, tcp_port):
    url = f"usbip://{HOST}:{tcp_port}/{BUS_ID.decode()}"
    matches = list(PORT_BLOCK.finditer(output))
    for index, match in enumerate(matches):
        end = matches[index + 1].start() if index + 1 < len(matches) else len(output)
        block = output[match.end():end]
        if any(line.strip() == f"-> {url}" for line in block.splitlines()):
            return int(match[1])
    return None


class WindowsTools:
    def __init__(self, usbip, hidhide):
        self.usbip = usbip
        self.hidhide = hidhide

    @classmethod
    def installed(cls):
        programs = Path(os.environ["ProgramFiles"])
        usbip = programs / "USBip" / "usbip.exe"
        hidhide = programs / "Nefarius Software Solutions" / "HidHide"
        for cli in (hidhide / "HidHideCLI.exe", hidhide / "x64" / "HidHideCLI.exe"):
            if usbip.is_file() and cli.is_file():
                return cls(usbip, cli)
        raise OSError("Instale os drivers oficiais usbip-win2 e HidHide para usar a conexão automática.")

    @staticmethod
    def run(executable, *args, env=None):
        try:
            # Driver tools must see EOF without consuming the bridge's stop pipe.
            result = subprocess.run([str(executable), *args], stdin=subprocess.DEVNULL, capture_output=True,
                                    encoding="utf-8", errors="replace", timeout=20,
                                    creationflags=subprocess.CREATE_NO_WINDOW, env=env)
        except subprocess.TimeoutExpired as error:
            raise OSError(f"{executable.name} demorou demais para responder.") from error
        if result.returncode:
            detail = result.stderr.strip() or result.stdout.strip()
            raise OSError(f"{executable.name} falhou ({result.returncode}). {detail}".strip())
        return result.stdout

    def filter_state(self):
        return FilterState.parse(self.run(self.hidhide, "--inv-state", "--cloak-state", "--dev-list", "--app-list"))

    def devices(self):
        try:
            return json.loads(self.run(self.hidhide, "--dev-gaming"))
        except ValueError as error:
            raise OSError("O HidHide não retornou a lista de controles esperada.") from error

    def apply_filter(self, args):
        if args:
            self.run(self.hidhide, *args)

    def attach(self, tcp_port):
        reply = self.run(self.usbip, "--tcp-port", str(tcp_port), "attach", "-r", HOST,
                         "-b", BUS_ID.decode(), "--once", "--terse")
        if not reply.strip().isdigit():
            raise OSError("O usbip-win2 não informou a porta da emulação.")

    def detach(self, tcp_port):
        port = self.port(tcp_port)
        if port is not None:
            self.run(self.usbip, "detach", "-p", str(port))

    def port(self, tcp_port):
        return imported_port(self.run(self.usbip, "port"), tcp_port)

    def physical_isolated(self, hid_path):
        shell = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
        command = base64.b64encode(HID_ACCESS_PROBE.encode("utf-16-le")).decode("ascii")
        result = self.run(shell, "-NoProfile", "-NonInteractive", "-EncodedCommand", command,
                          env={**os.environ, "DSNATIVE_HID_PROBE": hid_path.decode()})
        if not result.strip().isdigit():
            raise OSError("Não foi possível verificar se o HidHide isolou o controle físico.")
        # Sharing violations and missing paths do not prove the filter denied access.
        return int(result) == 5


class WindowsSession:
    def __init__(self, tools, state_dir, executable):
        self.tools = tools
        self.state_dir = state_dir
        self.journal = state_dir / "connection.json"
        self.executable = str(executable)
        self.hid_path = None
        self.tcp_port = None

    def recover(self):
        if not self.journal.exists():
            return
        try:
            raw = json.loads(self.journal.read_text(encoding="utf-8"))
            devices, app, enabled = raw["devices"], raw["app"], raw["enabled_cloak"]
            if (
                not isinstance(devices, list)
                or not all(isinstance(path, str) and PHYSICAL_DEVICE.fullmatch(path) for path in devices)
                or not isinstance(enabled, bool)
                or app is not None and (not isinstance(app, str) or app.casefold() != self.executable.casefold())
            ):
                raise ValueError("Invalid recovery values")
            changes = FilterChanges(tuple(devices), app, enabled)
        except (KeyError, TypeError, ValueError) as error:
            raise OSError("O registro de recuperação do DSNative está ilegível.") from error
        restore = changes.restore(self.tools.filter_state())
        if restore:
            self.tools.apply_filter(restore)
            if changes.restore(self.tools.filter_state()):
                raise OSError("O HidHide não confirmou a restauração. O registro foi preservado.")
        self.journal.unlink()

    def prepare(self, hid_path):
        requested = physical_instances(self.tools.devices(), hid_path)
        changes = FilterChanges.plan(self.tools.filter_state(), requested, self.executable)
        pending = self.journal.with_suffix(".tmp")
        with pending.open("w", encoding="utf-8") as stream:
            json.dump(asdict(changes), stream)
            stream.flush()
            os.fsync(stream.fileno())
        pending.replace(self.journal)
        self.tools.apply_filter(changes.enable())
        state = self.tools.filter_state()
        hidden = {path.casefold() for path in state.devices}
        apps = {path.casefold() for path in state.apps}
        if not state.enabled or state.inverse or not all(path.casefold() in hidden for path in requested):
            raise OSError("O HidHide não confirmou o filtro do DualSense.")
        if self.executable.casefold() not in apps:
            raise OSError("O HidHide não confirmou o acesso da ponte ao DualSense.")
        self.hid_path = hid_path

    async def attach_when_ready(self, device, tcp_port, notify=None):
        notice = False
        try:
            async with asyncio.timeout(30):
                while True:
                    if device.online:
                        isolated = await asyncio.to_thread(self.tools.physical_isolated, self.hid_path)
                        if isolated and device.online:
                            break
                        if device.online and not notice:
                            LOG.info("Desligue e religue o DualSense para aplicar o HidHide.")
                            if notify is not None:
                                notify(Phase.RECONNECT)
                            notice = True
                    await asyncio.sleep(.20)
        except TimeoutError as error:
            if not device.online:
                raise OSError("A conexão Bluetooth caiu. Ligue o DualSense e tente novamente.") from error
            raise OSError("Não foi possível isolar o DualSense. Desligue e religue o controle.") from error
        if await asyncio.to_thread(self.tools.port, tcp_port) is not None:
            raise OSError("Já há uma porta USB importada neste endereço.")
        if notify is not None:
            notify(Phase.ATTACHING)
        self.tcp_port = tcp_port
        attachment = asyncio.create_task(asyncio.to_thread(self.tools.attach, tcp_port))
        try:
            await asyncio.shield(attachment)
        except asyncio.CancelledError:
            await asyncio.gather(attachment, return_exceptions=True)
            raise
        LOG.info("DualSense USB virtual conectado. Abra o jogo.")

    def cleanup(self):
        try:
            if self.tcp_port is not None:
                self.tools.detach(self.tcp_port)
        finally:
            self.recover()


def connect_lock(state_dir):
    """Hold a lock file until the caller closes it, including across crashes."""
    import msvcrt

    state_dir.mkdir(parents=True, exist_ok=True)
    stream = (state_dir / "connection.lock").open("a+b")
    try:
        stream.seek(0)
        msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
    except OSError as error:
        stream.close()
        raise OSError("Já existe uma sessão do DSNative para este usuário.") from error
    return stream
