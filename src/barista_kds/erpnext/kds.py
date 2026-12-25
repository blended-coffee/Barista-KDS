"""The calls to barista_app. The contract is in docs/api.md."""

from datetime import datetime
from decimal import Decimal, InvalidOperation

from ..core.tickets import COMPLETED, NEW, READY
from .client import ERPNextClient, ERPNextError

API_VERSION = 1
BATCH = 100
METHODS = "barista_app.api.kds."


class BadAnswer(ERPNextError):
    pass


def _check_version(answer) -> dict:
    if not isinstance(answer, dict) or "api_version" not in answer:
        raise BadAnswer("barista_app gave an answer this display doesn't understand.")
    if answer["api_version"] != API_VERSION:
        older = "Barista KDS" if str(answer["api_version"]) > str(API_VERSION) else "barista_app"
        raise BadAnswer(f"This display and barista_app don't match. Update {older}.")
    return answer


def info(client: ERPNextClient) -> dict:
    installed = client.call("frappe.utils.change_log.get_versions") or {}
    if "barista_app" not in installed:
        raise ERPNextError("Connected, but barista_app isn't installed on that site.")
    answer = _check_version(client.call(METHODS + "info"))
    return {key: [str(x) for x in answer.get(key) or []] for key in ("pos_profiles", "item_groups")}


def get_tickets(client: ERPNextClient, pos_profiles: list[str]) -> dict:
    """{"now": time, "tickets": [...]}, active and recently completed together."""
    answer = _check_version(client.call(METHODS + "get_tickets", pos_profiles=pos_profiles))
    try:
        # By id, in case one was completed between the site's two queries.
        tickets = {t["id"]: t for t in map(_ticket, [*answer["completed"], *answer["active"]])}
        return {"now": _time(answer["now"]), "tickets": list(tickets.values())}
    except (KeyError, TypeError, ValueError, AttributeError, InvalidOperation) as e:
        raise BadAnswer(f"barista_app sent a ticket this display can't read ({type(e).__name__}: {e}).") from None


def apply_actions(client: ERPNextClient, actions: list[dict]) -> dict[str, str]:
    """Reason by action id for each one the site has dealt with. Empty if it was accepted."""
    answer = client.post(METHODS + "apply_actions", actions=actions)
    try:
        return {r["id"]: "" if r["ok"] else str(r.get("reason") or "The site refused it.") for r in answer["results"]}
    except (KeyError, TypeError, AttributeError):
        raise BadAnswer("barista_app gave an answer this display doesn't understand.") from None


def _time(text: str) -> str:
    if datetime.fromisoformat(text).tzinfo is None:
        raise ValueError(f"{text} has no UTC offset")
    return text


def _quantity(value) -> str:
    amount = Decimal(str(value))
    if not amount.is_finite():
        raise ValueError(f"{value} isn't a quantity")
    return str(amount)


def _ticket(raw: dict) -> dict:
    return {
        "id": str(raw["id"]), "order_id": str(raw["order_id"]), "order_type": raw["order_type"],
        **{k: str(raw.get(k) or "") for k in ("number", "pos_profile", "table", "customer_name", "server")},
        "served": bool(raw.get("served")), "sent_at": _time(raw["sent_at"]), "lines": [_line(x) for x in raw["lines"]],
    }


def _line(raw: dict) -> dict:
    if raw["state"] not in (NEW, READY, COMPLETED):
        raise ValueError(f"unknown state {raw['state']}")
    return {
        "id": str(raw["id"]), "state": raw["state"], "name": str(raw["name"]),
        **{k: str(raw.get(k) or "") for k in ("item_code", "item_group", "note")},
        "qty": _quantity(raw["qty"]), "void_qty": _quantity(raw.get("void_qty") or 0),
        "state_at": _time(raw["state_at"]) if raw.get("state_at") else "",
    }
