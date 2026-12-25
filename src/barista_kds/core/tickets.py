"""What this display shows, worked out from the site's tickets and the taps not yet confirmed."""

import copy
import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal

NEW, READY, COMPLETED = "new", "ready", "completed"
SERVED = "served"  # said of a completed ticket, not of its lines
RECALL_LIMIT = 30


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def make_action(display: str, ticket_id: str, line_ids: list[str], state: str, at: datetime) -> dict:
    return {
        "id": uuid.uuid4().hex, "display": display, "ticket_id": ticket_id, "line_ids": line_ids,
        "state": state, "at": at.isoformat(timespec="milliseconds"),
    }


def with_actions(tickets: list[dict], actions: list[dict]) -> list[dict]:
    """The tickets as they will be once the site has applied these actions."""
    tickets = copy.deepcopy(tickets)
    by_id = {t["id"]: t for t in tickets}
    for action in actions:
        ticket = by_id.get(action["ticket_id"])
        if not ticket:
            continue
        if action["state"] in (SERVED, NEW):
            ticket["served"] = action["state"] == SERVED
        if action["state"] == SERVED:
            continue
        for line in ticket["lines"]:
            # Only a whole ticket can be completed.
            if line["id"] in action["line_ids"] or action["state"] == COMPLETED:
                line["state"], line["state_at"] = action["state"], action["at"]
    return tickets


def own_lines(ticket: dict, hidden_groups) -> list[dict]:
    return [x for x in ticket["lines"] if x["item_group"] not in hidden_groups]


def open_lines(ticket: dict, hidden_groups) -> list[dict]:
    return [x for x in own_lines(ticket, hidden_groups) if x["state"] != COMPLETED]


def is_gone(line: dict) -> bool:
    """Voided completely, so nobody has to prepare it."""
    return Decimal(line["void_qty"]) >= Decimal(line["qty"])


def teams(ticket: dict, hidden_groups) -> dict[str, bool]:
    """The item groups other teams prepare for this ticket, and whether each is done."""
    found: dict[str, bool] = {}
    for line in ticket["lines"]:
        group = line["item_group"]
        if group in hidden_groups and not is_gone(line):
            found[group] = found.get(group, True) and line["state"] != NEW
    return found


def next_step(ticket: dict, hidden_groups) -> str:
    """What Done does: complete the ticket, finish this team's part, or nothing but wait for the others."""
    if all(teams(ticket, hidden_groups).values()):
        return "complete"
    return "waiting" if all(x["state"] == READY for x in open_lines(ticket, hidden_groups)) else "part"


def board(tickets: list[dict], hidden_groups) -> list[dict]:
    """Tickets this display isn't finished with: oldest first, then those only waiting for other teams."""
    mine = []
    for t in tickets:
        lines = open_lines(t, hidden_groups)
        waiting = bool(lines) and next_step(t, hidden_groups) == "waiting"
        # Once a void has been seen, a ticket with nothing else for this team can go.
        if lines and not (waiting and all(map(is_gone, lines))):
            mine.append((waiting, datetime.fromisoformat(t["sent_at"]), t["id"], t))
    return [t for *_, t in sorted(mine, key=lambda m: m[:3])]


def teams_done(tickets: list[dict], hidden_groups) -> set[tuple[str, str]]:
    """(ticket id, item group) for each other team that has finished."""
    return {
        (t["id"], group) for t in board(tickets, hidden_groups)
        for group, done in teams(t, hidden_groups).items() if done
    }


def _finished_at(lines: list[dict]) -> datetime:
    times = [datetime.fromisoformat(x["state_at"]) for x in lines if x["state_at"]]
    return max(times, default=datetime.fromtimestamp(0, timezone.utc))


def recallable(tickets: list[dict], hidden_groups) -> list[dict]:
    """Tickets this display has completed, latest first, even if other stations haven't."""
    done = [
        (_finished_at(lines), t) for t in tickets
        if (lines := own_lines(t, hidden_groups)) and not open_lines(t, hidden_groups)
    ]
    return [t for _, t in sorted(done, key=lambda d: d[0], reverse=True)][:RECALL_LIMIT]


def alerts(tickets: list[dict], hidden_groups) -> set[tuple]:
    """Changes when there is something new for the cook to notice: a ticket or a void."""
    return {
        (t["id"], str(sum(Decimal(x["void_qty"]) for x in own_lines(t, hidden_groups))))
        for t in board(tickets, hidden_groups)
    }


def serving(tickets: list[dict]) -> list[dict]:
    """Orders every team has finished and nobody has marked served, longest waiting first."""
    orders: dict[str, list[dict]] = {}
    for t in tickets:
        orders.setdefault(t["order_id"], []).append(t)
    found = []
    for order_id, parts in orders.items():
        lines = [x for t in parts for x in t["lines"]]
        if all(t["served"] for t in parts) or any(x["state"] != COMPLETED for x in lines) or all(map(is_gone, lines)):
            continue
        found.append({
            "ticketId": order_id, "title": title(parts[-1]), "number": parts[-1]["number"],
            "sentMs": _finished_at(lines).timestamp() * 1000,
        })
    return sorted(found, key=lambda o: (o["sentMs"], o["ticketId"]))


def title(ticket: dict) -> str:
    if ticket["order_type"] == "dine_in" and ticket["table"]:
        return f"Table {ticket['table']}"
    if ticket["order_type"] == "to_go":
        return f"To Go {ticket['customer_name']}".strip()
    return ticket["customer_name"] or f"Order {ticket['id']}"


def number(value: Decimal) -> str:
    return f"{value.normalize():f}"


def line_view(line: dict) -> dict:
    qty, void = Decimal(line["qty"]), Decimal(line["void_qty"])
    return {
        "lineId": line["id"], "name": line["name"], "note": line["note"], "ready": line["state"] == READY,
        "qty": number(max(qty - void, Decimal(0))), "voided": number(void) if void else "", "gone": is_gone(line),
    }


def ticket_view(ticket: dict, hidden_groups, completed: bool = False) -> dict:
    lines = own_lines(ticket, hidden_groups) if completed else open_lines(ticket, hidden_groups)
    return {
        "ticketId": ticket["id"], "title": title(ticket), "server": ticket["server"],
        "number": ticket["number"],
        "sentMs": datetime.fromisoformat(ticket["sent_at"]).timestamp() * 1000,
        "lines": [line_view(x) for x in lines],
        "teams": [{"name": g, "done": done} for g, done in teams(ticket, hidden_groups).items()],
        "step": next_step(ticket, hidden_groups),
    }


def server_time(offset_seconds: float) -> datetime:
    return utc_now() + timedelta(seconds=offset_seconds)
