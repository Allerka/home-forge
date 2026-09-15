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


TYPES = HERE / "schemas" / "_types.json"


def _taxonomies() -> dict[tuple[str, str], list[dict]]:
    """Every Type the editor offers, keyed by class and title.

    A Type is not an article and cannot be searched for, so these come from the
    editor's own drop-down, where each option's value is the type's id. What
    other articles already use is folded in after, which covers a template
    whose list has not been captured.

    Each template offers its own list even where the class is shared: settlement
    is given 29 location types, location 140 and landmark 438. They are keyed by
    class here because that is what a field asks for, and the per-template lists
    are the union of what any of them can hold.
    """
    index: dict[tuple[str, str], list[dict]] = {}

    def remember(cls: str, title: str, type_id: str) -> None:
        rows = index.setdefault((cls, title.casefold()), [])
        if not any(r["id"] == type_id for r in rows):
            rows.append({"id": type_id, "title": title, "class": cls})

    if TYPES.is_file():
        try:
            captured = json.loads(TYPES.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            captured = {}
        for entry in captured.values():
            for title, type_id in (entry.get("options") or {}).items():
                remember(entry.get("class") or "", title, type_id)

    for path in CACHE.glob("*.json"):
        try:
            article = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        for value in article.values():
            if not isinstance(value, dict):
                continue
            cls, title = value.get("entityClass") or "", (value.get("title") or "").strip()
            if title and cls.endswith("Type"):
                remember(cls, title, value["id"])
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
    _choice_free_types.cache_clear()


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
        # A template's own Type field, where the class is named for the
        # template. Each class is named once: the index is keyed by class and
        # title together, so walking it raw would repeat a class per type it
        # holds and count every candidate that many times over.
        return tuple(dict.fromkeys(cls for cls, _ in _index() if cls.endswith("Type")))
    return CLASS_FAMILIES.get(want, (want,))


def _candidates(want: str, title: str) -> list[dict]:
    index = _index()
    rows = []
    for cls in _accepts(want):
        rows += index.get((cls, title.casefold()), ())
    return rows


def _captured_type(template: str, key: str, title: str) -> dict | None:
    """Resolve a type against the list this template's own editor offers.

    Templates do not share a list even when they share a class: settlement is
    offered 29 location types, location 140 and landmark 438. Going by class
    alone would let a settlement take a type its drop-down never shows.
    """
    entry = _choice_free_types().get(f"{template.lower()}.{key}")
    if not entry:
        return None
    for name, type_id in (entry.get("options") or {}).items():
        if name.strip().casefold() == title.strip().casefold():
            return {"id": type_id, "title": name}
    return {}


@functools.lru_cache(maxsize=1)
def _choice_free_types() -> dict[str, dict]:
    if not TYPES.is_file():
        return {}
    try:
        return json.loads(TYPES.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}


# Fields World Anvil refuses to write because they are the far side of another
# field's relationship. A location's Included Locations follows from each
# child's Location Under, and a PATCH is rejected with "Tried to update
# association from owned side". Confirmed for children; others are found the
# same way, by the API saying so.
INVERSE_KEYS = frozenset({"children"})

# How a row separates several articles. A value is tried whole first, so
# "Druids/Druidism" resolves as the one article it names rather than splitting
# into two that do not exist; only a value that answers to nothing is split.
SEPARATORS = ("/", ";", ",")


def resolve_many(field: wa_templates.Field, value: str,
                 template: str = "") -> list[dict]:
    """The articles a row naming several of them points at.

    Raises Unresolved naming the part that failed, so a row listing three
    articles and mistyping one says which.
    """
    if field.key in INVERSE_KEYS:
        raise Unresolved(
            f"{field.label} is the other side of another field's relationship "
            "and World Anvil refuses to write it directly. It follows from the "
            "articles that point here")

    single = wa_templates.Field(field.label, field.key, field.section,
                                field.input.replace(wa_templates.MULTI_MARK, "").strip())
    try:
        return [resolve(single, value, template)]
    except Unresolved:
        pass

    for sep in SEPARATORS:
        if sep not in value:
            continue
        parts = [p.strip() for p in value.split(sep) if p.strip()]
        if len(parts) < 2:
            continue
        found = []
        for part in parts:
            try:
                found.append(resolve(single, part, template))
            except Unresolved as exc:
                raise Unresolved(f"{part!r}: {exc}") from exc
        return found

    # Nothing answered whole and there was nothing to split on, so report the
    # whole-value failure rather than a split that never happened.
    return [resolve(single, value, template)]


def resolve(field: wa_templates.Field, value: str, template: str = "") -> dict:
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
    if template and (want == "Type" or want.endswith("Type")):
        found = _captured_type(template, field.key, title)
        if found:
            return found
        if found == {}:
            raise Unresolved(
                f"{title!r} is not one of the types World Anvil offers a "
                f"{template} article. Its drop-down is the whole list")

    rows = _candidates(want, title)
    if len(rows) == 1:
        return {"id": rows[0]["id"], "title": rows[0]["title"]}
    if rows:
        raise Unresolved(
            f"{len(rows)} articles are titled {title!r}; "
            f"{field.label} cannot tell which one is meant")

    if want == "Type" or want.endswith("Type"):
        raise Unresolved(
            f"World Anvil offers no {want} called {title!r}. The types come from "
            "the editor's own list, so this has to be one of those or the row "
            "has to say something else")
    family = _accepts(want)
    named = want if len(family) == 1 else f"{want} ({', '.join(family)})"
    raise Unresolved(f"the world holds no {named} article titled {title!r}")
