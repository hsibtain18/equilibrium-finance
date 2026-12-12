"""Curated directory of well-known Pakistani merchants.

Entries here are shown with a "verified" badge in merchant search: the name and
category are maintained by us rather than typed by a user. Keep `category` to a
small set of generic names so it can be matched to a user's own categories.

The list lives in `app/data/merchants.json` so it can grow without code changes.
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

_BUILTIN = Path(__file__).resolve().parent.parent / "data" / "merchants.json"


@dataclass(frozen=True)
class DirectoryMerchant:
    name: str
    category: str
    aliases: tuple[str, ...] = field(default_factory=tuple)


def _read(path: Path) -> list[DirectoryMerchant]:
    rows = json.loads(path.read_text(encoding="utf-8"))
    return [
        DirectoryMerchant(
            name=str(r["name"]).strip(),
            category=str(r["category"]).strip(),
            aliases=tuple(str(a).strip() for a in r.get("aliases", []) if str(a).strip()),
        )
        for r in rows
        if str(r.get("name", "")).strip() and str(r.get("category", "")).strip()
    ]


def load_directory(extra_path: str | None = None) -> tuple[DirectoryMerchant, ...]:
    entries = {m.name.lower(): m for m in _read(_BUILTIN)}
    extra = extra_path if extra_path is not None else os.environ.get("MERCHANT_DIRECTORY_EXTRA")
    if extra:
        try:
            for m in _read(Path(extra)):
                entries[m.name.lower()] = m
        except (OSError, ValueError, KeyError, TypeError) as exc:
            logger.warning("Ignoring MERCHANT_DIRECTORY_EXTRA=%s: %s", extra, exc)
    return tuple(entries.values())


DIRECTORY: tuple[DirectoryMerchant, ...] = load_directory()
