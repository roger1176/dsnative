"""Read-only Windows bench checks and portable interpretation of audio traces."""

import codecs
import re
import socket
import struct
import subprocess
import sys
from pathlib import Path

from .physical import BLUETOOTH, enumerate_pads
from .reports import PID, VID
from .usbip import HOST, VERSION

TRACE_START = "sessão de áudio iniciada"
TRACE_LINE = (
    "áudio | alt OUT/IN=%d/%d | URBs OUT=%d pacotes OUT=%d quadros OUT=%d "
    "pacotes IN silenciosos=%d | pico C3/C4=%d/%d | 0x32 enviados=%d com efeito=%d "
    "descartes=%d | rumble HID=%d"
)
TRACE_PATTERN = re.compile(
    r"alt OUT/IN=(?P<out>[01])/[01] \| URBs OUT=\d+ pacotes OUT=(?P<packets>\d+) "
    r"quadros OUT=(?P<frames>\d+) pacotes IN silenciosos=\d+ \| pico C3/C4=(?P<c3>\d+)/(?P<c4>\d+) "
    r"\| 0x32 enviados=(?P<reports>\d+) com efeito=(?P<effects>\d+) descartes=(?P<drops>\d+) "
    r"\| rumble HID=(?P<rumble>\d+)(?: \| perdas OUT=(?P<loss>\d+))?(?=\s*$)"
)


def inspect_trace(path):
    with path.open("rb") as stream:
        header = stream.read(3)
    encoding = "utf-16" if header.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)) else "utf-8-sig"

    latest = None
    with path.open(encoding=encoding, errors="replace") as stream:
        for line in stream:
            if TRACE_START in line:
                latest = None
            match = TRACE_PATTERN.search(line)
            if match:
                latest = {key: int(value) if value is not None else None
                          for key, value in match.groupdict().items()}
    return latest


def read_exact(connection, size):
    payload = bytearray()
    while len(payload) < size:
        chunk = connection.recv(size - len(payload))
        if not chunk:
            raise OSError("Resposta USB/IP incompleta")
        payload.extend(chunk)
    return payload


def exported_dualsense(port):
    with socket.create_connection((HOST, port), timeout=2) as connection:
        connection.sendall(struct.pack(">HHI", VERSION, 0x8005, 0))
        version, operation, status, count = struct.unpack(">HHII", read_exact(connection, 12))
        if (version, operation, status) != (VERSION, 5, 0) or count > 32:
            raise OSError("Resposta USB/IP inesperada")
        for _ in range(count):
            device = read_exact(connection, 312)
            vid, pid = struct.unpack_from(">HH", device, 300)
            interfaces = read_exact(connection, 4 * device[-1])
            if (vid, pid) == (VID, PID) and interfaces == bytes.fromhex("01010000 01020000 01020000 03000000"):
                return True
    return False


def powershell(command):
    return subprocess.run(
        ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command",
         "[Console]::OutputEncoding=[Text.UTF8Encoding]::new(); " + command],
        capture_output=True, encoding="utf-8", errors="replace", timeout=30,
    )


def inspect_windows(port):
    checks = []

    try:
        import hid

        pads = enumerate_pads(hid)
        count = sum(pad.transport == BLUETOOTH for pad in pads)
        checks.append((bool(count), "Controle Bluetooth", f"{count} DualSense detectado(s)"))
    except (ImportError, OSError) as error:
        checks.append((False, "Controle Bluetooth", str(error)))

    try:
        driver = powershell(
            "$ErrorActionPreference='Stop';"
            "(Get-CimInstance Win32_SystemDriver -Filter \"Name='usbip2_ude'\").State"
        )
        state = driver.stdout.strip()
        message = state or driver.stderr.strip() or "serviço usbip2_ude ausente"
        checks.append((driver.returncode == 0 and state == "Running", "Driver usbip-win2", message))
    except (OSError, subprocess.TimeoutExpired) as error:
        checks.append((False, "Driver usbip-win2", str(error)))

    try:
        exported = exported_dualsense(port)
        message = "DualSense composto exportado" if exported else "sem DualSense composto disponível"
        checks.append((exported, f"USB/IP em {HOST}:{port}", message))
    except OSError as error:
        checks.append((False, f"USB/IP em {HOST}:{port}", str(error)))

    try:
        inspector = Path(__file__).resolve().parents[1] / "scripts" / "Inspect-DualSenseAudio.ps1"
        path = str(inspector).replace("'", "''")
        result = powershell(f"& '{path}'")
        message = "\n".join(part.strip() for part in (result.stdout, result.stderr) if part.strip())
        checks.append((result.returncode == 0, "Associação PnP de HID e áudio", message))
    except (OSError, subprocess.TimeoutExpired) as error:
        checks.append((False, "Associação PnP de HID e áudio", str(error)))
    return checks


def diagnose(port, trace_log):
    success = True
    if sys.platform == "win32":
        for passed, label, description in inspect_windows(port):
            print(f"[{'OK' if passed else 'PENDENTE'}] {label} | {description}", flush=True)
            success &= passed
    else:
        print("[PENDENTE] Controle, USB/IP e PnP | as verificações de bancada exigem Windows")

    if trace_log is None:
        print("[ÁUDIO] Informe --trace-log para consultar os contadores de uma sessão.")
        return 0 if success else 1

    try:
        trace = inspect_trace(trace_log)
    except OSError as error:
        print(f"[PENDENTE] Áudio | {error}")
        return 1
    if trace is None:
        print("[PENDENTE] Áudio | nenhum contador na sessão mais recente")
        return 1

    alt = "ativo" if trace["out"] else "inativo"
    print(f"[ÁUDIO] Reprodução {alt} | {trace['frames']} quadros, {trace['packets']} pacotes OUT")
    print(f"[ÁUDIO] Pico C3/C4 na última janela {trace['c3']}/{trace['c4']} | "
          f"Bluetooth 0x32 {trace['reports']} enviados, {trace['effects']} com efeito")
    loss = trace["loss"] if trace["loss"] is not None else "indisponível nesse log"
    print(f"[ÁUDIO] Descartes Bluetooth {trace['drops']} | perdas OUT {loss} | rumble HID {trace['rumble']}")
    if trace["effects"]:
        print("[ÁUDIO] Houve escrita de háptica na sessão. Confirme o jogo e o efeito físico na bancada.")
    elif trace["frames"]:
        print("[ÁUDIO] PCM recebido sem escrita Bluetooth 0x32 com efeito registrada.")
    else:
        print("[ÁUDIO] Nenhum quadro PCM recebido nesta sessão.")
    return 0 if success else 1
