# -*- mode: python ; coding: utf-8 -*-

from pathlib import Path

scripts = Path(SPECPATH).resolve()
root = scripts.parent
app = Analysis(
    [str(scripts / "windows-pack-entry.py")],
    pathex=[str(root)],
    datas=[
        (str(root / "dsnative/preview"), "dsnative/preview"),
        (str(scripts / "Inspect-DualSenseAudio.ps1"), "scripts"),
        (str(scripts / "installer" / "dsnative.ico"), "scripts/installer"),
    ],
)
modules = PYZ(app.pure)

desktop = EXE(
    modules, app.scripts, exclude_binaries=True,
    name="DSNative", console=False, upx=False, icon=str(scripts / "installer" / "dsnative.ico"),
)
bridge = EXE(
    modules, app.scripts, exclude_binaries=True,
    name="DSNativeBridge", console=True, upx=False,
)
package = COLLECT(
    desktop, bridge, app.binaries, app.datas, name="DSNative", upx=False,
)
