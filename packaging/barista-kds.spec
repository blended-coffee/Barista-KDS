# Build on the system you are building for:  pyinstaller packaging/barista-kds.spec
# The result is the folder dist/BaristaKDS.
import sys
from pathlib import Path

from PyInstaller.utils.hooks import collect_submodules

root = Path(SPECPATH).parent
package = root / "src" / "barista_kds"

a = Analysis(
    [str(root / "packaging" / "start.py")],
    pathex=[str(root / "src")],
    datas=[
        (str(package / "ui" / "qml"), "barista_kds/ui/qml"),
        (str(package / "ui" / "fonts"), "barista_kds/ui/fonts"),
        (str(package / "ui" / "new.wav"), "barista_kds/ui"),
    ],
    # keyring picks the system's password store while running.
    hiddenimports=collect_submodules("keyring.backends"),
    excludes=["tkinter", "PySide6.QtWebEngineCore", "PySide6.QtWebEngineQuick", "PySide6.Qt3DCore", "PySide6.QtCharts"],
)
exe = EXE(
    PYZ(a.pure), a.scripts, exclude_binaries=True, name="BaristaKDS",
    console=False,  # on Windows, no black window behind the app
)
app = COLLECT(exe, a.binaries, a.datas, name="BaristaKDS")
if sys.platform == "darwin":
    BUNDLE(app, name="BaristaKDS.app", bundle_identifier="org.baristakds.app")
