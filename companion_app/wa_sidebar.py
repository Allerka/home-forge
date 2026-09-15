"""Turn a Vital Statistics row that names another article into a link.

A sidebar link field wants an article id. The canon file holds a title, since
that is what an author writes, so something has to sit between the two. World
Anvil offers no lookup-by-title endpoint, but the local cache under
`schemas/articles/` already holds every article in the world with its id, its
title and the class of entity it is, which is enough to resolve one.

Resolution refuses rather than guesses. Two articles can share a title, and a
field expects a particular class of article, so a row is only resolved when
exactly one candidate of the right class carries that title.

The wire shape is `{"key": {"id": "<uuid>"}}`, the same as an article's
category, confirmed by moving a live article's Location Under and reading it
back.
"""

from __future__ import annotations

import functools
import json
import pathlib

import wa_templates

HERE = pathlib.Path(__file__).resolve().parent
CACHE = HERE / "schemas" / "articles"

# A `search → X` field names one class in the editor but accepts a family of
# them. Only Location turns out to be broader than its name: Eastmarch's Capital
# holds Ironhold, a Settlement, and a vehicle's Location holds a Landmark. Every
# other class in the world matches exactly, checked against all 154 articles,
# so nothing else is widened on a guess.
CLASS_FAMILIES = {
    "Location": ("Location", "Settlement", "Landmark"),
}


def _titles() -> dict[tuple[str, str], list[dict]]:
    """(entity class, folded title) -> the articles answering to it."""
    index: dict[tuple[str, str], list[dict]] = {}
    for path in CACHE.glob("*.json"):
        try:
            article = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        title = (article.get("title") or "").strip()
        if not title:
            continue
        cls = article.get("entityClass") or ""
        index.setdefault((cls, title.casefold()), []).append(
            {"id": article["id"], "title": title, "class": cls})
    return index


def _taxonomies() -> dict[tuple[str, str], list[dict]]:
    """The Type values the world already uses, keyed by class and title.

    A Type is not an article and cannot be searched for. The only ids available
    are the ones already sitting on an article, so a type nobody has used yet
    cannot be set from here.
    """
    index: dict[tuple[str, str], list[dict]] = {}
    for path in CACHE.glob("*.json"):
        try:
            article = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        for value in article.values():
            if not isinstance(value, dict):
                continue
            cls, title = value.get("entityClass") or "", (value.get("title") or "").strip()
            if not title or not cls.endswith("Type"):
                continue
            rows = index.setdefault((cls, title.casefold()), [])
            if not any(r["id"] == value.get("id") for r in rows):
                rows.append({"id": value["id"], "title": title, "class": cls})
    return index


@functools.lru_cache(maxsize=1)
def _index() -> dict[tuple[str, str], list[dict]]:
    index = _titles()
    for key, rows in _taxonomies().items():
        index.setdefault(key, []).extend(rows)
    return index


def forget() -> None:
    """Drop the cached lookups, so a freshly fetched article is seen."""
    _index.cache_clear()
    _choice_lists.cache_clear()


CHOICES = HERE / "schemas" / "_choices.json"


@functools.lru_cache(maxsize=1)
def _choice_lists() -> dict[str, dict]:
    """The options each drop-down offers, as captured from the editor.

    World Anvil does not check these itself. A PATCH sending `veterancy` a
    string that is on no drop-down list is stored as sent and shows up in the
    editor as an option that does not exist, so a read-back cannot catch a
    typo. No endpoint lists the options either — every plausible path 404s and
    a granularity-3 article carries no field metadata — so the list has to be
    captured from the editor by hand.

    An entry marked `complete` is the whole list, and a value outside it is
    refused. One that is not is a partial list seeded from values already on
    the site, which are known-good because the author picked them from the
    drop-down, and an unrecognised value only earns a warning.
    """
    if not CHOICES.is_file():
        return {}
    try:
        return json.loads(CHOICES.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}


def choice_problem(template: str, key: str, value: str) -> tuple[str, str, str]:
    """-> (severity, why, what to send) for a drop-down value.

    Severity is "", warn or refuse. Refused values are never sent: World Anvil
    would take one and store it, so nothing downstream would notice the field
    now holds something its own editor would never offer.

    What to send is the option's own spelling where the value names one. The
    two can differ in whitespace or case — World Anvil offers "Civic, Law "
    with a trailing space of its own — and the editor's spelling is the one
    that belongs on the site.
    """
    # Template names are held lower-cased, while an entity reports the camelCase
    # spelling the API wants on a create: militaryConflict against
    # militaryconflict. Folding here keeps a lookup from silently missing and
    # letting an unchecked value through.
    entry = _choice_lists().get(f"{template.lower()}.{key}")
    if not entry:
        return "", "", value
    options = entry.get("options") or []
    for option in options:
        if value.strip().casefold() == option.strip().casefold():
            return "", "", option
    # Several options carry a comma of their own — "Monarchy, Absolute" — so
    # they are quoted rather than run together behind another comma.
    listed = " ".join(f"{o!r}" for o in options) if options else "none captured yet"
    if entry.get("complete"):
        return "refuse", (
            f"{value!r} is not one of the options World Anvil offers here. "
            f"The field takes: {listed}"), value
    return "warn", (
        f"nothing else in the world uses {value!r} here, and the full list of "
        "options has not been captured from the editor yet, so this cannot be "
        f"checked properly. Known to be valid: {listed}"), value


class Unresolved(Exception):
    """A row naming an article that cannot be turned into a link, and why."""


def _accepts(want: str) -> tuple[str, ...]:
    """The classes a field declared for `want` will take."""
    if want == "Type":
        # The template's own Type field. Which type class it wants is named for
        # the template, so any of them can answer and the title decides.
        return tuple(cls for cls, _ in _index() if cls.endswith("Type"))
    return CLASS_FAMILIES.get(want, (want,))


def _candidates(want: str, title: str) -> list[dict]:
    index = _index()
    rows = []
    for cls in _accepts(want):
        rows += index.get((cls, title.casefold()), ())
    return rows


def resolve(field: wa_templates.Field, value: str) -> dict:
    """The article a row names, as `{"id": ...}` ready to send.

    Raises Unresolved when nothing answers to the title, when more than one
    does, or when the field takes several values, which is not supported yet.
    """
    want = field.link_class
    if field.is_multi:
        raise Unresolved(
            f"{field.label} holds several articles, and writing a list of them "
            "is not supported yet")

    title = value.strip()
    rows = _candidates(want, title)
    if len(rows) == 1:
        return {"id": rows[0]["id"], "title": rows[0]["title"]}
    if rows:
        raise Unresolved(
            f"{len(rows)} articles are titled {title!r}; "
            f"{field.label} cannot tell which one is meant")

    if want == "Type" or want.endswith("Type"):
        raise Unresolved(
            f"nothing in the world is typed {title!r}. A type is not an article "
            "and cannot be searched for, so one only becomes settable from here "
            "once another article already uses it")
    family = _accepts(want)
    named = want if len(family) == 1 else f"{want} ({', '.join(family)})"
    raise Unresolved(f"the world holds no {named} article titled {title!r}")
