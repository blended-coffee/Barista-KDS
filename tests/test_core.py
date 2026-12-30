from datetime import datetime, timedelta, timezone

import httpx
import pytest

from barista_kds import sync
from barista_kds.config import Settings
from barista_kds.core import tickets as T
from barista_kds.db import Database
from barista_kds.demo.server import PROFILE, DemoServer
from barista_kds.erpnext.client import ERPNextClient, ERPNextError, Unanswered, site_address
from barista_kds.erpnext.kds import get_tickets, info

DRINKS_ONLY = ["Food", "Pastries"]
FOOD_ONLY = ["Drinks", "Pastries"]


class Display:
    """A display without a window."""

    def __init__(self, server, path, hidden=()):
        self.server, self.path, self.hidden = server, path, list(hidden)
        self.db = Database(path)
        self.settings = Settings(site_url="https://x.test", pos_profiles=[PROFILE])
        if self.db.meta("scope") != self.settings.scope:
            self.db.set_scope(self.settings.scope)
        self.client = ERPNextClient("https://x.test", "demo", "demo", server.transport())

    def sync(self):
        return sync.cycle(self.client, self.db, self.settings.scope, self.settings.pos_profiles)

    @property
    def tickets(self):
        return T.with_actions((self.db.meta("snapshot") or {"tickets": []})["tickets"], self.db.pending())

    @property
    def board(self):
        return [t["id"] for t in T.board(self.tickets, self.hidden)]

    @property
    def recall(self):
        return [t["id"] for t in T.recallable(self.tickets, self.hidden)]

    def act(self, ticket_id, state, lines=None):
        ticket = next(t for t in self.tickets if t["id"] == ticket_id)
        ids = lines or [x["id"] for x in T.own_lines(ticket, self.hidden)]
        self.db.add_action(T.make_action("Test", ticket_id, ids, state, T.utc_now()))


@pytest.fixture
def server():
    return DemoServer()


@pytest.fixture
def display(server, tmp_path):
    return Display(server, tmp_path / "kds.db")


def order(server, **kw):
    return server.send([("Latte", "Drinks", 2), ("Carbonara", "Food", 1)], **{"table": "T1", **kw})


def state(server, ticket):
    return [x["state"] for x in server.tickets[ticket["id"]]["lines"]]


# Tickets


def test_oldest_first(server, display):
    new, old = order(server, ago=5), order(server, ago=500)
    display.sync()
    assert display.board == [old["id"], new["id"]]


def test_two_stations_complete_their_own_part(server, tmp_path):
    bar = Display(server, tmp_path / "bar.db", DRINKS_ONLY)
    kitchen = Display(server, tmp_path / "kitchen.db", FOOD_ONLY)
    ticket = order(server, order_id="o1", ago=60)
    other = order(server)
    bar.sync(), kitchen.sync()
    assert T.next_step(bar.tickets[0], bar.hidden) == "part"
    bar.act(ticket["id"], T.READY)
    bar.sync(), kitchen.sync()
    # The bar waits, with the ticket behind the ones it still has work on.
    assert T.next_step(bar.tickets[0], bar.hidden) == "waiting"
    assert bar.board == [other["id"], ticket["id"]]
    assert T.teams_done(kitchen.tickets, kitchen.hidden) == {(ticket["id"], "Drinks")}
    assert T.next_step(kitchen.tickets[0], kitchen.hidden) == "complete"
    kitchen.act(ticket["id"], T.COMPLETED)
    kitchen.sync(), bar.sync()
    assert server.order_completed("o1") and bar.board == kitchen.board == [other["id"]]
    # Recalling brings back only this team's part.
    kitchen.act(ticket["id"], T.NEW)
    kitchen.sync(), bar.sync()
    assert ticket["id"] in kitchen.board and ticket["id"] not in bar.board


def test_site_refuses_to_complete_while_another_team_is_preparing(server, tmp_path):
    bar = Display(server, tmp_path / "bar.db", DRINKS_ONLY)
    ticket = order(server)
    server.tickets[ticket["id"]]["lines"][1]["state"] = "ready"
    bar.sync()
    assert T.next_step(bar.tickets[0], bar.hidden) == "complete"
    server.tickets[ticket["id"]]["lines"][1]["state"] = "new"  # the kitchen changed its mind meanwhile
    bar.act(ticket["id"], T.COMPLETED)
    assert bar.sync()["refused"] == ["Food is still being prepared."]
    assert bar.board == [ticket["id"]] and state(server, ticket) == ["new", "new"]


def test_voided_items_hold_nobody_up(server, tmp_path):
    bar = Display(server, tmp_path / "bar.db", DRINKS_ONLY)
    kitchen = Display(server, tmp_path / "kitchen.db", FOOD_ONLY)
    ticket = order(server)
    server.void(ticket["id"], "2")
    bar.sync(), kitchen.sync()
    assert T.next_step(bar.tickets[0], bar.hidden) == "complete" and T.teams(bar.tickets[0], bar.hidden) == {}
    assert kitchen.board == [ticket["id"]]
    kitchen.act(ticket["id"], T.READY)  # seen
    assert kitchen.board == []
    kitchen.sync()
    bar.act(ticket["id"], T.COMPLETED)
    bar.sync()
    assert state(server, ticket) == ["completed"] * 2


def test_unknown_group_is_shown_everywhere(server, tmp_path):
    ticket = server.send([("Soup of the day", "Soups", 1)], table="T1")
    for hidden in (DRINKS_ONLY, FOOD_ONLY):
        display = Display(server, tmp_path / f"{hidden[0]}.db", hidden)
        display.sync()
        assert display.board == [ticket["id"]]


def test_voids(server, display):
    ticket = order(server)
    display.sync()
    before = T.alerts(display.tickets, [])
    server.void(ticket["id"], "1")
    server.void(ticket["id"], "2")
    display.sync()
    latte, pasta = T.ticket_view(display.tickets[0], [])["lines"]
    assert (latte["qty"], latte["voided"], latte["gone"]) == ("1", "1", False)
    assert (pasta["qty"], pasta["voided"], pasta["gone"]) == ("0", "1", True)
    assert T.alerts(display.tickets, []) - before  # worth a sound
    assert display.board == [ticket["id"]]  # until the kitchen has seen it


def test_recall(server, display):
    first, second = order(server), order(server)
    display.sync()
    display.act(first["id"], T.COMPLETED)
    display.act(second["id"], T.COMPLETED)
    display.sync()
    assert display.board == [] and display.recall == [second["id"], first["id"]]
    display.act(first["id"], T.NEW)
    assert display.board == [first["id"]]
    display.sync()
    assert display.board == [first["id"]] and state(server, first) == ["new", "new"]


def test_forgotten_orders_stop_being_served(server, display):
    ticket = order(server)
    display.sync()
    display.act(ticket["id"], T.COMPLETED)
    assert [o["number"] for o in T.serving(display.tickets)] == ["001"]
    display.sync()
    now = datetime.now(timezone.utc)
    server.clock = lambda: now + timedelta(minutes=25)
    display.sync()
    assert T.serving(display.tickets) == []


def test_titles_and_quantities(server):
    assert T.title(server.send([], table="T2")) == "Table T2"
    assert T.title(server.send([], customer="Mia")) == "To Go Mia"
    assert T.title(server.send([])) == "To Go"
    line = {"id": "1", "name": "Ham", "note": "", "state": "new", "qty": "10.500", "void_qty": "0"}
    assert T.line_view(line)["qty"] == "10.5"


def test_age_follows_the_sites_clock(server, display):
    server.clock = lambda: datetime.now(timezone.utc) + timedelta(hours=3)
    order(server, ago=60)
    display.sync()
    snapshot = display.db.meta("snapshot")
    age = T.server_time(snapshot["clock_offset"]) - datetime.fromisoformat(snapshot["tickets"][0]["sent_at"])
    assert 59 < age.total_seconds() < 65


# Syncing


def test_lost_reply_is_sent_again_with_the_same_id(server, display):
    ticket = order(server)
    display.sync()
    display.act(ticket["id"], T.COMPLETED)
    server.lose_replies = 1
    assert "too long" in display.sync()["problem"]
    assert state(server, ticket) == ["completed"] * 2 and len(display.db.pending()) == 1
    # Someone else recalls it before the same action arrives again: that must stand.
    server.apply_actions([T.make_action("Other", ticket["id"], ["1", "2"], T.NEW, T.utc_now())])
    display.sync()
    assert state(server, ticket) == ["new"] * 2 and display.db.pending() == []


def test_actions_wait_until_fresh_tickets_are_stored(server, display, monkeypatch):
    ticket = order(server)
    display.sync()
    display.act(ticket["id"], T.COMPLETED)

    def fails(*_):
        raise Unanswered("gone")

    monkeypatch.setattr(sync, "get_tickets", fails)
    with pytest.raises(Unanswered):
        display.sync()
    assert state(server, ticket) == ["completed"] * 2  # it did arrive
    assert display.board == []  # and hasn't come back onto the screen


def test_offline_work_survives_a_restart(server, display):
    ticket, other = order(server), order(server)
    display.sync()
    server.online = False
    display.act(ticket["id"], T.COMPLETED)
    with pytest.raises(ERPNextError, match="reach"):
        display.sync()
    display.db.close()
    again = Display(server, display.path)
    assert again.board == [other["id"]]
    server.online = True
    again.sync()
    assert state(server, ticket) == ["completed"] * 2 and again.board == [other["id"]]


def test_tap_during_a_fetch(server, display, monkeypatch):
    ticket = order(server)
    display.sync()
    fetch = sync.get_tickets

    def slow(*args):
        answer = fetch(*args)
        display.act(ticket["id"], T.COMPLETED)
        return answer

    monkeypatch.setattr(sync, "get_tickets", slow)
    display.sync()
    assert display.board == [] and len(display.db.pending()) == 1


def test_refused_action_is_dropped(server, display):
    ticket = order(server)
    kept = order(server)
    display.sync()
    display.act(ticket["id"], T.COMPLETED)
    display.act(kept["id"], T.READY)
    del server.tickets[ticket["id"]]
    assert display.sync()["refused"] == ["That order no longer exists."]
    assert display.db.pending() == [] and state(server, kept) == ["ready"] * 2


def test_answer_for_other_profiles_is_thrown_away(server, display):
    ticket = order(server)
    display.sync()
    display.act(ticket["id"], T.COMPLETED)
    display.db.set_scope("elsewhere")
    display.sync()
    assert display.db.meta("snapshot") is None and len(display.db.pending()) == 1


def test_other_branches_are_not_shown(server, display):
    order(server, profile="Branch 2")
    display.sync()
    assert display.board == []


# Connecting


def client(server, secret="demo"):
    return ERPNextClient("https://x.test", "demo", secret, server.transport())


def test_info(server):
    assert info(client(server))["pos_profiles"] == [PROFILE]
    with pytest.raises(ERPNextError, match="rejected the API key"):
        info(client(server, "wrong"))
    del server.apps["barista_app"]
    with pytest.raises(ERPNextError, match="isn't installed"):
        info(client(server))


def test_version_mismatch_says_what_to_update(server):
    server.info = lambda: {"api_version": 2}
    with pytest.raises(ERPNextError, match="Update Barista KDS"):
        info(client(server))


@pytest.mark.parametrize("change", [
    {"sent_at": "2026-12-26 10:00:00"}, {"sent_at": None}, {"lines": None}, {"lines": [{"id": "1"}]},
])
def test_unreadable_ticket_is_explained(server, change):
    ticket = {**order(server), **change}
    server.get_tickets = lambda _: {
        "api_version": 1, "now": server.clock().isoformat(), "active": [ticket], "completed": [],
    }
    with pytest.raises(ERPNextError, match="can't read"):
        get_tickets(client(server), [PROFILE])


def test_not_an_erpnext_site():
    web = httpx.MockTransport(lambda r: httpx.Response(200, text="<html>"))
    with pytest.raises(ERPNextError, match="not as an ERPNext site"):
        info(ERPNextClient("https://x.test", "a", "b", web))


@pytest.mark.parametrize("typed, address", [
    ("localhost:8000", "http://localhost:8000"), (" 127.0.0.1:8000/ ", "http://127.0.0.1:8000"),
    ("LOCALHOST", "http://LOCALHOST"), ("[::1]:8000", "http://[::1]:8000"),
    ("http://localhost:8000/", "http://localhost:8000"), ("https://shop.test/", "https://shop.test"),
    ("shop.test", "shop.test"), ("localhost.evil.test", "localhost.evil.test"),
])
def test_site_address(typed, address):
    assert site_address(typed) == address
    if "://" in address:
        assert ERPNextClient(typed, "k", "s").site_url == address
    else:
        with pytest.raises(ERPNextError, match="full site address"):
            ERPNextClient(typed, "k", "s")
