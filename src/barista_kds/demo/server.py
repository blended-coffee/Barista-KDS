"""A stand-in for barista_app that follows docs/api.md, for the demo and the tests. Nothing leaves the computer."""

import json
import random
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import httpx

MENU = {
    "Drinks": ["Latte", "Cappuccino", "Flat white", "Iced americano", "Hot chocolate", "Matcha latte"],
    "Food": ["Carbonara", "Club sandwich", "Truffle fries", "Caesar salad", "Eggs Benedict",
             "Cheesecake", "Butter croissant", "Banana bread"],
}
PROFILE = "Demo Shop"
PORT = 8765  # where the Barista OSD demo looks for these orders
SERVING_MINUTES = 20


class DemoServer:
    def __init__(self, key: str = "demo", secret: str = "demo"):
        self.authorization = f"token {key}:{secret}"
        self.groups = list(MENU)
        self.profiles = [PROFILE]
        self.apps = {"frappe": {}, "erpnext": {}, "barista_app": {}}
        self.tickets: dict[str, dict] = {}
        self.results: dict[str, dict] = {}  # by action id
        self.clock = lambda: datetime.now(timezone.utc)
        self.online = True
        self.lose_replies = 0  # do the work, then drop the connection
        self.lock = threading.RLock()
        self.numbers: dict[str, str] = {}  # by order id

    # What Barista POS would do

    def send(self, lines, order_id="", table="", customer="", server="", ago=0, profile=PROFILE) -> dict:
        """Lines are (name, group, quantity) with an optional note."""
        with self.lock:
            number = len(self.tickets) + 1
            order_id = order_id or f"order-{number}"
            ticket = {
                "id": f"KT-{number:04d}", "order_id": order_id, "pos_profile": profile, "served": False,
                "number": self.numbers.setdefault(order_id, f"{len(self.numbers) + 1:03d}"),
                "order_type": "dine_in" if table else "to_go", "table": table, "customer_name": customer,
                "server": server, "sent_at": (self.clock() - timedelta(seconds=ago)).isoformat(),
                "lines": [
                    {
                        "id": str(n), "item_code": name.upper().replace(" ", "-"), "name": name, "item_group": group,
                        "qty": str(qty), "void_qty": "0", "note": note[0] if note else "", "state": "new", "state_at": "",
                    }
                    for n, (name, group, qty, *note) in enumerate(lines, 1)
                ],
            }
            self.tickets[ticket["id"]] = ticket
            return ticket

    def void(self, ticket_id: str, line_id: str, qty=1) -> None:
        with self.lock:
            line = next(x for x in self.tickets[ticket_id]["lines"] if x["id"] == line_id)
            line["void_qty"] = str(min(Decimal(line["void_qty"]) + qty, Decimal(line["qty"])))
            if line["state"] == "ready":
                line["state"] = "new"

    def order_completed(self, order_id: str) -> bool:
        with self.lock:
            return all(self._completed(t) for t in self.tickets.values() if t["order_id"] == order_id)

    @staticmethod
    def _completed(ticket: dict) -> bool:
        return all(x["state"] == "completed" for x in ticket["lines"])

    def _close_forgotten(self) -> None:
        """An order nobody marked served doesn't stay on the displays for ever."""
        limit = (self.clock() - timedelta(minutes=SERVING_MINUTES)).isoformat()
        for t in self.tickets.values():
            if t["lines"] and self._completed(t) and max(x["state_at"] for x in t["lines"]) < limit:
                t["served"] = True

    # For the kitchen: docs/api.md

    def info(self) -> dict:
        return {"api_version": 1, "pos_profiles": self.profiles, "item_groups": self.groups}

    def get_tickets(self, pos_profiles: list[str]) -> dict:
        self._close_forgotten()
        shown = [t for t in self.tickets.values() if t["pos_profile"] in pos_profiles]
        done = [t for t in shown if self._completed(t)]
        done.sort(key=lambda t: max(x["state_at"] for x in t["lines"]), reverse=True)
        return {
            "api_version": 1, "now": self.clock().isoformat(),
            "active": [t for t in shown if not self._completed(t)], 
            "completed": done[:30] + [t for t in done[30:] if not t["served"]],
        }

    def apply_actions(self, actions: list[dict]) -> dict:
        for action in actions:
            if action["id"] not in self.results:
                reason = self._apply(action)
                self.results[action["id"]] = {"id": action["id"], "ok": not reason, "reason": reason}
        return {"results": [self.results[a["id"]] for a in actions]}

    def _apply(self, action: dict) -> str:
        ticket = self.tickets.get(action["ticket_id"])
        if ticket and action["state"] == "served":
            if not self._completed(ticket):
                return f"Order {ticket['number']} is being prepared again."
            ticket["served"] = True
            return ""
        lines = [x for x in ticket["lines"] if x["id"] in action["line_ids"]] if ticket else []
        if not lines or len(lines) != len(action["line_ids"]):
            return "That order no longer exists."
        if action["state"] == "new":
            ticket["served"] = False
        if action["state"] == "completed":
            for x in ticket["lines"]:
                voided = Decimal(x["void_qty"]) >= Decimal(x["qty"])
                if x["id"] not in action["line_ids"] and x["state"] == "new" and not voided:
                    return f"{x['item_group']} is still being prepared."
            lines = ticket["lines"]
        for line in lines:
            line["state"], line["state_at"] = action["state"], self.clock().isoformat()
        return ""

    # For the customer display: barista_osd/docs/api.md

    def get_orders(self, pos_profiles: list[str]) -> dict:
        self._close_forgotten()
        orders: dict[str, list[dict]] = {}
        for t in self.tickets.values():
            if t["pos_profile"] in pos_profiles:
                orders.setdefault(t["order_id"], []).append(t)
        preparing, serving = [], []
        for order_id, parts in orders.items():
            lines = [x for t in parts for x in t["lines"]]
            if all(Decimal(x["void_qty"]) >= Decimal(x["qty"]) for x in lines) or all(t["served"] for t in parts):
                continue
            ready = all(map(self._completed, parts))
            (serving if ready else preparing).append({
                "id": order_id, "number": parts[-1]["number"],
                "since": max(x["state_at"] for x in lines) if ready else min(t["sent_at"] for t in parts),
            })
        return {"api_version": 1, "now": self.clock().isoformat(), "preparing": preparing, "serving": serving}

    # HTTP, as Frappe does it

    def listen(self, port: int = PORT) -> ThreadingHTTPServer | None:
        """Also answer other programs on this computer. None if the port is taken."""
        demo = self

        class Handler(BaseHTTPRequestHandler):
            def answer(self):
                body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
                try:
                    reply = demo.handle(
                        httpx.Request(self.command, f"http://127.0.0.1{self.path}", headers=dict(self.headers), content=body)
                    )
                except httpx.HTTPError:
                    reply = httpx.Response(503)
                self.send_response(reply.status_code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(reply.content)))
                self.end_headers()
                self.wfile.write(reply.content)

            do_GET = do_POST = answer

            def log_message(self, *_):
                pass

        try:
            web = ThreadingHTTPServer(("127.0.0.1", port), Handler)
        except OSError:
            return None
        web.daemon_threads = True
        threading.Thread(target=web.serve_forever, daemon=True).start()
        return web

    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self.handle)

    def handle(self, request: httpx.Request) -> httpx.Response:
        if not self.online:
            raise httpx.ConnectError("The demo site is offline")
        if request.headers.get("Authorization") != self.authorization:
            return httpx.Response(401, json={})
        method = request.url.path.removeprefix("/api/method/")
        with self.lock:
            if method == "frappe.utils.change_log.get_versions":
                answer = self.apps
            elif method == "barista_app.api.osd.info":
                answer = {"api_version": 1, "pos_profiles": self.profiles}
            elif method == "barista_app.api.osd.get_orders":
                answer = self.get_orders(json.loads(request.url.params["pos_profiles"]))
            elif method == "barista_app.api.kds.info":
                answer = self.info()
            elif method == "barista_app.api.kds.get_tickets":
                answer = self.get_tickets(json.loads(request.url.params["pos_profiles"]))
            elif method == "barista_app.api.kds.apply_actions" and request.method == "POST":
                answer = self.apply_actions(json.loads(request.content)["actions"])
            else:
                return httpx.Response(404, json={})
            answer = json.loads(json.dumps(answer))  # a copy, as it would be over a network
        if self.lose_replies:
            self.lose_replies -= 1
            raise httpx.ReadTimeout("The reply was lost")
        return httpx.Response(200, json={"message": answer})


class DemoShop:
    """Keeps orders coming."""

    TABLES = ["T1", "T2", "T3", "T4", "T5", "P1", "P2", "B1"]
    SERVERS = ["Ana", "Ben", "Carla"]
    NAMES = ["Miguel", "Sofia", "Paolo", "Grace"]

    def __init__(self, server: DemoServer):
        self.server, self.random = server, random.Random()

    def open(self) -> None:
        send = self.server.send
        first = send([("Latte", "Drinks", 2), ("Carbonara", "Food", 1), ("Truffle fries", "Food", 1)],
                     order_id="demo-t2", table="T2", server="Ben", ago=680)
        self.server.apply_actions([{"id": "demo", "ticket_id": first["id"], "line_ids": ["1"], "state": "ready"}])
        to_go = send([("Cheesecake", "Food", 1), ("Butter croissant", "Food", 3), ("Iced americano", "Drinks", 1)],
                     customer="Miguel", server="Ana", ago=390)
        self.server.void(to_go["id"], "1")
        self.server.void(to_go["id"], "2")
        send([("Club sandwich", "Food", 2, "No tomato"), ("Caesar salad", "Food", 1, "Dressing on the side")],
             table="T5", server="Carla", ago=150)
        send([("Hot chocolate", "Drinks", 1)], order_id="demo-t2", table="T2", server="Ben", ago=30)

    def other_teams(self, groups) -> None:
        """Someone at another station finishes their part of the oldest order that needs it."""
        with self.server.lock:
            for ticket in self.server.get_tickets([PROFILE])["active"]:
                for group in groups:
                    ids = [x["id"] for x in ticket["lines"] if x["item_group"] == group and x["state"] == "new"]
                    if ids:
                        self.server.apply_actions([
                            {"id": f"{ticket['id']}-{group}-{len(self.server.results)}", "ticket_id": ticket["id"],
                             "line_ids": ids, "state": "ready"}
                        ])
                        return

    def order(self) -> None:
        """One more order, unless the kitchen is already busy."""
        if len(self.server.get_tickets([PROFILE])["active"]) >= 16:
            return
        pick = self.random
        lines = []
        for group in pick.sample(list(MENU), pick.randint(1, len(MENU))):
            lines += [(name, group, pick.randint(1, 3)) for name in pick.sample(MENU[group], pick.randint(1, 2))]
        where = {"customer": pick.choice(self.NAMES)} if pick.random() < 0.35 else {"table": pick.choice(self.TABLES)}
        self.server.send(lines, server=pick.choice(self.SERVERS), **where)
