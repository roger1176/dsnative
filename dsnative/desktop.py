"""Windows desktop window and its bridge subprocess."""

from dataclasses import dataclass
import logging
import os
from pathlib import Path
from queue import Empty, SimpleQueue
import subprocess
import sys
from threading import Lock, Thread
from time import monotonic, sleep

from . import __version__
from .profiles import load_profiles, save_profile
from .session_status import Phase, Status
from .updates import check_for_update, release_page


COPY = {
    Phase.WAITING: ("Aguardando DualSense", "Ligue o controle e conecte-o ao Windows por Bluetooth."),
    Phase.SELECTING: ("Escolha o controle", "Aperte X no DualSense que você quer usar. Os outros continuam conectados ao Windows."),
    Phase.WAITING_PROFILE: ("Aguardando o controle salvo", "Ligue o DualSense deste perfil ou cancele para escolher outro."),
    Phase.SEARCHING: ("Procurando controles", "Ligue um DualSense e conecte-o por Bluetooth no Windows."),
    Phase.BLINKING: ("Aperte X no controle", "Aperte X no DualSense com o LED branco piscando abaixo do touchpad."),
    Phase.CONFIRMED: ("Controle confirmado", "Dê um nome ao DualSense e clique em Salvar perfil."),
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
        try:
            if not self.process.stdin.closed:
                self.process.stdin.write("stop\n")
                self.process.stdin.flush()
        except (OSError, ValueError):
            pass


class DesktopSession:
    """Owns the worker and profiles independently of the window renderer."""

    def __init__(self, worker_exe, profiles_path):
        self._worker_exe = worker_exe
        self._window = None
        self._profiles_path = profiles_path
        self._lock = Lock()
        self._worker = None
        self._adding = False
        self._stopping = False
        self._close_pending = False
        self._selected = None
        self._notice = ""
        self._update_available = None
        self._profiles = {}
        self._status = Status(Phase.STOPPED)
        self._revision = 0
        try:
            self._profiles = load_profiles(profiles_path)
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
                self._adding = False
                self._stopping = False
                if self._status.phase == Phase.ERROR:
                    continue
                if event.code:
                    self._update(Status(Phase.ERROR, detail="A ponte encerrou inesperadamente."))
                elif self._status.phase != Phase.CONFIRMED:
                    self._update(Status(Phase.STOPPED))
            elif event.phase == Phase.ERROR or (
                not self._stopping and not (self._adding and event.phase == Phase.STOPPED)
            ):
                self._update(event)

    def _snapshot_locked(self):
        self._drain()
        status = self._status
        title, description = COPY[status.phase]
        profiles = sorted(self._profiles.items(), key=lambda item: item[1].casefold())
        name = self._profiles.get(status.controller_id, "")
        return {
            "phase": status.phase.value, "title": title, "detail": status.detail or description,
            "battery": status.battery, "charging": status.charging, "haptics": status.haptics,
            "rumble": status.rumble, "usb_audio": status.usb_audio,
            "position": status.position, "total": status.total, "revision": self._revision,
            "busy": self._worker is not None, "adding": self._adding, "stopping": self._stopping,
            "profiles": [{"id": key, "name": value} for key, value in profiles],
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

    def select_profile(self, key):
        with self._lock:
            self._drain()
            if self._worker is None and (key is None or isinstance(key, str) and key in self._profiles):
                self._selected = key
            return self._snapshot_locked()

    def connect(self):
        return self._start(adding=False)

    def add_controller(self):
        return self._start(adding=True)

    def _start(self, adding):
        with self._lock:
            self._drain()
            if self._worker is not None or self._close_pending:
                return self._snapshot_locked()
            self._notice = ""
            try:
                command = worker_command(self._worker_exe)
                if adding:
                    command.append("--add-controller")
                    for key in self._profiles:
                        command.extend(("--known-controller", key))
                elif self._selected is not None:
                    command.extend(("--profile", self._selected))
                self._worker = WorkerProcess(command)
            except OSError as error:
                self._update(Status(Phase.ERROR, detail=str(error)))
            else:
                self._adding = adding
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

    def save(self, name):
        with self._lock:
            self._drain()
            status = self._status
            if not isinstance(name, str) or status.phase not in (Phase.READY, Phase.CONFIRMED):
                return self._snapshot_locked()
            try:
                self._profiles = save_profile(self._profiles_path, status.controller_id, name)
            except (OSError, ValueError) as error:
                self._notice = str(error)
            else:
                self._selected = status.controller_id
                self._notice = f"Perfil salvo: {self._profiles[self._selected]}"
                if status.phase == Phase.CONFIRMED:
                    self._update(Status(Phase.STOPPED))
            return self._snapshot_locked()

    def minimize(self):
        self._window.minimize()

    def close(self):
        self._window.destroy()

    def _close(self, window):
        with self._lock:
            self._drain()
            if self._worker is None:
                return True
            if not self._close_pending:
                self._close_pending = True
                self._stop_locked()
                Thread(target=self._await_cleanup, args=(window,), daemon=True).start()
            return False

    def _await_cleanup(self, window):
        while True:
            with self._lock:
                self._drain()
                if self._worker is None:
                    self._close_pending = False
                    failed = self._status.phase == Phase.ERROR
                    break
            sleep(.1)
        if not failed:
            window.destroy()


def open_desktop(worker_exe, check_renderer=False):
    import webview

    webview.settings["OPEN_EXTERNAL_LINKS_IN_BROWSER"] = True
    profiles = Path(os.environ["LOCALAPPDATA"]) / "DSNative" / "profiles.json"
    session = DesktopSession(worker_exe, profiles)
    page = Path(__file__).with_name("preview") / "app.html"
    window = webview.create_window(
        "DSNative", page.resolve().as_uri(), js_api=session, width=1100, height=780,
        frameless=True, resizable=False, easy_drag=False, background_color="#0b111d",
    )
    session._window = window
    window.events.closing += lambda: session._close(window)
    if not check_renderer:
        Thread(target=session._look_for_update, daemon=True).start()
    failures = []

    def verify_window():
        try:
            if not window.events.loaded.wait(20):
                raise RuntimeError("A interface HTML não terminou de carregar.")
            deadline = monotonic() + 12
            while monotonic() < deadline:
                if window.evaluate_js("""
                    document.body.hasAttribute('data-app') &&
                    document.querySelector('h1')?.textContent === 'Visão geral' &&
                    document.querySelectorAll('.window-control').length === 2 &&
                    document.querySelector('[data-chart="haptics"]') !== null &&
                    document.querySelector('#light-label')?.textContent === 'Desconectado'
                """):
                    return
                sleep(.2)
            raise RuntimeError("A janela não exibiu o painel, o gráfico e o estado real da ponte.")
        except Exception as error:
            failures.append(error)
            logging.getLogger(__name__).error("%s", error)
        finally:
            window.destroy()

    webview.start(func=verify_window if check_renderer else None, gui="edgechromium", private_mode=True)
    return int(bool(failures))
