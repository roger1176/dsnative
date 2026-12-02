"""Windows desktop window and its bridge subprocess."""

from dataclasses import dataclass
from pathlib import Path
from queue import Empty, SimpleQueue
import subprocess
import sys
from threading import Thread
import tkinter as tk
from tkinter import ttk

from .session_status import Phase, Status


BG = "#0b121e"
CARD = "#142135"
INK = "#f0f5ff"
MUTED = "#a4b8d2"
BLUE = "#6aaeff"
GREEN = "#70e3a9"
WARN = "#ffc28c"
COPY = {
    Phase.WAITING: ("Aguardando DualSense", "Ligue o controle e conecte-o ao Windows por Bluetooth."),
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


class DesktopWindow:
    def __init__(self, root, worker_exe):
        self.root = root
        self.worker_exe = worker_exe
        self.worker = None
        self.stopping = False
        self.closing = False
        self.failed = False
        root.title("DSNative")
        root.configure(bg=BG)
        root.geometry("780x500")
        root.minsize(650, 455)

        style = ttk.Style(root)
        style.theme_use("clam")
        style.configure("Action.TButton", padding=(19, 9), font=("Segoe UI", 11, "bold"),
                        foreground=BG, background=BLUE, borderwidth=0)
        style.map("Action.TButton", background=[("disabled", "#40506a"), ("active", "#9fc9ff")],
                  foreground=[("disabled", INK)])
        shell = tk.Frame(root, bg=BG, padx=26, pady=23)
        shell.pack(fill="both", expand=True)
        self.label(shell, "DSNative", 24, bold=True).pack(anchor="w")
        self.label(shell, "DualSense sem fio", 11, color=MUTED).pack(anchor="w", pady=(0, 18))

        card = tk.Frame(shell, bg=CARD, padx=19, pady=18, highlightthickness=1,
                        highlightbackground="#2c3e58")
        card.pack(fill="both", expand=True)
        card.columnconfigure(0, weight=1)
        card.rowconfigure(0, weight=1)
        area = tk.Frame(card, bg=CARD)
        area.grid(row=0, column=0, sticky="w")
        self.title = self.label(area, "", 20, bold=True, bg=CARD)
        self.title.pack(anchor="w")
        self.description = self.label(area, "", 11, color=MUTED, bg=CARD, wrap=270)
        self.description.pack(anchor="w", pady=(7, 14))
        self.action = ttk.Button(area, text="Conectar", command=self.toggle, style="Action.TButton")
        self.action.pack(anchor="w")

        image_path = Path(__file__).with_name("preview") / "dualsense.png"
        try:
            self.art = tk.PhotoImage(file=str(image_path)).subsample(6, 6)
        except tk.TclError:
            self.art = None
        if self.art is not None:
            tk.Label(card, image=self.art, bg=CARD, borderwidth=0).grid(row=0, column=1, padx=(8, 0))

        metrics = tk.Frame(shell, bg=BG)
        metrics.pack(fill="x", pady=(14, 0))
        for column in range(3):
            metrics.columnconfigure(column, weight=1, uniform="metric")
        self.battery = self.metric(metrics, 0, "Bateria")
        self.usb = self.metric(metrics, 1, "USB virtual")
        self.haptics = self.metric(metrics, 2, "Háptica nativa")
        self.label(shell, "Os efeitos hápticos nativos dependem do jogo.", 10, color=MUTED).pack(
            anchor="w", pady=(9, 0))
        self.update_status(Status(Phase.STOPPED))
        self.action.focus_set()
        root.protocol("WM_DELETE_WINDOW", self.close)
        root.after(80, self.poll)

    @staticmethod
    def label(parent, text, size, *, color=INK, bold=False, bg=BG, wrap=0):
        return tk.Label(parent, text=text, font=("Segoe UI", size, "bold" if bold else "normal"),
                        bg=bg, fg=color, anchor="w", justify="left", wraplength=wrap)

    def metric(self, parent, column, text):
        box = tk.Frame(parent, bg=CARD, padx=13, pady=9)
        box.grid(row=0, column=column, sticky="nsew", padx=(0, 8 if column < 2 else 0))
        self.label(box, text, 10, color=MUTED, bg=CARD).pack(anchor="w")
        value = self.label(box, "", 15, bold=True, bg=CARD)
        value.pack(anchor="w")
        return value

    def update_status(self, status):
        title, description = COPY[status.phase]
        accent = GREEN if status.phase == Phase.READY else WARN if status.phase == Phase.ERROR else INK
        self.title.configure(text=title, fg=accent)
        self.description.configure(text=status.detail or description)
        charge = " · carregando" if status.charging else ""
        self.battery.configure(text="—" if status.battery is None else f"{status.battery}%{charge}")
        self.usb.configure(text="Ativo" if status.phase == Phase.READY
                           else "Em espera" if status.phase == Phase.LINK_LOST else "Inativo")
        haptics = "—"
        if status.phase == Phase.READY:
            packets = f"{status.haptics:,}".replace(",", ".")
            haptics = f"{packets} pacotes" if status.haptics else "Aguardando sinal"
        self.haptics.configure(text=haptics)

    def toggle(self):
        if self.worker is not None:
            self.stop()
            return
        self.failed = False
        try:
            self.worker = WorkerProcess(worker_command(self.worker_exe))
        except OSError as error:
            self.update_status(Status(Phase.ERROR, detail=str(error)))
            return
        self.action.configure(text="Desconectar")
        self.update_status(Status(Phase.WAITING))

    def stop(self):
        if not self.stopping:
            self.stopping = True
            self.action.state(["disabled"])
            self.update_status(Status(Phase.STOPPING))
            self.worker.stop()

    def close(self):
        if self.worker is None:
            self.root.destroy()
            return
        self.closing = True
        self.stop()

    def poll(self):
        if self.worker is not None:
            while True:
                try:
                    event = self.worker.events.get_nowait()
                except Empty:
                    break
                if isinstance(event, Exited):
                    self.worker = None
                    self.stopping = False
                    self.action.configure(text="Conectar")
                    self.action.state(["!disabled"])
                    if event.code and not self.failed:
                        self.failed = True
                        self.update_status(Status(Phase.ERROR, detail="A ponte encerrou inesperadamente."))
                    elif not self.failed:
                        self.update_status(Status(Phase.STOPPED))
                    if self.closing and not self.failed:
                        self.root.destroy()
                        return
                    self.closing = False
                    break
                if event.phase == Phase.ERROR:
                    self.failed = True
                if not self.stopping or event.phase == Phase.ERROR:
                    self.update_status(event)
        self.root.after(80, self.poll)


def open_desktop(worker_exe):
    root = tk.Tk()
    DesktopWindow(root, worker_exe)
    root.mainloop()
    return 0
