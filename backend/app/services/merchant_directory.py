"""Curated directories of well-known merchants, one per supported country.

Entries here are shown with a "verified" badge in merchant search: the name and
category are maintained by us rather than typed by a user. Keep `category` to a
small set of generic names so it can be matched to a user's own categories.

The lists live in `app/data/merchants*.json` so they can grow without code changes:
  * merchants.json     - Pakistan (K-Electric, LESCO, Daraz, ...)
  * merchants_ae.json  - United Arab Emirates (DEWA, Etisalat, Salik, Lulu, ...)
  * merchants_us.json  - United States (Con Edison, Verizon, Costco, ...)

Each entry belongs to the country of the file it is in. An entry can list `"countries"` to be
shared (for example ["AE", "US"]) or `["*"]` for worldwide brands such as Uber or Netflix.
A user only ever sees their own country's merchants. These are permanent reference data: they
are not part of any sample pack, so clearing sample data never touches them.

Set MERCHANT_DIRECTORY_EXTRA to the path of another JSON file in the same shape
to add (or override, by name) entries for a deployment.
"""

from __future__ import annotations

import json
import logging
import os
from dataclasses import dataclass, field
from pathlib import Path

logger = logging.getLogger(__name__)

_DATA = Path(__file__).resolve().parent.parent / "data"
_BUILTIN_FILES: tuple[tuple[str, str], ...] = (
    ("merchants.json", "PK"),
    ("merchants_ae.json", "AE"),
    ("merchants_us.json", "US"),
)
EVERYWHERE = "*"


@dataclass(frozen=True)
class DirectoryMerchant:
    name: str
    category: str
    aliases: tuple[str, ...] = field(default_factory=tuple)
    countries: tuple[str, ...] = (EVERYWHERE,)

    def available_in(self, country: str | None) -> bool:
        if country is None or EVERYWHERE in self.countries:
            return True
        return country.upper() in self.countries


def _read(path: Path, default_country: str) -> list[DirectoryMerchant]:
    rows = json.loads(path.read_text(encoding="utf-8"))
    return [
        DirectoryMerchant(
            name=str(r["name"]).strip(),
            category=str(r["category"]).strip(),
            aliases=tuple(str(a).strip() for a in r.get("aliases", []) if str(a).strip()),
            countries=tuple(str(c).strip().upper() if c != EVERYWHERE else c for c in r.get("countries", [default_country])),
        )
        for r in rows
        if str(r.get("name", "")).strip() and str(r.get("category", "")).strip()
    ]


def load_directory(extra_path: str | None = None) -> tuple[DirectoryMerchant, ...]:
    entries: dict[str, DirectoryMerchant] = {}
    for filename, country in _BUILTIN_FILES:
        for m in _read(_DATA / filename, country):
            entries[m.name.lower()] = m
    extra = extra_path if extra_path is not None else os.environ.get("MERCHANT_DIRECTORY_EXTRA")
    if extra:
        try:
            for m in _read(Path(extra), EVERYWHERE):
                entries[m.name.lower()] = m
        except (OSError, ValueError, KeyError, TypeError) as exc:
            logger.warning("Ignoring MERCHANT_DIRECTORY_EXTRA=%s: %s", extra, exc)
    return tuple(entries.values())


DIRECTORY: tuple[DirectoryMerchant, ...] = load_directory()
