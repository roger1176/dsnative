"""DSNative's Windows setup window and packaged installation engine."""

import os
from pathlib import Path
import subprocess
import sys
from threading import Lock, Thread
from time import monotonic, sleep

from dsnative import __version__


class SetupSession:
    def __init__(self, engine, local_app_data):
        self._engine = engine
        self._destination = local_app_data / "Programs" / "DSNative"
        self._log = local_app_data / "DSNative" / "setup.log"
        self._lock = Lock()
        self._window = None
        self._phase = "ready"
        self._error = ""

    def _status(self):
        return {"phase": self._phase, "destination": str(self._destination),
                "version": __version__, "error": self._error}

    def snapshot(self):
        with self._lock:
            return self._status()

    def install(self):
        with self._lock:
            if self._phase in ("ready", "error"):
                self._phase = "installing"
                self._error = ""
                Thread(target=self._run, daemon=True).start()
            return self._status()

    def _run(self):
        try:
            self._log.parent.mkdir(parents=True, exist_ok=True)
            exit_code = subprocess.run([
                str(self._engine), "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART",
                "/RESTARTEXITCODE=3010", "/LANG=ptbr", f"/DIR={self._destination}", f"/LOG={self._log}",
            ], check=False).returncode
            if exit_code not in (0, 3010):
                if self._show_driver_timeout():
                    return
                raise OSError(f"Instalação interrompida. Código {exit_code}.")
            if not (self._destination / "DSNative.exe").is_file():
                raise OSError("O executável do DSNative não foi encontrado.")
        except OSError as error:
            with self._lock:
                self._phase = "error"
                self._error = f"{error} Consulte {self._log}."
        else:
            with self._lock:
                self._phase = "restart" if exit_code == 3010 else "installed"

    def _show_driver_timeout(self):
        try:
            log = self._log.read_text(encoding="utf-8", errors="replace")
        except OSError:
            return False
        for driver in ("usbip-win2", "HidHide"):
            if any(line.endswith(f"Driver timeout: {driver}") for line in log.splitlines()):
                with self._lock:
                    self._phase = "driver_timeout"
                    self._error = f"O instalador de {driver} excedeu o tempo de espera. Consulte {self._log}."
                return True
        return False

    def _can_close(self):
        with self._lock:
            return self._phase != "installing"

    def close(self):
        if self._can_close():
            self._window.destroy()

    def minimize(self):
        self._window.minimize()

    def launch(self):
        with self._lock:
            if self._phase != "installed":
                return self._status()
            try:
                subprocess.Popen(
                    [str(self._destination / "DSNative.exe")], cwd=self._destination,
                    env={**os.environ, "PYINSTALLER_RESET_ENVIRONMENT": "1"},
                )
            except OSError:
                self._error = "Abra o DSNative pelo menu Iniciar."
                return self._status()
        self.close()
        return self.snapshot()


def open_setup(root, engine, check_renderer=False):
    import webview

    session = SetupSession(engine, Path(os.environ["LOCALAPPDATA"]))
    page = root / "scripts" / "installer" / "index.html"
    window = webview.create_window(
        "Instalar DSNative", page.resolve().as_uri(), js_api=session, width=920,
        height=600, resizable=False, frameless=True, easy_drag=False, background_color="#0b111d",
    )
    session._window = window
    window.events.closing += session._can_close

    verified = []

    def verify():
        try:
            if not window.events.loaded.wait(20):
                return
            deadline = monotonic() + 12
            while monotonic() < deadline:
                if window.evaluate_js("""
                    document.querySelector('#setup-title')?.textContent === 'Instalar DSNative' &&
                    document.querySelectorAll('.window-control').length === 2 &&
                    document.querySelector('#primary')?.disabled === false &&
                    document.querySelector('#version')?.textContent.startsWith('v') &&
                    document.querySelector('.pad')?.naturalWidth === 516 &&
                    document.querySelectorAll('.slide').length === 4 &&
                    (document.querySelector('[aria-controls=haptics]').click(),
                     document.querySelector('#haptics').hidden === false)
                """):
                    verified.append(True)
                    break
                sleep(.2)
        finally:
            window.destroy()

    webview.start(func=verify if check_renderer else None, gui="edgechromium", private_mode=True)
    return int(check_renderer and not verified)


def main(args):
    if getattr(sys, "frozen", False):
        root = Path(sys._MEIPASS)
        engine = root / "scripts" / "installer" / "DSNative.InstallEngine.exe"
    else:
        root = Path(__file__).resolve().parents[1]
        engine = root / "build" / "windows" / "installer" / "DSNative.InstallEngine.exe"

    if any(arg.casefold() in ("/silent", "/verysilent") for arg in args):
        return subprocess.run([str(engine), *args], check=False).returncode
    return open_setup(root, engine, check_renderer=args == ["--check-renderer"])


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
