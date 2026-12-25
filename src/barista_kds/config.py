"""This display's setup, kept in the local database. The API secret lives in the OS keyring instead."""

import os
import sys
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path

KEYRING_SERVICE = "barista-kds"


def data_dir() -> Path:
    if override := os.environ.get("BARISTA_KDS_HOME"):
        base = Path(override)
    elif sys.platform == "win32":
        base = Path(os.environ["LOCALAPPDATA"]) / "BaristaKDS"
    elif sys.platform == "darwin":
        base = Path.home() / "Library/Application Support/BaristaKDS"
    else:
        base = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share") / "barista-kds"
    base.mkdir(parents=True, exist_ok=True)
    return base


@dataclass
class Settings:
    site_url: str = ""
    api_key: str = ""
    display_name: str = "Kitchen"
    pos_profiles: list[str] = field(default_factory=list)  # the ones shown
    hidden_groups: list[str] = field(default_factory=list)  # so a new group is shown, not lost
    warn_minutes: int = 5
    late_minutes: int = 10
    sound: bool = True
    # What the site offered when last connected.
    all_profiles: list[str] = field(default_factory=list)
    all_groups: list[str] = field(default_factory=list)

    @classmethod
    def load(cls, db) -> "Settings":
        known = {f.name for f in fields(cls)}
        return cls(**{k: v for k, v in (db.meta("settings") or {}).items() if k in known})

    def save(self, db) -> None:
        db.set_meta("settings", asdict(self))

    @property
    def scope(self) -> str:
        """Which tickets are being shown. A download for another scope is thrown away."""
        return "\n".join([self.site_url, *sorted(self.pos_profiles)])


def get_secret(site_url: str, api_key: str) -> str:
    import keyring

    return keyring.get_password(KEYRING_SERVICE, f"{api_key}@{site_url}") or ""


def set_secret(site_url: str, api_key: str, secret: str) -> None:
    import keyring

    keyring.set_password(KEYRING_SERVICE, f"{api_key}@{site_url}", secret)
