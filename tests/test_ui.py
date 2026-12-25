"""Drives the real window with an offscreen display."""

import os
from contextlib import contextmanager

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import QEvent, QObject, QPoint, Qt, qInstallMessageHandler
from PySide6.QtGui import QKeyEvent
from PySide6.QtTest import QTest

from barista_kds import config
from barista_kds.app import build, close, prepare_demo
from barista_kds.demo.server import DemoServer
from barista_kds.ui import backend as backend_module
from waiting import until, wait


@contextmanager
def running(folder, server, prepared=True, secret="demo"):
    warnings, messages = [], []
    qInstallMessageHandler(lambda kind, ctx, text: warnings.append(text) if ".qml" in text else None)
    if prepared:
        prepare_demo(folder, server)
    app, backend, engine = build(folder, server.transport(), secret)
    backend.settings.sound = False
    backend.message.connect(lambda kind, text: messages.append((kind, text)))
    window = engine.rootObjects()[0]
    window.requestActivate()
    if prepared:
        until(lambda: backend.status["state"] == "online")
    try:
        yield backend, window, messages
    finally:
        close(app, backend, engine)
        qInstallMessageHandler(None)
    assert warnings == []


@pytest.fixture
def server():
    s = DemoServer()
    s.groups = ["Drinks", "Food", "Pastries"]
    for n in range(1, 4):
        s.send([("Latte", "Drinks", n), ("Carbonara", "Food", 1)], table=f"T{n}", ago=100 - n)
    return s


@pytest.fixture
def ui(tmp_path, server):
    with running(tmp_path, server) as parts:
        yield parts


def visible(item, name):
    if item.objectName() == name and item.isVisible():
        yield item
    for child in item.childItems():
        yield from visible(child, name)


def items(window, name):
    return list(visible(window.contentItem(), name))


def click(window, item):
    at = item.mapToScene(QPoint(int(item.width() / 2), int(item.height() / 2)))
    QTest.mouseClick(window, Qt.LeftButton, Qt.NoModifier, at.toPoint())


def titles(backend):
    return [r["title"] for r in backend.board.rows]


def states(server, ticket):
    return [x["state"] for x in server.tickets[ticket]["lines"]]


def test_tick_then_done(ui, server):
    backend, window, _ = ui
    wait(500)
    card = items(window, "card")[0]
    QTest.mouseClick(window, Qt.LeftButton, Qt.NoModifier, card.mapToScene(QPoint(100, 100)).toPoint())
    until(lambda: states(server, "KT-0001") == ["ready", "new"])
    click(window, items(window, "done")[0])
    assert titles(backend) == ["Table T2", "Table T3"]  # at once, before the site answers
    until(lambda: states(server, "KT-0001") == ["completed"] * 2)


def test_double_tap_completes_one_ticket(ui, server):
    backend, window, _ = ui
    wait(500)
    at = items(window, "done")[0]
    click(window, at)
    wait(60)
    click(window, items(window, "done")[0])
    wait(100)
    assert titles(backend) == ["Table T2", "Table T3"]
    wait(500)
    click(window, items(window, "done")[0])
    assert titles(backend) == ["Table T3"]


@pytest.mark.parametrize("modifier", [Qt.NoModifier, Qt.KeypadModifier])
def test_number_keys(ui, server, modifier):
    backend, window, _ = ui
    QTest.keyClick(window, Qt.Key_2, modifier)
    assert titles(backend) == ["Table T1", "Table T3"]
    QTest.keyClick(window, Qt.Key_9, modifier)  # no such ticket
    assert len(titles(backend)) == 2


def test_held_key_completes_one_ticket(ui):
    backend, window, _ = ui
    QTest.keyPress(window, Qt.Key_1)
    app = backend_module.QGuiApplication.instance()
    for _ in range(3):
        app.sendEvent(window, QKeyEvent(QEvent.KeyPress, Qt.Key_1, Qt.NoModifier, "1", True))
    QTest.keyRelease(window, Qt.Key_1)
    assert titles(backend) == ["Table T2", "Table T3"]


def test_recall(ui, server):
    backend, window, _ = ui
    QTest.keyClick(window, Qt.Key_1)
    QTest.keyClick(window, Qt.Key_R)
    assert window.property("screen") == "recall"
    wait(50)
    assert len(items(window, "card")) == 1
    QTest.keyClick(window, Qt.Key_1)
    assert titles(backend) == ["Table T1", "Table T2", "Table T3"]
    QTest.keyClick(window, Qt.Key_R)
    assert window.property("screen") == "board"
    until(lambda: states(server, "KT-0001") == ["new"] * 2)


def test_pages(ui, server):
    backend, window, _ = ui
    window.resize(1280, 720)
    for n in range(4, 10):
        server.send([("Latte", "Drinks", 1)], table=f"T{n}")
    backend.retry()
    until(lambda: backend.waiting == 9)
    assert backend.pages == 3 and len(titles(backend)) == 4
    QTest.keyClick(window, Qt.Key_PageDown)
    QTest.keyClick(window, Qt.Key_1)
    assert "Table T5" not in titles(backend) and backend.waiting == 8
    QTest.keyClick(window, Qt.Key_PageDown)
    QTest.keyClick(window, Qt.Key_PageDown)
    assert backend.page == backend.pages - 1 == 1


def test_long_ticket_says_what_is_hidden(ui, server):
    backend, window, _ = ui
    server.send([(f"Dish {n}", "Food", 1) for n in range(30)], table="T9", ago=999)
    backend.retry()
    until(lambda: backend.waiting == 4)
    wait(50)
    assert len(items(window, "below")) == 1 and items(window, "below")[0].property("below") > 5


def test_sound_only_for_news(ui, server):
    backend, window, _ = ui
    heard = []
    backend.alerted.connect(lambda: heard.append(1))
    QTest.keyClick(window, Qt.Key_1)
    until(lambda: states(server, "KT-0001") == ["completed"] * 2)
    backend.recallTicket("KT-0001")
    until(lambda: states(server, "KT-0001") == ["new"] * 2)
    wait(50)
    assert heard == []
    server.send([("Latte", "Drinks", 1)], table="T8")
    backend.retry()
    until(lambda: heard == [1])
    server.void("KT-0002", "1")
    backend.retry()
    until(lambda: heard == [1, 1])


def test_offline_and_back(ui, server):
    backend, window, _ = ui
    server.online = False
    backend.retry()
    until(lambda: backend.status["state"] == "offline")
    assert items(window, "banner")
    assert items(window, "bannerText")[0].property("text").startswith("Offline since ")
    QTest.keyClick(window, Qt.Key_1)
    assert titles(backend) == ["Table T2", "Table T3"]
    server.online = True
    backend.retry()
    until(lambda: states(server, "KT-0001") == ["completed"] * 2)
    until(lambda: not items(window, "banner"))


def test_restart_offline_still_shows_tickets(tmp_path, server):
    with running(tmp_path, server) as (backend, _, _):
        backend.done("KT-0001")
    server.online = False
    with running(tmp_path, server, prepared=False) as (backend, window, _):
        assert titles(backend) == ["Table T2", "Table T3"]
        until(lambda: backend.status["state"] == "offline")


def test_choosing_groups(ui, server):
    backend, window, messages = ui
    window.setProperty("screen", "setup")
    wait(50)
    click(window, items(window, "group-Food")[0])
    assert [len(r["lines"]) for r in backend.board.rows] == [1, 1, 1]
    assert backend.board.rows[0]["teams"] == [{"name": "Food", "done": False}]
    for name in ("Drinks", "Pastries"):
        backend.showGroup(name, False)
    assert messages[-1] == ("bad", "Keep at least one item group.")


def test_served(ui, server):
    backend, window, messages = ui
    server.send([("Latte", "Drinks", 1)], order_id="order-1", table="T1")
    backend.retry()
    until(lambda: backend.waiting == 4)
    backend.done("KT-0001")
    assert backend.servingCount == 0  # the same order still has a second ticket
    backend.done("KT-0002")
    backend.done("KT-0004")
    until(lambda: len(server.get_orders(["Demo Shop"])["serving"]) == 2)
    QTest.keyClick(window, Qt.Key_S)
    wait(500)
    assert backend.servingCount == 2
    click(window, items(window, "served")[0])
    click(window, items(window, "served")[0])  # a double tap
    assert backend.servingCount == 1
    until(lambda: len(server.get_orders(["Demo Shop"])["serving"]) == 1)
    QTest.keyClick(window, Qt.Key_1)
    until(lambda: server.get_orders(["Demo Shop"])["serving"] == [])
    # Recalling brings it back everywhere.
    backend.recallTicket("KT-0001")
    until(lambda: [o["number"] for o in server.get_orders(["Demo Shop"])["preparing"]] == ["001", "003"])


def test_filter_buttons(ui):
    backend, window, _ = ui

    def tap(name):
        click(window, items(window, f"filter-{name}")[0])
        wait(20)
        return {g["name"] for g in backend.groups if g["on"]}

    everything = {"Drinks", "Food", "Pastries"}
    assert tap("Food") == {"Food"}
    assert [x["name"] for x in backend.board.rows[0]["lines"]] == ["Carbonara"]
    assert tap("Pastries") == {"Food", "Pastries"}
    assert tap("Food") == {"Pastries"} and backend.waiting == 0
    assert tap("Pastries") == everything  # never nothing
    tap("Drinks")
    assert tap("") == everything


def test_waiting_for_the_other_team(ui, server):
    backend, window, messages = ui
    heard = []
    backend.alerted.connect(lambda: heard.append(1))
    backend.filterGroup("Food")
    wait(500)
    button = lambda n: items(window, "done")[n]
    assert button(0).property("text") == "Our part is done"
    click(window, button(0))
    until(lambda: states(server, "KT-0001") == ["new", "ready"])
    assert titles(backend) == ["Table T2", "Table T3", "Table T1"] and backend.parked == 1
    waiting = [b for b in items(window, "done") if b.property("text") == "Waiting for Drinks"]
    assert len(waiting) == 1 and not waiting[0].isEnabled()
    QTest.keyClick(window, Qt.Key_3)
    assert messages[-1] == ("info", "Table T1 is waiting for Drinks.") and heard == []
    assert states(server, "KT-0001") == ["new", "ready"]

    server.apply_actions([{"id": "bar", "ticket_id": "KT-0001", "line_ids": ["1"], "state": "ready"}])
    backend.retry()
    until(lambda: messages[-1] == ("team", "Table T1: Drinks done"))
    assert heard == [1] and titles(backend)[0] == "Table T1"
    wait(500)
    assert "✓ Drinks done" in [t.property("text") for t in items(window, "team")]
    assert button(0).property("text") == "Complete order"
    click(window, button(0))
    until(lambda: states(server, "KT-0001") == ["completed"] * 2)
    backend.retry()
    wait(100)
    assert heard == [1]


def test_typing_in_setup_completes_nothing(ui):
    backend, window, _ = ui
    window.setProperty("screen", "setup")
    wait(50)
    click(window, items(window, "displayName")[0])
    QTest.keyClick(window, Qt.Key_1)
    assert backend.waiting == 3
    assert "1" in items(window, "displayName")[0].property("text")


def test_first_connection(tmp_path, server, monkeypatch):
    saved = {}
    server.authorization = "token demo:hush-hush"
    monkeypatch.setattr(backend_module, "set_secret", lambda url, key, secret: saved.update({(url, key): secret}))
    monkeypatch.setattr(backend_module, "get_secret", lambda url, key: saved.get((url, key), ""))
    with running(tmp_path, server, prepared=False, secret="") as (backend, window, messages):
        assert backend.status["state"] == "setup"
        backend.connectSite("shop", "demo", "demo")
        assert "full site address" in messages[-1][1]
        backend.connectSite("https://shop.test/", "demo", "wrong")
        until(lambda: "rejected" in messages[-1][1])
        assert not saved and backend.status["state"] == "setup"  # nothing kept from a failed try
        window.setProperty("screen", "setup")
        wait(50)
        for name, text in (("url", "https://shop.test"), ("key", "demo"), ("secret", "hush-hush")):
            items(window, name)[0].setProperty("text", text)
        click(window, items(window, "connect")[0])
        until(lambda: backend.waiting == 3)
        assert messages[-1] == ("good", "Connected.")
        assert all(b"hush-hush" not in f.read_bytes() for f in tmp_path.iterdir())
    with running(tmp_path, server, prepared=False, secret="") as (backend, _, _):
        until(lambda: backend.status["state"] == "online")


def test_minutes_stay_in_order(ui):
    backend, *_ = ui
    backend.setMinutes(12, 10)
    assert (backend.settings.warn_minutes, backend.settings.late_minutes) == (12, 13)


def test_data_folder_can_be_moved(monkeypatch, tmp_path):
    monkeypatch.setenv("BARISTA_KDS_HOME", str(tmp_path / "here"))
    assert config.data_dir() == tmp_path / "here"
