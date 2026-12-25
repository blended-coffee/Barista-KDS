import argparse
import shutil
import sys
from pathlib import Path

import shiboken6
from PySide6.QtCore import QTimer
from PySide6.QtGui import QFont, QFontDatabase, QGuiApplication
from PySide6.QtQml import QQmlApplicationEngine
from PySide6.QtQuickControls2 import QQuickStyle

from .config import Settings, data_dir
from .db import Database
from .ui.backend import Backend

UI = Path(__file__).parent / "ui"


def build(folder: Path, transport=None, secret: str = ""):
    """Create the app, backend and loaded window."""
    app = QGuiApplication.instance() or QGuiApplication(sys.argv[:1])
    if QQuickStyle.name() != "Basic":  # it can only be set before the first window
        QQuickStyle.setStyle("Basic")
    app.setApplicationName("Barista KDS")
    for font in sorted((UI / "fonts").glob("*.ttf")):
        QFontDatabase.addApplicationFont(str(font))
    app.setFont(QFont("Inter"))
    backend = Backend(folder, transport, secret)
    engine = QQmlApplicationEngine()
    engine.rootContext().setContextProperty("backend", backend)
    engine.load(str(UI / "qml" / "Main.qml"))
    if not engine.rootObjects():
        raise SystemExit("The window couldn't be loaded.")
    return app, backend, engine


def close(app, backend, engine) -> None:
    """Take the window down before the backend it is bound to."""
    backend.stop()
    app.processEvents()
    for window in engine.rootObjects():
        shiboken6.delete(window)
    shiboken6.delete(engine)
    backend.db.close()


def prepare_demo(folder: Path, server) -> None:
    """Point the display at the simulated site. Its orders start afresh each time, so old ones are dropped."""
    from .demo.server import PROFILE

    db = Database(folder / "kds.db")
    settings = Settings.load(db)
    settings.site_url, settings.api_key = "https://demo.invalid", "demo"
    settings.pos_profiles = settings.all_profiles = [PROFILE]
    settings.all_groups = list(server.groups)
    settings.hidden_groups = [g for g in settings.hidden_groups if g in server.groups]
    settings.save(db)
    db.set_scope(settings.scope, forget_actions=True)
    db.close()


def run_demo(folder: Path) -> int:
    from .demo.server import DemoServer, DemoShop

    server = DemoServer()
    shop = DemoShop(server)
    shop.open()
    web = server.listen()  # so that the Barista OSD demo shows the same orders
    prepare_demo(folder, server)
    app, backend, engine = build(folder, server.transport(), "demo")
    orders = QTimer(interval=25_000)
    orders.timeout.connect(shop.order)
    orders.start()
    others = QTimer(interval=12_000)
    others.timeout.connect(lambda: shop.other_teams(backend.settings.hidden_groups))
    others.start()
    code = app.exec()
    orders.stop()
    others.stop()
    if web:
        web.shutdown()
        web.server_close()
    close(app, backend, engine)
    return code


def main() -> int:
    parser = argparse.ArgumentParser(prog="barista-kds")
    parser.add_argument("--demo", action="store_true", help="try the display with made-up orders, without a site")
    parser.add_argument("--reset-demo", action="store_true", help="start the demo again with its original setup")
    args = parser.parse_args()
    if args.demo or args.reset_demo:
        folder = data_dir() / "demo"
        if args.reset_demo:
            shutil.rmtree(folder, ignore_errors=True)
        folder.mkdir(exist_ok=True)
        return run_demo(folder)
    app, backend, engine = build(data_dir())
    code = app.exec()
    close(app, backend, engine)
    return code


if __name__ == "__main__":
    sys.exit(main())
