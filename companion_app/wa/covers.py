"""Which cover each article should carry.

A cover is chosen per template, with a per-article override for the ones a type
banner does not suit. The pictures themselves are uploaded in the editor, since
the image endpoint cannot take a file; this holds only which id goes where.

`covers.json` sits beside the code and is edited by the author or through the
app:

    {"byTemplate": {"person": 8123456, "settlement": 8123457},
     "bySlug":     {"norland": 8123460}}

A slug wins over its template. An article that already has a cover of its own,
one that is not the world's default, is never overwritten.
"""

from __future__ import annotations

import json
import pathlib

HERE = pathlib.Path(__file__).resolve().parent.parent
CONFIG = HERE / "covers.json"


def load() -> dict:
    """The mapping, or an empty one when nothing has been chosen yet."""
    try:
        held = json.loads(CONFIG.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        held = {}
    return {"byTemplate": _ids(held.get("byTemplate")),
            "bySlug": _ids(held.get("bySlug"))}


def _ids(raw) -> dict[str, int]:
    if not isinstance(raw, dict):
        return {}
    out: dict[str, int] = {}
    for key, value in raw.items():
        try:
            number = int(value)
        except (TypeError, ValueError):
            continue
        if number > 0:
            out[str(key)] = number
    return out


def save(config: dict) -> dict:
    """Write the mapping. Anything that is not a positive id is dropped."""
    clean = {"byTemplate": _ids(config.get("byTemplate")),
             "bySlug": _ids(config.get("bySlug"))}
    CONFIG.write_text(json.dumps(clean, indent=2, sort_keys=True) + "\n",
                      encoding="utf-8")
    return clean


def wanted(slug: str, template: str, config: dict) -> tuple[int | None, str]:
    """-> (cover id, where it came from), or (None, "") when none is chosen."""
    if slug in config["bySlug"]:
        return config["bySlug"][slug], "article"
    found = config["byTemplate"].get(template.lower())
    return (found, "template") if found else (None, "")


def state(want: int | None, own: int | None) -> str:
    """How one article stands against the cover it should carry.

    set        already carries it
    ready      has no cover of its own, and one is chosen
    own        carries a different cover of its own, left alone
    unmapped   no cover is chosen for it
    """
    if want is None:
        return "unmapped"
    if own is None:
        return "ready"
    return "set" if own == want else "own"
