"""Local SQLite store: setup, the last tickets seen, and actions the site hasn't confirmed."""

import json
import sqlite3
from pathlib import Path

# Each entry upgrades the database by one version. Never edit one that has shipped; add another.
MIGRATIONS = [
    """
CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE actions (seq INTEGER PRIMARY KEY AUTOINCREMENT, id TEXT NOT NULL UNIQUE, action TEXT NOT NULL);
""",
]


class Database:
    """Use one per thread."""

    def __init__(self, path: Path | str):
        self.conn = sqlite3.connect(path, timeout=10)
        self.conn.execute("PRAGMA journal_mode=WAL")
        version = self.conn.execute("PRAGMA user_version").fetchone()[0]
        if version > len(MIGRATIONS):
            raise RuntimeError("This data was made by a newer version of Barista KDS. Update the app.")
        for number, script in enumerate(MIGRATIONS[version:], version + 1):
            try:
                self.conn.executescript(f"BEGIN IMMEDIATE; {script}; PRAGMA user_version = {number}; COMMIT;")
            except Exception:
                if self.conn.in_transaction:
                    self.conn.rollback()
                raise

    def close(self) -> None:
        self.conn.close()

    def meta(self, key: str):
        row = self.conn.execute("SELECT value FROM meta WHERE key = ?", (key,)).fetchone()
        return json.loads(row[0]) if row else None

    def _set(self, key: str, value) -> None:
        self.conn.execute("INSERT OR REPLACE INTO meta VALUES (?, ?)", (key, json.dumps(value)))

    def set_meta(self, key: str, value) -> None:
        with self.conn:
            self._set(key, value)

    def add_action(self, action: dict) -> None:
        with self.conn:
            self.conn.execute("INSERT INTO actions (id, action) VALUES (?, ?)", (action["id"], json.dumps(action)))

    def pending(self) -> list[dict]:
        return [json.loads(r[0]) for r in self.conn.execute("SELECT action FROM actions ORDER BY seq")]

    def set_scope(self, scope: str, forget_actions: bool = False) -> None:
        """Start showing other tickets."""
        with self.conn:
            self._set("scope", scope)
            self._set("snapshot", None)
            if forget_actions:
                self.conn.execute("DELETE FROM actions")

    def finish_cycle(self, scope: str, snapshot: dict, answered: list[str]) -> bool:
        """Store fresh tickets and forget the actions they already include, both or neither.

        Forgetting them any earlier would make a completed ticket flash back onto the screen.
        """
        with self.conn:
            self.conn.execute("BEGIN IMMEDIATE")
            if self.meta("scope") != scope:
                return False
            self._set("snapshot", snapshot)
            self.conn.executemany("DELETE FROM actions WHERE id = ?", [(i,) for i in answered])
        return True
