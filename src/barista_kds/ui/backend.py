"""Everything the QML screens can see or do."""

from datetime import datetime
from pathlib import Path

from PySide6.QtCore import (
    Property, QAbstractListModel, QModelIndex, QObject, QRunnable, Qt, QThreadPool, QTimer, QUrl, Signal, Slot,
)
from PySide6.QtGui import QGuiApplication

from ..config import Settings, get_secret, set_secret
from ..core.tickets import (
    COMPLETED, NEW, READY, SERVED, alerts, board, make_action, next_step, open_lines, own_lines, recallable, server_time,
    serving,    teams, teams_done, ticket_view, title, with_actions,
)
from ..db import Database
from ..erpnext.client import ERPNextClient, ERPNextError, site_address
from ..erpnext.kds import info
from ..sync import cycle

ONLINE_MS, OFFLINE_MS = 3_000, 15_000
SCHEMES = {"system": Qt.ColorScheme.Unknown, "light": Qt.ColorScheme.Light, "dark": Qt.ColorScheme.Dark}


class TicketModel(QAbstractListModel):
    """Tickets by id. Changes in place, so cards aren't rebuilt under someone's finger."""

    def __init__(self, parent, *keys):
        super().__init__(parent)
        self.keys = ("ticketId", "title", "number", "sentMs", *keys)
        self.rows: list[dict] = []

    def roleNames(self):
        return {Qt.UserRole + i: k.encode() for i, k in enumerate(self.keys)}

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.rows)

    def data(self, index, role=Qt.DisplayRole):
        if index.isValid() and role >= Qt.UserRole:
            return self.rows[index.row()][self.keys[role - Qt.UserRole]]

    def sync(self, rows: list[dict]) -> None:
        wanted = {r["ticketId"] for r in rows}
        for i in reversed(range(len(self.rows))):
            if self.rows[i]["ticketId"] not in wanted:
                self.beginRemoveRows(QModelIndex(), i, i)
                del self.rows[i]
                self.endRemoveRows()
        order = [r["ticketId"] for r in rows]
        kept = [r["ticketId"] for r in self.rows]
        if kept != [i for i in order if i in set(kept)]:
            self.beginResetModel()
            self.rows = rows
            self.endResetModel()
            return
        for i, row in enumerate(rows):
            if i == len(self.rows) or self.rows[i]["ticketId"] != row["ticketId"]:
                self.beginInsertRows(QModelIndex(), i, i)
                self.rows.insert(i, row)
                self.endInsertRows()
            elif self.rows[i] != row:
                changed = [Qt.UserRole + n for n, k in enumerate(self.keys) if self.rows[i][k] != row[k]]
                self.rows[i] = row
                self.dataChanged.emit(self.index(i), self.index(i), changed)


class _Signals(QObject):
    done = Signal(object)


class _Job(QRunnable):
    """Runs work on another thread and reports (result, error text)."""

    def __init__(self, work):
        super().__init__()
        self.setAutoDelete(False)
        self.work, self.signals = work, _Signals()

    def run(self):
        try:
            outcome = self.work(), ""
        except ERPNextError as e:
            outcome = None, str(e)
        except Exception as e:  # shown rather than lost in a worker thread
            outcome = None, f"Unexpected problem: {type(e).__name__}: {e}"
        self.signals.done.emit(outcome)


class Backend(QObject):
    ticketsChanged = Signal()
    groupsChanged = Signal()
    settingsChanged = Signal()
    statusChanged = Signal()
    busyChanged = Signal()
    darkChanged = Signal()
    tick = Signal()
    alerted = Signal()  # a new ticket or void
    message = Signal(str, str)  # kind (info, good, bad), text

    def __init__(self, folder: Path, transport=None, secret: str = ""):
        """transport and a fixed secret are for the demo and tests, which have no real site."""
        super().__init__()
        self.path = folder / "kds.db"
        self.db = Database(self.path)
        self.settings = Settings.load(self.db)
        self._transport, self._secret = transport, secret
        self._client: ERPNextClient | None = None
        self._round = 0  # raised when the site or profiles change, so late answers are ignored
        self._polling = self._again = self._busy = False
        self._connect_job = self._poll_job = None
        self._pending_connect: tuple | None = None
        self._online: bool | None = None  # None until the first answer
        self._problem = ""
        self._tickets: list[dict] = []
        self._offset = 0.0
        self._fetched_at = ""
        self._alerts: set | None = None  # None until the first tickets, which aren't news
        self._teams_done: set = set()
        self._page, self._page_size = 0, 8
        self._pages = 1
        card = ("server", "lines", "teams", "step")
        self._board, self._recall = TicketModel(self, *card), TicketModel(self, *card)
        self._serving = TicketModel(self)  # whole orders, by order id
        self._groups: list[dict] = []
        self._waiting = self._parked = 0
        self._appearance = self.db.meta("appearance") or "system"
        self._hints = QGuiApplication.styleHints()
        self._hints.colorSchemeChanged.connect(self._scheme_changed)
        self._hints.setColorScheme(SCHEMES[self._appearance])
        self._sound = None
        self.alerted.connect(self._play)
        self.pool = QThreadPool(self)
        self.pool.setMaxThreadCount(1)
        self._timer = QTimer(self, singleShot=True)
        self._timer.timeout.connect(self._poll)
        self._clock = QTimer(self, interval=1000)
        self._clock.timeout.connect(self.tick)
        self._clock.start()
        self.refresh()
        self._open_client()

    # Tickets

    def refresh(self) -> None:
        """Rebuild the screens from the stored tickets and waiting actions."""
        snapshot = self.db.meta("snapshot") or {}
        hidden = self.settings.hidden_groups
        self._tickets = with_actions(snapshot.get("tickets", []), self.db.pending())
        self._offset = snapshot.get("clock_offset", 0.0)
        self._fetched_at = snapshot.get("fetched_at", "")
        mine = board(self._tickets, hidden)
        self._waiting = len(mine)
        self._parked = sum(next_step(t, hidden) == "waiting" for t in mine)
        self._pages = max(1, -(-len(mine) // self._page_size))
        self._page = min(self._page, self._pages - 1)
        start = self._page * self._page_size
        self._board.sync([ticket_view(t, hidden) for t in mine[start : start + self._page_size]])
        self._recall.sync([ticket_view(t, hidden, completed=True) for t in recallable(self._tickets, hidden)])
        self._serving.sync(serving(self._tickets))
        s = self.settings
        names = {*s.all_groups, *s.hidden_groups, *(x["item_group"] for t in self._tickets for x in t["lines"])}
        groups = [{"name": g, "on": g not in s.hidden_groups} for g in sorted(names - {""}, key=str.lower)]
        if groups != self._groups:  # otherwise the buttons would be rebuilt under someone's finger
            self._groups = groups
            self.groupsChanged.emit()
        self.ticketsChanged.emit()
        self.tick.emit()

    @Property(QObject, constant=True)
    def board(self):
        return self._board

    @Property(QObject, constant=True)
    def recall(self):
        return self._recall

    @Property(QObject, constant=True)
    def serving(self):
        return self._serving

    @Property(int, notify=ticketsChanged)
    def servingCount(self):
        return len(self._serving.rows)

    @Property(int, notify=ticketsChanged)
    def waiting(self):
        return self._waiting

    @Property(int, notify=ticketsChanged)
    def parked(self):
        """How many of those only wait for other teams."""
        return self._parked

    @Property(int, notify=ticketsChanged)
    def page(self):
        return self._page

    @Property(int, notify=ticketsChanged)
    def pages(self):
        return self._pages

    @Property(float, notify=tick)
    def now(self):
        """The site's time in milliseconds."""
        return server_time(self._offset).timestamp() * 1000

    @Slot(int)
    def setPageSize(self, size: int) -> None:
        if size > 0 and size != self._page_size:
            self._page_size = size
            self.refresh()

    @Slot(int)
    def turnPage(self, step: int) -> None:
        self._page = max(0, min(self._page + step, self._pages - 1))
        self.refresh()

    def _act(self, ticket_id: str, lines: list[dict], state: str) -> None:
        if not lines and state != SERVED:
            return
        action = make_action(
            self.settings.display_name, ticket_id, [x["id"] for x in lines], state, server_time(self._offset)
        )
        try:
            self.db.add_action(action)
        except Exception as e:
            self.message.emit("bad", f"That couldn't be saved on this computer: {e}")
            return
        self.refresh()
        self._remember()  # a recalled ticket is back on the board, but it isn't news
        if self._polling:
            self._again = True
        elif self._online:
            self._timer.start(0)

    def _remember(self) -> None:
        self._alerts = alerts(self._tickets, self.settings.hidden_groups)
        self._teams_done = teams_done(self._tickets, self.settings.hidden_groups)

    def _tell_news(self) -> None:
        """Sound and message for what the last fetch brought."""
        before, done_before = self._alerts, self._teams_done
        self._remember()
        if before is None:
            return
        known = {ticket_id for ticket_id, _ in before}
        finished: dict[str, list[str]] = {}
        for ticket_id, group in sorted(self._teams_done - done_before):
            if ticket_id in known:
                finished.setdefault(ticket_id, []).append(group)
        if finished:
            self.message.emit("team", "\n".join(
                f"{title(self._find(i))}: {' and '.join(groups)} done" for i, groups in finished.items()
            ))
        if finished or self._alerts - before:
            self.alerted.emit()

    def _find(self, ticket_id: str) -> dict:
        return next((t for t in self._tickets if t["id"] == ticket_id), {"lines": []})

    @Slot(str, str)
    def toggleLine(self, ticket_id: str, line_id: str) -> None:
        for line in open_lines(self._find(ticket_id), self.settings.hidden_groups):
            if line["id"] == line_id:
                self._act(ticket_id, [line], NEW if line["state"] == READY else READY)

    @Slot(str)
    def done(self, ticket_id: str) -> None:
        """Complete the ticket, or only this team's part while others are still preparing."""
        ticket, hidden = self._find(ticket_id), self.settings.hidden_groups
        lines = open_lines(ticket, hidden)
        if not lines:
            return
        step = next_step(ticket, hidden)
        if step == "complete":
            self._act(ticket_id, lines, COMPLETED)
        elif step == "part":
            self._act(ticket_id, [x for x in lines if x["state"] != READY], READY)
        else:
            busy = " and ".join(g for g, done in teams(ticket, hidden).items() if not done)
            self.message.emit("info", f"{title(ticket)} is waiting for {busy}.")

    @Slot(str)
    def recallTicket(self, ticket_id: str) -> None:
        ticket = self._find(ticket_id)
        if not open_lines(ticket, self.settings.hidden_groups):
            self._act(ticket_id, own_lines(ticket, self.settings.hidden_groups), NEW)

    @Slot(str)
    def served(self, order_id: str) -> None:
        """The customer has the order. It leaves the customer display."""
        for t in [t for t in self._tickets if t["order_id"] == order_id and not t["served"]]:
            self._act(t["id"], [], SERVED)

    @Slot(int, str)
    def key(self, position: int, screen: str) -> None:
        """A number key presses the button of the card with that number."""
        model, press = {
            "board": (self._board, self.done), "recall": (self._recall, self.recallTicket),
            "serving": (self._serving, self.served),
        }[screen]
        if position < len(model.rows):
            press(model.rows[position]["ticketId"])

    @Slot()
    def _play(self) -> None:
        if not self.settings.sound:
            return
        if self._sound is None:
            from PySide6.QtMultimedia import QSoundEffect

            self._sound = QSoundEffect(self)
            self._sound.setSource(QUrl.fromLocalFile(str(Path(__file__).parent / "new.wav")))
        self._sound.play()

    @Slot()
    def testSound(self) -> None:
        self._play()

    # Talking to the site

    def _open_client(self) -> None:
        """Start following the site in the settings, if there is one."""
        s = self.settings
        self._round += 1
        self._client, self._online, self._problem = None, None, ""
        if s.site_url:
            try:
                secret = self._secret or get_secret(s.site_url, s.api_key)
                self._client = ERPNextClient(s.site_url, s.api_key, secret, self._transport)
            except ERPNextError as e:
                self._online, self._problem = False, str(e)
            except Exception as e:
                self._online, self._problem = False, f"Couldn't read this computer's password store: {e}"
        self.statusChanged.emit()
        if self._client:
            if self._polling:
                self._again = True
            else:
                self._timer.start(0)

    @Slot()
    def _poll(self) -> None:
        if self._polling or not self._client:
            return
        self._polling, self._again = True, False
        client, scope, profiles = self._client, self.settings.scope, list(self.settings.pos_profiles)
        round_, path = self._round, self.path

        def work():
            db = Database(path)
            try:
                return round_, cycle(client, db, scope, profiles), ""
            except ERPNextError as e:
                return round_, None, str(e)
            except Exception as e:
                return round_, None, f"Unexpected problem: {type(e).__name__}: {e}"
            finally:
                db.close()

        self._poll_job = _Job(work)
        self._poll_job.signals.done.connect(self._polled)
        self.pool.start(self._poll_job)

    @Slot(object)
    def _polled(self, outcome) -> None:
        self._polling = False
        answer, error = outcome
        round_, result, problem = answer or (self._round, None, error)
        if round_ == self._round:
            self._online = result is not None
            self._problem = result["problem"] if result else problem
            if result:
                self.refresh()
                self._tell_news()
                for reason in dict.fromkeys(result["refused"]):
                    self.message.emit("bad", f"A change wasn't accepted: {reason}")
            self.statusChanged.emit()
        self._timer.start(0 if self._again else ONLINE_MS if self._online else OFFLINE_MS)

    @Slot()
    def retry(self) -> None:
        if self._client:
            self._timer.start(0)
        else:
            self._open_client()

    @Property("QVariantMap", notify=statusChanged)
    def status(self):
        state = (
            "setup" if not self.settings.site_url
            else "connecting" if self._online is None
            else "online" if self._online else "offline"
        )
        since = ""
        if self._fetched_at:
            when = datetime.fromisoformat(self._fetched_at).astimezone()
            today = when.date() == datetime.now().astimezone().date()
            since = f"{when:%H:%M}" if today else f"{when:%d %b %H:%M}"
        return {"state": state, "since": since, "problem": self._problem}

    @Property(bool, notify=busyChanged)
    def busy(self):
        return self._busy

    @Slot(str, str, str)
    def connectSite(self, url: str, key: str, secret: str) -> None:
        """Try a site. The working setup is only replaced once the new one answers."""
        if self._busy:
            return
        url, key, secret = site_address(url), key.strip(), secret.strip()
        transport = self._transport
        try:
            used = secret or self._secret or get_secret(url, key)
            client = ERPNextClient(url, key, used, transport)
        except ERPNextError as e:
            self.message.emit("bad", str(e))
            return
        except Exception as e:
            self.message.emit("bad", f"Couldn't use this computer's password store: {e}")
            return
        self._pending_connect = url, key, secret

        def work():
            try:
                return info(client)
            finally:
                client.close()

        self._busy = True
        self.busyChanged.emit()
        self._connect_job = _Job(work)
        self._connect_job.signals.done.connect(self._connected)
        QThreadPool.globalInstance().start(self._connect_job)

    @Slot(object)
    def _connected(self, outcome) -> None:
        self._busy = False
        self.busyChanged.emit()
        found, error = outcome
        if error:
            self.message.emit("bad", error)
            return
        if not found["pos_profiles"]:
            self.message.emit("bad", "Connected, but this user can't see any POS Profile.")
            return
        url, key, secret = self._pending_connect
        if secret and not self._secret:
            try:
                set_secret(url, key, secret)
            except Exception as e:
                self.message.emit("bad", f"Couldn't save the secret in this computer's password store: {e}")
                return
        s = self.settings
        moved = url != s.site_url
        s.site_url, s.api_key = url, key
        s.all_profiles, s.all_groups = found["pos_profiles"], found["item_groups"]
        s.pos_profiles = [p for p in s.pos_profiles if p in s.all_profiles] or list(s.all_profiles)
        self._follow(forget_actions=moved)
        self.message.emit("good", "Connected.")

    def _follow(self, forget_actions: bool = False) -> None:
        """The site or profiles changed: drop the old tickets and fetch again."""
        self.settings.save(self.db)
        if forget_actions or self.db.meta("scope") != self.settings.scope:
            self.db.set_scope(self.settings.scope, forget_actions)
            self._alerts = None
        self.refresh()
        self.settingsChanged.emit()
        self._open_client()

    # Setup

    @Property("QVariantMap", notify=settingsChanged)
    def setup(self):
        s = self.settings
        return {
            "siteUrl": s.site_url, "apiKey": s.api_key, "displayName": s.display_name,
            "profiles": [{"name": p, "on": p in s.pos_profiles} for p in s.all_profiles],
            "warnMinutes": s.warn_minutes, "lateMinutes": s.late_minutes, "sound": s.sound,
        }

    @Property("QVariantList", notify=groupsChanged)
    def groups(self):
        """Every item group known, including ones only seen on a ticket."""
        return self._groups

    def _save(self) -> None:
        self.settings.save(self.db)
        self.refresh()
        self.settingsChanged.emit()

    @Slot(str)
    def setDisplayName(self, name: str) -> None:
        self.settings.display_name = name.strip()[:60] or "Kitchen"
        self._save()

    @Slot(str, bool)
    def showProfile(self, name: str, on: bool) -> None:
        s = self.settings
        chosen = [p for p in s.all_profiles if (on if p == name else p in s.pos_profiles)]
        if not chosen:
            self.message.emit("bad", "Keep at least one POS Profile.")
            return
        s.pos_profiles = chosen
        self._follow()

    @Slot(str, bool)
    def showGroup(self, name: str, on: bool) -> None:
        s = self.settings
        hidden = {*s.hidden_groups} - {name} if on else {*s.hidden_groups, name}
        if not on and not {g["name"] for g in self.groups} - hidden:
            self.message.emit("bad", "Keep at least one item group.")
            return
        self._hide(hidden)

    def _hide(self, groups) -> None:
        self.settings.hidden_groups = sorted(groups)
        self._page = 0
        self._save()
        if self._alerts is not None:
            self._remember()

    @Slot(str)
    def filterGroup(self, name: str) -> None:
        """The buttons above the orders. From All, the first tap shows only that group; more taps add or remove."""
        names = {g["name"] for g in self.groups}
        shown = names - {*self.settings.hidden_groups}
        chosen = {name} if shown == names else shown ^ {name}
        self._hide(names - chosen if name and chosen else ())

    @Slot(int, int)
    def setMinutes(self, warn: int, late: int) -> None:
        """Late always comes after the warning."""
        s = self.settings
        warn = max(1, min(warn, 119))
        s.warn_minutes, s.late_minutes = warn, max(warn + 1, min(late, 120))
        self._save()

    @Slot(bool)
    def setSound(self, on: bool) -> None:
        self.settings.sound = on
        self._save()

    @Property(bool, notify=darkChanged)
    def dark(self):
        if self._appearance == "system":
            return self._hints.colorScheme() == Qt.ColorScheme.Dark
        return self._appearance == "dark"

    @Slot()
    def _scheme_changed(self) -> None:
        self.darkChanged.emit()

    @Slot()
    def toggleDark(self) -> None:
        self._appearance = "light" if self.dark else "dark"
        self.db.set_meta("appearance", self._appearance)
        self._hints.setColorScheme(SCHEMES[self._appearance])
        self.darkChanged.emit()

    def stop(self) -> None:
        self._timer.stop()
        self._clock.stop()
        self._client = None
        self.pool.waitForDone()
        QThreadPool.globalInstance().waitForDone()
