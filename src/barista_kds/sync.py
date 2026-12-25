"""One round with the site: send waiting actions, then fetch the tickets."""

from datetime import datetime

from .core.tickets import utc_now
from .db import Database
from .erpnext.client import ERPNextClient, ERPNextError
from .erpnext.kds import BATCH, apply_actions, get_tickets


def cycle(client: ERPNextClient, db: Database, scope: str, pos_profiles: list[str]) -> dict:
    """Returns what was refused and why sending failed, if it did. Raises if the tickets can't be fetched.

    Actions stay waiting until fresh tickets that include them are stored. If anything fails before
    that they are sent again, which the site recognises by their ids.
    """
    answered: dict[str, str] = {}
    problem = ""
    waiting = db.pending()
    try:
        for start in range(0, len(waiting), BATCH):
            answered |= apply_actions(client, waiting[start : start + BATCH])
    except ERPNextError as e:
        problem = str(e)  # still try to show new orders
    found = get_tickets(client, pos_profiles)
    now = utc_now()
    snapshot = {
        "tickets": found["tickets"], "fetched_at": now.isoformat(),
        # Ages follow the site's clock, as this computer's may be wrong.
        "clock_offset": (datetime.fromisoformat(found["now"]) - now).total_seconds(),
    }
    stored = db.finish_cycle(scope, snapshot, list(answered))
    return {"refused": [r for r in answered.values() if r] if stored else [], "problem": problem}
