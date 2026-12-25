"""Render the demo to PNG files: python tests/screenshots.py OUTPUT_FOLDER"""

import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1] / "src"))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from waiting import wait  # noqa: E402

from barista_kds.app import build, close, prepare_demo  # noqa: E402
from barista_kds.demo.server import DemoServer, DemoShop  # noqa: E402

out = Path(sys.argv[1])
out.mkdir(parents=True, exist_ok=True)
with tempfile.TemporaryDirectory() as tmp:
    folder = Path(tmp)
    server = DemoServer()
    shop = DemoShop(server)
    shop.random.seed(4)
    shop.open()
    prepare_demo(folder, server)
    app, backend, engine = build(folder, server.transport(), "demo")
    backend.settings.sound = False
    window = engine.rootObjects()[0]
    if backend.dark:
        backend.toggleDark()

    def both(name):
        for size in ((1920, 1080), (1280, 720)):
            window.resize(*size)
            for mode in ("light", "dark"):
                wait(150)
                window.grabWindow().save(str(out / f"{name}-{size[1]}-{mode}.png"))
                backend.toggleDark()

    wait(300)
    both("board")
    for _ in range(9):
        shop.order()
    server.send([(f"Dish {n}", "Food", n) for n in range(1, 15)], table="P9", server="Ben", ago=900)
    backend.retry()
    wait(300)
    both("busy")
    backend.showGroup("Food", False)
    backend.setDisplayName("Bar")
    backend.done("KT-0001")
    server.apply_actions([{"id": "x", "ticket_id": "KT-0002", "line_ids": ["1", "2"], "state": "ready"}])
    wait(300)
    backend.retry()
    wait(300)
    both("bar")
    backend.key(0, "board")
    backend.key(0, "board")
    window.setProperty("screen", "recall")
    both("recall")
    window.setProperty("screen", "serving")
    both("serving")
    window.setProperty("screen", "setup")
    both("setup")
    window.setProperty("screen", "board")
    server.online = False
    backend.retry()
    wait(300)
    both("offline")
    close(app, backend, engine)
