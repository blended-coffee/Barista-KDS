# Barista KDS

Kitchen display for orders held in ERPNext by `barista_app`. It shows what to prepare, and reports what is
done. Made to go with Barista POS.

**Status: early.** Real orders need `barista_app` on the ERPNext site and a Barista POS with **Setup > Kitchen
display** turned on. Both follow the [API contract](docs/api.md). It has been tested
with ERPNext 16, the only version supported, but hasn't been tried on a touchscreen or with a bump bar.

## Run

```
uv venv --python 3.12 .venv
uv pip install --python .venv/bin/python -e ".[dev]"
.venv/bin/barista-kds --demo          # made-up orders, no site needed; keeps its own separate data
.venv/bin/barista-kds --reset-demo    # the demo, with its original setup
.venv/bin/barista-kds
```

On Windows the commands are in `.venv\Scripts\`.

## Use

Each card is one press of **Send order** in the POS, oldest first. Items added to a table later are a new card.

- Tap an item to tick it off. Tap again to undo.
- **Done** completes the card, ticked or not.
- The buttons above the orders choose the item groups shown, such as only Food. Tap more to add them, or **All**.
  The choice is kept, and is the same one as in Setup.
- **Recall** lists completed cards and brings them back.
- Voided items stay, struck through, until you press Done.
- The time turns amber after 5 minutes and red after 10. Change this in Setup.

### Serving

**Serving** lists finished orders the customer doesn't have yet. These are the ones under *Now serving* on the
customer display (Barista OSD). Press **Served** when it is handed over. Otherwise it leaves after 20 minutes.
Pressed by mistake? Bring the order back with **Recall**, then complete it again.

### Separate teams

When a display shows only some groups, a card also says how far the other teams are.

- **Our part is done** marks your items ready. The card moves to the end and waits for the others.
- When another team finishes its items, a message and a sound say so, and the card shows it.
- **Complete order** appears once every other team is done. Either team can press it, and the card then goes
  from all displays. Until then nobody can complete it.

This is per card: items added to the table later are a card of their own.

| Key | |
|---|---|
| `1` to `9`, `0` | Press the button of the card with that number, or recall it on the Recall screen |
| `S` | Serving, and back |
| `R` | Recall, and back |
| `Page Up`, `Page Down` | Other pages |
| `Esc` | Back to the orders |
| `F11` | Full screen |

A USB bump bar that acts as a keyboard can send these.

## Set up

In ERPNext, open the user for this display and generate an API key and secret. Enter them in **Setup** with the
site address and press **Connect**. The secret is stored in the operating system's password store.

Then choose:

- **Show orders from:** the POS Profiles of this branch.
- **Show these items:** the item groups of this station, such as Drinks for the bar. Make sure every group is on at least one display. New groups are shown everywhere until
  turned off.

Set the computer not to sleep or turn off its screen.

## When the connection drops

A red banner says since when. New orders can't arrive, but the ones on screen stay and can be completed, even
after a restart. What you complete is sent when the connection returns, and nothing is counted twice.

## Build

Run this on each system you want to build for. It creates the folder `dist/BaristaKDS`, which runs without
Python. So far it has only been built on macOS.

```
uv pip install --python .venv/bin/python -e ".[build]"
.venv/bin/pyinstaller packaging/barista-kds.spec
```

## Test

```
.venv/bin/python -m pytest
.venv/bin/python tests/screenshots.py some-folder
```

## License

[MIT](LICENSE). The libraries it uses keep their own licenses: Qt and PySide6 are LGPL, and the Inter font is
under the SIL Open Font License.
