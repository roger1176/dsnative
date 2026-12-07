"""Windows desktop window and its bridge subprocess."""

from collections import Counter
import csv
from dataclasses import dataclass
import json
import logging
import os
from pathlib import Path
import ntpath
from queue import Empty, SimpleQueue
import subprocess
import sys
from tempfile import NamedTemporaryFile
from threading import Event, Lock, Thread
from time import monotonic, sleep

from . import __version__
from .device_options import settings
from .physical import BLUETOOTH, enumerate_pads
from .profiles import load_devices, save_configuration, save_device
from .session_status import Phase, Status
from .updates import check_for_update, release_page
from .windows_tray import install_tray


COPY = {
    Phase.WAITING: ("Aguardando DualSense", "Ligue o controle e conecte-o ao Windows por Bluetooth."),
    Phase.SELECTING: ("Escolha o controle", "Aperte X no DualSense que você quer usar. Os outros continuam conectados ao Windows."),
    Phase.WAITING_PROFILE: ("Aguardando o controle salvo", "Ligue o DualSense selecionado ou cancele para escolher outro."),
    Phase.SEARCHING: ("Procurando controles", "Ligue um DualSense ainda não cadastrado e conecte-o por Bluetooth no Windows."),
    Phase.ALREADY_SAVED: ("Controle já cadastrado", "Escolha um controle cadastrado e clique em Conectar."),
    Phase.BLINKING: ("Aperte X no controle", "Aperte X no DualSense com o LED branco piscando abaixo do touchpad."),
    Phase.CONFIRMED: ("Controle confirmado", "Dê um nome ao DualSense e clique em Salvar controle."),
    Phase.FILTERING: ("Preparando controle", "Verificando o acesso ao DualSense."),
    Phase.RECONNECT: ("Reconecte o controle", "Desligue e ligue o DualSense para aplicar o filtro."),
    Phase.ATTACHING: ("Conectando", "O Windows está preparando o dispositivo USB virtual."),
    Phase.READY: ("Pronto para jogar", "Abra um jogo compatível com DualSense. Mantenha sua saída de áudio habitual no Windows."),
    Phase.LINK_LOST: ("Conexão interrompida", "Ligue o mesmo controle para aguardar a reconexão."),
    Phase.USB_LOST: ("USB virtual desconectado", "Clique em Desconectar e depois em Conectar para retomar."),
    Phase.STOPPING: ("Desconectando", "Removendo o USB virtual e restaurando o filtro."),
    Phase.STOPPED: ("Desconectado", "Conecte o DualSense por Bluetooth para começar."),
    Phase.ERROR: ("A conexão falhou", "Confira os detalhes e tente novamente."),
}


@dataclass(frozen=True)
class Exited:
    code: int


def worker_command(executable):
    if executable is None:
        if not getattr(sys, "frozen", False):
            raise OSError("O executável da ponte está ausente neste build de desenvolvimento.")
        path = Path(sys.executable).with_name("DSNativeBridge.exe")
        if not path.is_file():
            raise OSError("A ponte do DSNative está ausente. Repare a instalação e tente novamente.")
        return [str(path), "worker"]
    path = executable.resolve(strict=True)
    if not path.is_file() or path.suffix.casefold() != ".exe":
        raise OSError("Selecione o executável dedicado da ponte.")
    return [str(path), "-X", "utf8", "-m", "dsnative", "worker"]


class WorkerProcess:
    def __init__(self, command):
        self.events = SimpleQueue()
        self.process = subprocess.Popen(
            command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            encoding="utf-8", errors="replace", bufsize=1,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        Thread(target=self._read, daemon=True).start()

    def _read(self):
        try:
            with self.process.stdout as output:
                for line in output:
                    try:
                        self.events.put(Status.decode(line))
                    except (KeyError, TypeError, ValueError):
                        self.events.put(Status(Phase.ERROR, detail="Resposta inválida da ponte."))
                        self.stop()
                        break
        finally:
            code = self.process.wait()
            self.process.stdin.close()
            self.events.put(Exited(code))

    def stop(self):
        self.send("stop")

    def send(self, command):
        try:
            if not self.process.stdin.closed:
                self.process.stdin.write(command + "\n")
                self.process.stdin.flush()
        except (OSError, ValueError):
            pass


class DesktopSession:
    """Owns the worker and profiles independently of the window renderer."""

    def __init__(self, worker_exe, profiles_path):
        self._worker_exe = worker_exe
        self._window = None
        self._devices_path = profiles_path
        self._theme_path = profiles_path.with_name("theme.txt")
        try:
            self._theme = "light" if self._theme_path.read_text(encoding="utf-8").strip() == "light" else "dark"
        except (OSError, UnicodeError):
            self._theme = "dark"
        self._lock = Lock()
        self._worker = None
        self._running_device = None
        self._adding = False
        self._stopping = False
        self._close_pending = False
        self._allow_close = False
        self._tray = None
        self._selected = None
        self._notice = ""
        self._update_available = None
        self._devices = {}
        self._present = []
        self._discovery_notice = ""
        self._games = set()
        self._status = Status(Phase.STOPPED)
        self._revision = 0
        try:
            self._devices = load_devices(profiles_path)
            if len(self._devices) == 1:
                self._selected = next(iter(self._devices))
        except (OSError, ValueError) as error:
            self._notice = str(error)

    def _update(self, status):
        self._status = status
        self._revision += 1

    def _drain(self):
        while self._worker is not None:
            try:
                event = self._worker.events.get_nowait()
            except Empty:
                break
            if isinstance(event, Exited):
                self._worker = None
                self._running_device = None
                self._adding = False
                self._stopping = False
                if self._status.phase == Phase.ERROR:
                    continue
                if event.code:
                    self._update(Status(Phase.ERROR, detail="A ponte encerrou inesperadamente."))
                elif self._status.phase not in (Phase.CONFIRMED, Phase.ALREADY_SAVED):
                    self._update(Status(Phase.STOPPED))
            elif event.phase == Phase.ERROR or (
                not self._stopping and not (self._adding and event.phase == Phase.STOPPED)
            ):
                self._update(event)
                if event.phase == Phase.ALREADY_SAVED and event.controller_id in self._devices:
                    self._selected = event.controller_id

    def _scan_devices(self):
        try:
            import hid

            ids = Counter(pad.identity for pad in enumerate_pads(hid) if pad.transport == BLUETOOTH)
            present = [key for key, count in ids.items() if count == 1]
            notice = "Dois controles não puderam ser diferenciados." if len(present) != len(ids) else ""
        except (ImportError, OSError) as error:
            present = []
            notice = f"Não foi possível listar os controles Bluetooth: {error}"
        with self._lock:
            self._present = present
            self._discovery_notice = notice

    def refresh_devices(self):
        self._scan_devices()
        return self.snapshot()

    def set_theme(self, theme):
        with self._lock:
            if theme in ("light", "dark"):
                try:
                    self._theme_path.parent.mkdir(parents=True, exist_ok=True)
                    with NamedTemporaryFile(mode="w", encoding="utf-8", dir=self._theme_path.parent, delete=False) as stream:
                        temporary = Path(stream.name)
                        try:
                            stream.write(theme)
                            stream.close()
                            temporary.replace(self._theme_path)
                        finally:
                            temporary.unlink(missing_ok=True)
                except OSError as error:
                    self._notice = f"Não foi possível salvar o tema: {error}"
                else:
                    self._theme = theme
            return self._snapshot_locked()

    def _watch_devices(self, stopped):
        alerted = set()
        check_games_at = 0
        while not stopped.is_set():
            self._scan_devices()
            with self._lock:
                self._drain()
                status = self._status
                key = status.controller_id
                battery_alert = self._devices.get(key, {}).get("battery_alert", False)
                watch_games = any(settings(profile)["game"] for device in self._devices.values()
                                  for profile in device["profiles"].values())
            if status.battery is not None:
                if status.battery > 20 or status.charging:
                    alerted.discard(key)
                elif key and battery_alert and key not in alerted and self._tray is not None:
                    from System import Action

                    def notify():
                        self._tray.BalloonTipTitle = "Bateria baixa"
                        self._tray.BalloonTipText = f"O DualSense está com {status.battery}% de bateria."
                        self._tray.ShowBalloonTip(3500)

                    try:
                        self._window.native.Invoke(Action(notify))
                    except Exception:
                        logging.getLogger(__name__).debug("Aviso de bateria indisponível.", exc_info=True)
                    alerted.add(key)

            if watch_games and monotonic() >= check_games_at:
                try:
                    tasklist = Path(os.environ["SystemRoot"]) / "System32" / "tasklist.exe"
                    processes = subprocess.run([str(tasklist), "/FO", "CSV", "/NH"], capture_output=True,
                                               text=True, errors="replace", timeout=3, check=True,
                                               creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                    games = {row[0].casefold() for row in csv.reader(processes.stdout.splitlines()) if row}
                except (KeyError, OSError, subprocess.SubprocessError):
                    games = set()
                with self._lock:
                    self._games = games
                check_games_at = monotonic() + 5
            stopped.wait(1)

    def _snapshot_locked(self):
        self._drain()
        status = self._status
        title, description = COPY[status.phase]
        devices = sorted(self._devices.items(), key=lambda item: item[1]["name"].casefold())
        name = self._devices.get(status.controller_id, {}).get("name", "")
        selected = self._devices.get(self._selected, {})
        present = [key for key in self._present
                   if status.phase != Phase.LINK_LOST or key != status.controller_id]
        if status.phase in (Phase.READY, Phase.USB_LOST) and status.controller_id and status.controller_id not in present:
            present.append(status.controller_id)
        configurations = {key: settings(value) for key, value in selected.get("profiles", {}).items()}
        return {
            "phase": status.phase.value, "title": title, "detail": status.detail or description,
            "battery": status.battery, "charging": status.charging, "haptics": status.haptics,
            "rumble": status.rumble, "usb_audio": status.usb_audio,
            "position": status.position, "total": status.total, "revision": self._revision,
            "busy": self._worker is not None, "adding": self._adding, "stopping": self._stopping,
            "devices": [{"id": key, "name": device["name"], "active": device["active"]} for key, device in devices],
            "configurations": {key: value["haptics"] for key, value in configurations.items()},
            "device_settings": configurations, "present": present, "controller_id": status.controller_id,
            "input_state": status.input_state, "bridge_device": self._running_device or status.controller_id, "discovery_notice": self._discovery_notice,
            "battery_alert": selected.get("battery_alert", False), "theme": self._theme,
            "suggested_profile": next((name for name, config in configurations.items()
                if name != selected.get("active") and ntpath.basename(config["game"]).casefold() in self._games), None),
            "active_configuration": selected.get("active"),
            "selected": self._selected, "can_save": status.controller_id is not None
                and status.phase in (Phase.READY, Phase.CONFIRMED),
            "active_name": name, "notice": self._notice,
            "installed_version": __version__, "update_available": self._update_available,
            "update_url": release_page(self._update_available),
        }

    def _look_for_update(self):
        version = check_for_update()
        with self._lock:
            self._update_available = version

    def snapshot(self):
        with self._lock:
            return self._snapshot_locked()

    def select_device(self, key):
        with self._lock:
            self._drain()
            if key is None or isinstance(key, str) and key in self._devices:
                self._selected = key
                self._notice = ""
            return self._snapshot_locked()

    def configure(self, device_id, name, intensity=None, create=False, rename=None):
        with self._lock:
            self._drain()
            if device_id != self._selected:
                return self._snapshot_locked()
            try:
                self._devices = save_configuration(self._devices_path, device_id, name, intensity, create=create, rename=rename)
            except (OSError, ValueError) as error:
                self._notice = str(error)
            else:
                self._notice = f"Perfil ativo: {self._devices[device_id]['active']}."
            return self._snapshot_locked()

    def test_effect(self, device_id, effect):
        with self._lock:
            self._drain()
            if (device_id == self._status.controller_id and self._worker is not None and self._status.phase == Phase.READY
                    and effect in ("haptics", "rumble", "identify", "left", "right")):
                self._worker.send(f"test:{effect}")
                self._notice = "Teste enviado ao DualSense."
            return self._snapshot_locked()

    def set_battery_alert(self, device_id, enabled):
        from .profiles import save_battery_alert

        with self._lock:
            if device_id == self._selected and type(enabled) is bool:
                try:
                    self._devices = save_battery_alert(self._devices_path, device_id, enabled)
                except (OSError, ValueError) as error:
                    self._notice = str(error)
            return self._snapshot_locked()

    def connect(self):
        return self._start(adding=False)

    def add_controller(self, target=None):
        return self._start(adding=True, target=target)

    def _start(self, adding, target=None):
        with self._lock:
            self._drain()
            if self._worker is not None or self._close_pending:
                return self._snapshot_locked()
            if not adding and self._devices and self._selected is None:
                self._notice = "Selecione um controle cadastrado antes de conectar."
                return self._snapshot_locked()
            self._notice = ""
            try:
                command = worker_command(self._worker_exe)
                if adding:
                    command.append("--add-controller")
                    if target in self._present:
                        command.extend(("--enroll-target", target))
                    for key in self._devices:
                        command.extend(("--known-controller", key))
                elif self._selected is not None:
                    device = self._devices[self._selected]
                    configuration = device["profiles"][device["active"]]
                    command.extend(("--profile", self._selected))
                    if isinstance(configuration, dict):
                        command.extend(("--device-settings", json.dumps(configuration, ensure_ascii=True)))
                    elif configuration != 100:
                        command.extend(("--haptics-intensity", str(configuration)))
                self._worker = WorkerProcess(command)
            except OSError as error:
                self._update(Status(Phase.ERROR, detail=str(error)))
            else:
                self._adding = adding
                self._running_device = None if adding else self._selected
                self._update(Status(Phase.SEARCHING if adding else
                                    Phase.WAITING_PROFILE if self._selected else Phase.WAITING))
            return self._snapshot_locked()

    def _stop_locked(self):
        if self._worker is not None and not self._stopping:
            self._stopping = True
            detail = "Encerrando a identificação e apagando o LED." if self._adding else ""
            self._update(Status(Phase.STOPPING, detail=detail))
            self._worker.stop()

    def disconnect(self):
        with self._lock:
            self._drain()
            self._stop_locked()
            return self._snapshot_locked()

    def save_device(self, name):
        with self._lock:
            self._drain()
            status = self._status
            if not isinstance(name, str) or status.phase not in (Phase.READY, Phase.CONFIRMED):
                return self._snapshot_locked()
            try:
                self._devices = save_device(self._devices_path, status.controller_id, name)
            except (OSError, ValueError) as error:
                self._notice = str(error)
            else:
                self._selected = status.controller_id
                self._notice = f"Controle salvo: {self._devices[self._selected]['name']}"
                if status.phase == Phase.CONFIRMED:
                    self._update(Status(Phase.STOPPED))
            return self._snapshot_locked()

    def minimize(self):
        self._window.minimize()

    def close(self):
        if self._tray is None:
            self._request_exit()
        else:
            self._window.hide()

    def _request_exit(self):
        with self._lock:
            self._drain()
            if self._close_pending:
                return
            self._close_pending = True
            if self._worker is not None:
                self._stop_locked()
                Thread(target=self._await_cleanup, daemon=True).start()
                return
            self._allow_close = True
        self._window.destroy()

    def _await_cleanup(self):
        while True:
            with self._lock:
                self._drain()
                if self._worker is None:
                    if self._status.phase == Phase.ERROR:
                        self._close_pending = False
                    else:
                        self._allow_close = True
                    break
            sleep(.1)
        if self._allow_close:
            self._window.destroy()
        else:
            self._window.show()


def open_desktop(worker_exe, check_renderer=False):
    import webview

    webview.settings["OPEN_EXTERNAL_LINKS_IN_BROWSER"] = True
    profiles = Path(os.environ["LOCALAPPDATA"]) / "DSNative" / "profiles.json"
    session = DesktopSession(worker_exe, profiles)
    page = Path(__file__).with_name("preview") / "devices.html"
    window = webview.create_window(
        "DSNative", page.resolve().as_uri(), js_api=session, width=1100, height=780,
        frameless=True, resizable=False, easy_drag=False, background_color="#0b111d",
    )
    session._window = window

    def guard_close_without_tray():
        if session._tray is not None or session._allow_close:
            return True
        with session._lock:
            session._drain()
            if session._worker is None:
                return True
        Thread(target=session._request_exit, daemon=True).start()
        return False

    def setup_tray():
        try:
            session._tray = install_tray(window, session)
        except Exception:
            logging.getLogger(__name__).exception("Não foi possível criar o ícone na bandeja.")

    window.events.closing += guard_close_without_tray
    window.events.before_show += setup_tray
    stopped = Event()
    if not check_renderer:
        Thread(target=session._look_for_update, daemon=True).start()
        Thread(target=session._watch_devices, args=(stopped,), daemon=True).start()
    failures = []

    def verify_window():
        try:
            if not window.events.loaded.wait(60):
                raise RuntimeError("A interface HTML não terminou de carregar.")
            deadline = monotonic() + 12
            while monotonic() < deadline:
                if window.evaluate_js("""
                    document.body.hasAttribute('data-app') &&
                    document.querySelector('h1')?.textContent === 'Dispositivos' &&
                    document.querySelectorAll('.window-control').length === 2 &&
                    document.querySelector('#device-grid') !== null &&
                    document.querySelector('#add')?.disabled === false
                """):
                    from System import Action

                    def verify_tray():
                        tray = session._tray
                        if tray is None or not tray.Visible:
                            raise RuntimeError("Ícone da bandeja indisponível.")
                        form = window.native
                        form.Close()
                        if form.Visible or form.IsDisposed:
                            raise RuntimeError("O X não recolheu a janela para a bandeja.")
                        tray.ContextMenuStrip.Items[0].PerformClick()
                        if not form.Visible:
                            raise RuntimeError("O menu da bandeja não reabriu a janela.")
                        tray.ContextMenuStrip.Items[1].PerformClick()
                        if not session._allow_close:
                            raise RuntimeError("O menu Sair não encerrou o DSNative.")

                    window.native.Invoke(Action(verify_tray))
                    return
                sleep(.2)
            raise RuntimeError("A janela não exibiu a Home de dispositivos e o botão de cadastro.")
        except Exception as error:
            failures.append(error)
            logging.getLogger(__name__).error("%s", error)
        finally:
            session._request_exit()

    root = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[1]))
    icon = root / "scripts" / "installer" / "dsnative.ico"
    try:
        webview.start(func=verify_window if check_renderer else None, gui="edgechromium", private_mode=True,
                      icon=str(icon))
    finally:
        stopped.set()
    return int(bool(failures))
