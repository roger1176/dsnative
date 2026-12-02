# -*- mode: python ; coding: utf-8 -*-

from pathlib import Path

scripts = Path(SPECPATH).resolve()
root = scripts.parent
installer = scripts / "installer"
app = Analysis(
    [str(scripts / "windows-setup-entry.py")],
    pathex=[str(root)],
    datas=[
        (str(installer), "scripts/installer"),
        (str(root / "build/windows/installer/DSNative.InstallEngine.exe"), "scripts/installer"),
        *((str(scripts / "installer-concept" / asset), "scripts/installer-concept")
          for asset in ("carousel.js", "controller.png", "concept.css")),
    ],
)
modules = PYZ(app.pure)

setup = EXE(
    modules, app.scripts, app.binaries, app.datas,
    name="DSNative-Setup-Windows-x64", console=False, upx=False,
    icon=str(installer / "dsnative.ico"),
)
