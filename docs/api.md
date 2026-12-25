# Kitchen API, version 1

What `barista_app` (the Frappe app) must provide for Barista KDS, and what Barista POS must send it.
`barista_app` doesn't exist yet. [`demo/server.py`](../src/barista_kds/demo/server.py) is a working
model of the methods below, used by the demo and the tests.

The methods live in `barista_app/api/kds.py`, are marked `@frappe.whitelist()`, and are called as
`/api/method/barista_app.api.kds.<name>` with `Authorization: token <key>:<secret>`. Results are in
Frappe's usual `message` field. Check permissions in each: the display's user should need only a
kitchen role, limited to the POS Profiles it may see.

- **Times** are ISO 8601 with a UTC offset: `2026-12-26T10:42:00+00:00`. Frappe stores times without one,
  in the site's time zone, so convert them.
- **Quantities** are strings: `"1"`, `"0.5"`.
- **Ids** are strings.

## GET info

```json
{"api_version": 1, "pos_profiles": ["Main branch"], "item_groups": ["Drinks", "Food"]}
```

Only POS Profiles this user may see. `item_groups` are the ones items can belong to, not their parents.

## GET get_tickets

`pos_profiles`: a JSON list of names. Called every 3 seconds by each display, so keep it to few queries.

```json
{
  "api_version": 1,
  "now": "2026-12-26T10:42:00+00:00",
  "active": [ticket],
  "completed": [ticket]
}
```

`active` is every ticket with a line that isn't completed. `completed` is every completed ticket that
isn't served yet, and at least the 30 completed most recently.

### Ticket

One ticket is one press of **Send order**. Items added later are a new ticket with the same `order_id`.

| Field | |
|---|---|
| `id` | Unique, never reused |
| `order_id` | The order's `uuid` in Barista POS |
| `number` | Short number the customer is given, such as `"042"`. The same for every ticket of an order |
| `pos_profile` | |
| `order_type` | `dine_in`, `to_go` or `retail` |
| `table`, `customer_name`, `server` | Text, may be empty |
| `sent_at` | When it was sent to the kitchen |
| `served` | `true` once the customer has it, or 20 minutes after it was completed if nobody said so |
| `lines` | |

### Line

| Field | |
|---|---|
| `id` | Unique within the ticket |
| `item_code`, `name`, `item_group` | As they were when sent |
| `qty` | The quantity first sent. It never changes |
| `void_qty` | How many of those were voided since, `"0"` if none |
| `note` | Shown under the item. Empty for now: the POS has no item notes |
| `state` | `new`, `ready` (prepared) or `completed` (the ticket is finished) |
| `state_at` | When `state` last changed, or empty |

## POST apply_actions

Body: `{"actions": [action]}`, at most 100, oldest first.

```json
{
  "id": "5f0c…", "display": "Bar", "ticket_id": "KT-0042", "line_ids": ["1", "3"],
  "state": "completed", "at": "2026-12-26T10:42:00+00:00"
}
```

`new` and `ready` change only the lines listed. Recalling a ticket sets the station's lines back to `new`.

`completed` finishes the **whole ticket**. `line_ids` are the lines of the station that pressed the button.
Refuse it, naming the item group, if any *other* line is still `new` and not completely voided: another team
is still preparing. Otherwise set every line to `completed`. The display checks this too, but its list may be
a few seconds old, so the server decides.

Answer with one result per action:

```json
{"results": [{"id": "5f0c…", "ok": true, "reason": ""}]}
```

Rules:

1. **Store every action `id` that was handled, with its result.** The display sends an action again if it
   didn't get the answer. The second time, change nothing and return the first result.
2. Apply actions in the order given.
3. If one can't be applied, such as an unknown ticket, return `ok: false` with a `reason` for the kitchen
   staff, and carry on with the rest. Don't fail the whole request.
4. A ticket is completed when all its lines are.
5. An order is completed when all its tickets are. That is the moment to tell the rest of the system.
   Recalling a ticket makes its order active again.

`served` also finishes the whole ticket, and `line_ids` is empty. It sets `served`, and is refused if the
ticket isn't completed. Setting any line back to `new` clears `served`.

6. **`number`** starts again at `001` each day for each POS Profile, and is assigned when an order's first
   ticket arrives. Return it to the POS, which must print it for the customer.

The customer display has its own methods: see `barista_osd/docs/api.md`.

## What Barista POS must send (not built yet)

- **New items:** the order's `uuid`, POS Profile, order type, table, customer, server, and each item's code,
  name, quantity and **item group**. The POS doesn't keep the group on an order line today.
- **Voids:** the line and the quantity. Add it to `void_qty`. If the line was `ready`, set it back to `new`
  so that it is noticed. A line already `completed` stays completed.
- **Cancelled orders:** a void of everything left.
- **An id for each request**, handled like action ids, so that sending twice never makes two tickets.
