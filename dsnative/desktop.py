"""Windows desktop window and its bridge subprocess."""

import ctypes
from dataclasses import dataclass
import math
import os
from pathlib import Path
from queue import Empty, SimpleQueue
import subprocess
import sys
from threading import Thread
from time import monotonic
import tkinter as tk
from tkinter import ttk

from .profiles import load_profiles, save_profile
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


def animations_enabled():
    if sys.platform != "win32":
        return False
    setting = ctypes.c_int()
    return bool(ctypes.windll.user32.SystemParametersInfoW(0x1042, 0, ctypes.byref(setting), 0) and setting.value)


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
    def __init__(self, root, worker_exe, profiles_path=None):
        self.root = root
        self.worker_exe = worker_exe
        self.profiles_path = profiles_path or Path(os.environ["LOCALAPPDATA"]) / "DSNative" / "profiles.json"
        self.profiles = {}
        self.controller_id = None
        self.worker = None
        self.stopping = False
        self.closing = False
        self.failed = False
        self.adding = False
        self.phase = Phase.STOPPED
        self.phase_started = monotonic()
        self.motion = animations_enabled()
        root.title("DSNative")
        root.configure(bg=BG)
        root.geometry("780x580")
        root.minsize(650, 535)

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
        self.step = self.label(area, "", 10, color=BLUE, bg=CARD)
        self.step.pack(anchor="w", pady=(6, 0))

        image_path = Path(__file__).with_name("preview") / "dualsense.png"
        try:
            self.art = tk.PhotoImage(file=str(image_path)).subsample(6, 6)
        except tk.TclError:
            self.art = None
        if self.art is not None:
            width = self.art.width() + 18
            height = self.art.height() + 24
            self.visual = tk.Canvas(card, width=width, height=height, bg=CARD, highlightthickness=0)
            self.visual.grid(row=0, column=1, padx=(8, 0))
            self.visual.create_image(width / 2, self.art.height() / 2 + 1, image=self.art)
            self.dots = [
                self.visual.create_oval(width / 2 + x - 3, height - 17, width / 2 + x + 3, height - 11,
                                        outline="", state="hidden")
                for x in (-11, 0, 11)
            ]

        metrics = tk.Frame(shell, bg=BG)
        metrics.pack(fill="x", pady=(14, 0))
        for column in range(3):
            metrics.columnconfigure(column, weight=1, uniform="metric")
        self.battery = self.metric(metrics, 0, "Bateria")
        self.usb = self.metric(metrics, 1, "USB virtual")
        self.haptics = self.metric(metrics, 2, "Háptica nativa")
        self.label(shell, "Os efeitos hápticos nativos dependem do jogo.", 10, color=MUTED).pack(
            anchor="w", pady=(9, 0))

        profiles = tk.Frame(shell, bg=BG)
        profiles.pack(fill="x", pady=(12, 0))
        self.label(profiles, "Perfil do controle", 10, color=MUTED).grid(row=0, column=0, sticky="w")
        self.profile_choice = ttk.Combobox(profiles, state="readonly", width=26)
        self.profile_choice.grid(row=1, column=0, sticky="ew", padx=(0, 8))
        self.label(profiles, "Nome do controle conectado", 10, color=MUTED).grid(row=0, column=1, sticky="w")
        self.profile_name = ttk.Entry(profiles, state="disabled", width=23)
        self.profile_name.grid(row=1, column=1, sticky="ew", padx=(0, 8))
        self.save_button = ttk.Button(profiles, text="Salvar perfil", command=self.save_active_profile, state="disabled")
        self.save_button.grid(row=1, column=2, sticky="w")
        self.add_button = ttk.Button(profiles, text="Adicionar controle", command=lambda: self.start(adding=True))
        self.add_button.grid(row=1, column=3, sticky="w", padx=(8, 0))
        self.profile_status = self.label(profiles, "", 10, color=MUTED, wrap=570)
        self.profile_status.grid(row=2, column=0, columnspan=4, sticky="w", pady=(5, 0))
        try:
            self.profiles = load_profiles(self.profiles_path)
        except (OSError, ValueError) as error:
            self.profile_status.configure(text=str(error))
        self.load_profile_options()
        self.update_status(Status(Phase.STOPPED))
        self.action.focus_set()
        root.protocol("WM_DELETE_WINDOW", self.close)
        root.after(80, self.poll)
        if self.art is not None:
            self.animate()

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
        if status.phase != self.phase or status.phase == Phase.BLINKING:
            self.phase = status.phase
            self.phase_started = monotonic()
        title, description = COPY[status.phase]
        accent = GREEN if status.phase in (Phase.READY, Phase.CONFIRMED) else WARN if status.phase == Phase.ERROR else INK
        self.title.configure(text=title, fg=accent)
        self.description.configure(text=status.detail or description)
        step = {
            Phase.SEARCHING: "Procurar",
            Phase.BLINKING: f"Identificar · controle {status.position} de {status.total}",
            Phase.CONFIRMED: "Salvar perfil",
        }.get(status.phase, "")
        self.step.configure(text=step)
        charge = " · carregando" if status.charging else ""
        self.battery.configure(text="—" if status.battery is None else f"{status.battery}%{charge}")
        self.usb.configure(text="Ativo" if status.phase == Phase.READY
                           else "Em espera" if status.phase == Phase.LINK_LOST else "Inativo")
        haptics = "—"
        if status.phase == Phase.READY:
            packets = f"{status.haptics:,}".replace(",", ".")
            haptics = f"{packets} pacotes" if status.haptics else "Aguardando sinal"
        self.haptics.configure(text=haptics)
        identity = status.controller_id if status.phase in (Phase.READY, Phase.CONFIRMED) else None
        if identity != self.controller_id:
            self.controller_id = identity
            self.profile_name.state(["!disabled"])
            self.profile_name.delete(0, tk.END)
            if identity is None:
                self.profile_name.state(["disabled"])
                self.save_button.state(["disabled"])
            else:
                self.profile_name.insert(0, self.profiles.get(identity, ""))
                self.save_button.state(["!disabled"])
                if status.phase == Phase.CONFIRMED:
                    self.profile_name.focus_set()

    def animate(self):
        colors = (BLUE, BLUE, BLUE)
        phase = self.phase
        elapsed = monotonic() - self.phase_started
        if phase == Phase.CONFIRMED:
            colors = (GREEN, GREEN, GREEN)
        elif self.motion and phase in (Phase.SEARCHING, Phase.BLINKING):
            cycle = .65 if phase == Phase.BLINKING else .9
            colors = []
            for index in range(3):
                intensity = (1 + math.cos(math.pi * elapsed / cycle - index * .25)) / 2
                colors.append(f"#{int(37 + 80 * intensity):02x}{int(59 + 126 * intensity):02x}{int(92 + 163 * intensity):02x}")
        visible = phase in (Phase.SEARCHING, Phase.BLINKING, Phase.CONFIRMED)
        for dot, color in zip(self.dots, colors):
            self.visual.itemconfigure(dot, fill=color, state="normal" if visible else "hidden")
        self.root.after(80, self.animate)

    def load_profile_options(self, selected=None):
        self.profile_ids = [None, *sorted(self.profiles, key=lambda key: self.profiles[key].casefold())]
        self.profile_choice.configure(values=("Escolher ao conectar", *(self.profiles[key] for key in self.profile_ids[1:])))
        self.profile_choice.current(self.profile_ids.index(selected))

    def save_active_profile(self):
        try:
            self.profiles = save_profile(self.profiles_path, self.controller_id, self.profile_name.get())
        except (OSError, ValueError) as error:
            self.profile_status.configure(text=str(error))
            return
        name = self.profiles[self.controller_id]
        self.profile_name.delete(0, tk.END)
        self.profile_name.insert(0, name)
        self.load_profile_options(self.controller_id)
        self.profile_status.configure(text=f"Perfil salvo: {name}")
        if self.phase == Phase.CONFIRMED:
            self.update_status(Status(Phase.STOPPED))

    def toggle(self):
        if self.worker is not None:
            self.stop()
            return
        self.start()

    def start(self, adding=False):
        if self.worker is not None:
            return
        self.failed = False
        index = self.profile_choice.current()
        profile = self.profile_ids[index] if index >= 0 else None
        try:
            command = worker_command(self.worker_exe)
            if adding:
                command.append("--add-controller")
                for known in self.profiles:
                    command.extend(["--known-controller", known])
            elif profile is not None:
                command.extend(["--profile", profile])
            self.worker = WorkerProcess(command)
        except OSError as error:
            self.update_status(Status(Phase.ERROR, detail=str(error)))
            return
        self.action.configure(text="Cancelar")
        self.adding = adding
        self.add_button.state(["disabled"])
        self.profile_choice.configure(state="disabled")
        initial = Phase.SEARCHING if adding else Phase.WAITING_PROFILE if profile else Phase.WAITING
        self.update_status(Status(initial))

    def stop(self):
        if not self.stopping:
            self.stopping = True
            self.action.state(["disabled"])
            detail = "Encerrando a identificação e apagando o LED." if self.adding else ""
            self.update_status(Status(Phase.STOPPING, detail=detail))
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
                    self.add_button.state(["!disabled"])
                    self.profile_choice.configure(state="readonly")
                    if event.code and not self.failed:
                        self.failed = True
                        self.update_status(Status(Phase.ERROR, detail="A ponte encerrou inesperadamente."))
                    elif not self.failed and self.phase != Phase.CONFIRMED:
                        self.update_status(Status(Phase.STOPPED))
                    self.adding = False
                    if self.closing and not self.failed:
                        self.root.destroy()
                        return
                    self.closing = False
                    break
                if event.phase == Phase.ERROR:
                    self.failed = True
                if self.adding and event.phase == Phase.STOPPED:
                    continue
                if not self.stopping or event.phase == Phase.ERROR:
                    self.update_status(event)
                    if event.phase == Phase.READY:
                        self.action.configure(text="Desconectar")
        self.root.after(80, self.poll)


def open_desktop(worker_exe):
    root = tk.Tk()
    DesktopWindow(root, worker_exe)
    root.mainloop()
    return 0
