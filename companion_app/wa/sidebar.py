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

import copy
import functools
import json
import pathlib
import re
import sys

from wa import templates as wa_templates

HERE = pathlib.Path(__file__).resolve().parent.parent
CACHE = HERE / "schemas" / "articles"
sys.path.insert(0, str(HERE.parent / "tools"))

import wa_bbcode as W  # noqa: E402

# A `search → X` field names one class in the editor but accepts a family of
# them. Only Location turns out to be broader than its name: Eastmarch's Capital
# holds Ironhold, a Settlement, and a vehicle's Location holds a Landmark. Every
# other class in the world matches exactly, checked against all 154 articles,
# so nothing else is widened on a guess.
CLASS_FAMILIES = {
    "Location": ("Location", "Settlement", "Landmark"),
}


def _titles() -> dict[tuple[str, str], list[dict]]:
    """(entity class, folded title) -> the articles answering to it.

    The title is the one the world's list gives, where it has been read. A
    saved copy keeps the title the article had when it was fetched, and a
    rename made on the site moves nothing here until the article is fetched
    again, so a row naming the new title found nothing.
    """
    from wa import titles as wa_titles

    listed, listed_at = wa_titles.load(), wa_titles.read_at()
    index: dict[tuple[str, str], list[dict]] = {}
    for path in CACHE.glob("*.json"):
        try:
            article = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        # The list's title, unless this copy was fetched after it was read
        # (`titles.newest`, inlined so the list is read once, not per article).
        title = article.get("title") or ""
        if path.stat().st_mtime <= listed_at:
            title = listed.get(article.get("id") or "") or title
        title = title.strip()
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
    forget_corpus()


def forget_corpus() -> None:
    """Drop what was read from the corpus, so a row just saved is seen.

    Kept apart from `forget` because the two go stale for different reasons.
    The lookups above come from `schemas/`, which only a fetch changes. The
    labels a template composes are read from the corpus itself, so writing one
    Vital Statistics row can change what the sidebar offers — and did not, for
    the life of the process, until this was called on a save.
    """
    _panel_labels_in_use.cache_clear()
    _plan_at.cache_clear()
    # The manifest hashes what a push would send, so it goes stale for exactly
    # the same reasons. Imported here: it reads this module in turn.
    from wa import manifest as wa_manifest
    wa_manifest.forget()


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
# Fields that are the far side of a relationship another article owns, and
# where that relationship is set. World Anvil refuses a write to one with
# "Tried to update association from owned side". Included Organizations was
# found the way Included Locations was: pushing Earth's was refused, and every
# location in the world that has one is named by that organization's
# Geographic Location / Base Settlement / HQ — Eastland by Norland, Eastmarch and
# Southmere, Thornbury by the Order of Dawn.
# Keyed by template as well as key: `children` is Included Locations on a
# location and Genetic Descendants on a species, filled from different fields,
# and a species once told the author its descendants came from "each
# location's Location Under".
INVERSE = {
    "location.children": "each location's Location Under",
    "location.includedOrganizations": "each organization's Geographic Location / "
                                      "Base Settlement / HQ",
    "species.children": "each species' Parent species",
    # World Anvil refused a push of Order of Dawn's Divines with 422, "Tried to
    # update association from owned side (divines)", on 20 October 2026.
    "organization.divines": "each person's Church/Cult",
    # Refused for Wei Han Lu with 422, "Tried to update association from owned
    # side (locations)", on 23 October 2026. Other ends a relationship shows on
    # do take writes (an ethnicity's Related Locations, a language's Related
    # Ethnicities), so only an end World Anvil has refused is listed here.
    "person.locations": "each settlement's or landmark's Ruler / Owner",
}

# Fields marked in the reference as filled in from other articles, and the
# field on the other article that fills them. Keyed by template as well, since
# the same key is the article's own on other templates: a ritual's Related
# Organizations is set on the ritual.
MIRRORED_FROM = {
    "ethnicity.organizations": "each organization's Related Ethnicities",
    "ethnicity.people": "each person's Ethnicity",
    "ethnicity.persons": "each person's Other Ethnicities/Cultures",
}


def filled_from(field: wa_templates.Field, template: str = "") -> str:
    """Where a field World Anvil fills in itself takes its value. "" if it does not."""
    inverse = INVERSE.get(f"{template.lower()}.{field.key}")
    if inverse:
        return inverse
    if field.mirrored:
        return MIRRORED_FROM.get(f"{template.lower()}.{field.key}",
                                 "the articles that point at this one")
    return ""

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
    source = filled_from(field, template)
    if source:
        raise Unresolved(
            f"{field.label} is the other side of another field's relationship "
            "and World Anvil fills it in itself. It follows from "
            f"{source}, so set it there")

    single = wa_templates.Field(field.label, field.key, field.section,
                                field.input.replace(wa_templates.MULTI_MARK, "").strip())
    try:
        return [resolve(single, value, template)]
    except Unresolved:
        pass

    # Each separator in turn, and the first failure is the one reported. A
    # title can hold one of them itself — "Druids/Druidism" — so a row listing
    # it beside another is written with ";", and splitting on "/" first failed
    # before ";" was ever tried.
    first_failure: Unresolved | None = None
    for sep in SEPARATORS:
        if sep not in value:
            continue
        parts = [p.strip() for p in value.split(sep) if p.strip()]
        if len(parts) < 2:
            continue
        found = []
        try:
            for part in parts:
                try:
                    found.append(resolve(single, part, template))
                except Unresolved as exc:
                    raise Unresolved(f"{part!r}: {exc}") from exc
        except Unresolved as exc:
            first_failure = first_failure or exc
            continue
        return found
    if first_failure is not None:
        raise first_failure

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


def _match_key(label: str, available: dict[str, str]) -> str | None:
    """Find the World Anvil key a Vital Statistics label names.

    Matched loosely on case and spacing, because the hand-written blocks predate
    World Anvil and spell things their own way: "Location under" against
    "Location Under". A label that names nothing is left for a person; guessing
    which field the author meant is how the wrong value ends up published.
    """
    want = re.sub(r"[^a-z0-9]", "", label.lower())
    for candidate, key in available.items():
        if re.sub(r"[^a-z0-9]", "", candidate.lower()) == want:
            return key
    return None


def sidebar_values(canon_path: pathlib.Path,
                   template: str) -> tuple[dict[str, str], list[str], list[str]]:
    """-> (values to send, labels naming a link field, labels naming nothing).

    The three outcomes are different problems. A value whose label names a text
    field can be published. One naming a link field cannot: World Anvil wants an
    article id there, and a title string would replace a working link with text
    that only resembles one. One naming nothing at all is a label the author
    wrote before this world was on World Anvil, and where it belongs is theirs
    to decide.
    """
    plan = sidebar_plan(canon_path, template)
    return (plan["text"], [row["label"] for row in plan["links"]], plan["unknown"])


def sidebar_rows(canon_path: pathlib.Path) -> list[tuple[str, str]]:
    """The Vital Statistics block as label/value pairs, in file order."""
    rows = W.split_sections(canon_path.read_text(encoding="utf-8")).get("Vital Statistics", "")
    out = []
    for line in rows.split("\n"):
        line = line.strip()
        if not line.startswith("- **") or ":**" not in line:
            continue
        label, _, value = line[4:].partition(":**")
        if value.strip():
            out.append((label.strip(), value.strip()))
    return out


def cleared_rows(canon_path: pathlib.Path) -> list[str]:
    """Labels of Vital Statistics rows written with nothing after them.

    A row left empty says the field is empty, and a push clears it on World
    Anvil, the way an empty body heading clears a body field. A row taken out
    says nothing about the field, so the site keeps what it holds: removing
    Tai Tzu-Lan's rows changed nothing on the article, and there was no way
    to say a value should go.
    """
    rows = W.split_sections(canon_path.read_text(encoding="utf-8")).get("Vital Statistics", "")
    out = []
    for line in rows.split("\n"):
        line = line.strip()
        if not line.startswith("- **") or ":**" not in line:
            continue
        label, _, value = line[4:].partition(":**")
        if label.strip() and not value.strip():
            out.append(label.strip())
    return out


def sent_clears(canon_path: pathlib.Path, template: str) -> list[str]:
    """The emptied rows a push sends as a clear, by label.

    Once a push has the site agreeing they are empty, these rows have done
    their work and are taken out of the file. An emptied row naming nothing,
    or one of the composed panel's, sends nothing of its own and is left.
    """
    plan = sidebar_plan(canon_path, template)
    textual = {**wa_templates.publishable_header(template),
               **wa_templates.publishable_sidebar(template)}
    clearing = {row["label"] for row in plan["links"] if row.get("clear")}
    return [label for label in cleared_rows(canon_path)
            if label in clearing
            or (_match_key(label, textual) and plan["text"].get(_match_key(label, textual)) == "")]


# Rows that name no World Anvil field on any template and have nowhere else to
# go. They are composed into the open-ended sidebar block instead, in the shape
# the author already used by hand: `[b]Symbol:[/b] A ring of ...`.
#
# Deliberately short. A row whose label does have a home — Government belongs to
# Government System, Language to Official Languages, a ruler to Leader — is left
# reported rather than swept into a text block, because hiding it there would
# make it look handled while the real field stayed empty.
PANEL_LABELS = ("Population", "Symbol", "Religious makeup", "Local currency",
                "Personality Type", "Favorite Color(s)")

# World Anvil's own line break, twice, so a blank line sits between rows. One
# of them runs the rows together, where every field the sidebar renders itself
# is given a gap, and the block sits among those fields.
PANEL_BREAK = "\n\n"
PANEL_BREAKS = ("\n\n", "[br][br]", "[br]")


REPO = HERE.parent


@functools.lru_cache(maxsize=1)
def _panel_labels_in_use() -> dict[str, frozenset[str]]:
    """Which panel labels each template's articles actually carry.

    A composed label belongs to a kind of article, and nothing in a template
    says which. Population, Symbol and Religious makeup describe a nation or a
    city; on a Person they are noise. The corpus is the evidence for which is
    which, so it is read rather than guessed at, and a label offered nowhere
    today becomes offered as soon as one article uses it.
    """
    out: dict[str, set[str]] = {}
    for canon in REPO.glob("*/*/*/canon.md"):
        try:
            text = canon.read_text(encoding="utf-8")
        except OSError:
            continue
        template = ""
        for line in text.split("\n"):
            if line.startswith("wa_template:"):
                template = line.split(":", 1)[1].strip().lower()
                break
            if line.startswith("## "):
                break
        if not template:
            continue
        for label, _ in sidebar_rows(canon):
            if label in PANEL_LABELS:
                out.setdefault(template, set()).add(label)
    return {name: frozenset(labels) for name, labels in out.items()}


def composed_labels(template: str) -> list[str]:
    """The panel labels this template composes rather than publishes as a field.

    Settlement has a Population field of its own, so Rivermouth's Population
    publishes properly and only its Local currency composes; an Organization is
    the other way round. A template with no open-ended panel composes nothing,
    since there is nowhere for the text to go.
    """
    if not wa_templates.panel_field(template):
        return []
    have = {f.label for f in wa_templates.fields(template, "sidebar")}
    have |= set(wa_templates.publishable_header(template))
    lookup = {h: h for h in have}
    return [label for label in PANEL_LABELS if not _match_key(label, lookup)]


def compose_panel(rows: list[tuple[str, str]], template: str) -> tuple[str, list[str]]:
    """-> (block text, the labels that went into it)."""
    composed = composed_labels(template)
    lines, used = [], []
    for label, value in rows:
        if label in composed:
            lines.append(f"[b]{label}:[/b] {W.md_to_bb(value)}")
            used.append(label)
    return PANEL_BREAK.join(lines), used


def panel_is_composed(text: str) -> bool:
    """Whether a live block holds only lines of the shape this tool writes.

    A block carrying an image, an article block or prose was written by hand and
    is never overwritten: the author put something there this tool cannot
    reproduce, and composing over it would throw it away.
    """
    stripped = text or ""
    for mark in PANEL_BREAKS:
        stripped = stripped.replace(mark, "\n")
    # An empty alignment wrapper is what the editor leaves in a block nobody
    # has typed in. Alex Girard's Sidebar Bottom gained one from a visit, and
    # counting that as somebody's work would block the rows for good.
    stripped = re.sub(r"\[(\w+)\]\s*\[/\1\]", "", stripped).strip()
    if not stripped:
        return True
    return all(re.match(r"^\[b\][^\[]+:\[/b\]\s*\S", line.strip())
               for line in stripped.split("\n") if line.strip())


def sidebar_plan(canon_path: pathlib.Path, template: str) -> dict:
    """What the Vital Statistics block holds, sorted by what can be done with it.

    Worked out once per file per save. Building a plan resolves every link row
    against the whole world index, and it was built twice for every entity on
    every listing — once inside `local_fields`, once beside it — which was most
    of what the article list cost. The reading is keyed by the file's own
    timestamp and size, so a saved file is read again and nothing else is.

    Callers write their own findings into the plan they get back, so each gets
    a copy of its own.
    """
    try:
        stat = canon_path.stat()
    except OSError:
        return _build_plan(canon_path, template)
    plan = _plan_at(str(canon_path), template, stat.st_mtime_ns, stat.st_size)
    return copy.deepcopy(plan)


@functools.lru_cache(maxsize=512)
def _plan_at(path: str, template: str, _mtime: int, _size: int) -> dict:
    return _build_plan(pathlib.Path(path), template)


def _build_plan(canon_path: pathlib.Path, template: str) -> dict:
    """What the Vital Statistics block holds, sorted by what can be done with it.

    The three outcomes are different problems. A value whose label names a text
    or drop-down field can be published as it stands. One naming a link field
    has to be resolved to an article id first, and each such row carries either
    the link it resolved to or the reason it did not. One naming nothing at all
    is a label the author wrote before this world was on World Anvil, and where
    it belongs is theirs to decide.

    `text` is ready to send as it stands, `links` carry either the article they
    resolved to or the reason they did not, `unknown` names nothing this tool
    can fill, and `warnings` flag a drop-down value the rest of the world does
    not use — World Anvil stores those unchecked, so nothing else catches a typo.
    """
    # The Character naming fields sit in the header rather than the sidebar, but
    # a Vital Statistics row is where an author writes them, so they are matched
    # from the same block.
    textual = {**wa_templates.publishable_header(template),
               **wa_templates.publishable_sidebar(template)}
    linkable = wa_templates.sidebar_links(template)
    choices = {f.key: f for f in wa_templates.fields(template, "sidebar") if f.is_choice}
    switches = wa_templates.switch_keys(template)

    found: dict[str, str] = {}
    links: list[dict] = []
    unknown: list[str] = []
    warnings: list[dict] = []
    for label, value in sidebar_rows(canon_path):
        key = _match_key(label, textual)
        if key:
            if key in switches:
                # Yes or No, held as the text a live true or false reads as.
                said = wa_templates.switch_text(value)
                if said is None:
                    warnings.append({"label": label, "key": key, "value": value,
                                     "note": "a switch takes Yes or No",
                                     "severity": "refuse"})
                    continue
                found[key] = said
                continue
            if key in choices:
                severity, note, value = choice_problem(template, key, value)
                if note:
                    warnings.append({"label": label, "key": key, "value": value,
                                     "note": note, "severity": severity})
                # A refused value is left out of `text` entirely, so no caller
                # can send it by reaching past the warning.
                if severity == "refuse":
                    continue
            found[key] = W.md_to_bb(value)
            continue
        link_label = _match_key(label, {k: k for k in linkable})
        if link_label:
            field = linkable[link_label]
            row = {"label": label, "key": field.key, "value": value,
                   "wants": field.link_class, "multi": field.is_multi}
            try:
                if field.is_multi:
                    row["targets"] = resolve_many(field, value, template)
                else:
                    row["target"] = resolve(field, value, template)
            except Unresolved as exc:
                row["problem"] = str(exc)
            links.append(row)
            continue
        # Either a field this tool cannot fill — an image, a panel slot — or a
        # label naming nothing in the template at all. Both are the author's.
        unknown.append(label)

    # Rows left empty clear their field. A label naming nothing, or a row of the
    # composed panel, has no field of its own to clear: the panel is composed
    # again without it. A field World Anvil fills from the other side cannot be
    # written from here, cleared or not.
    for label in cleared_rows(canon_path):
        key = _match_key(label, textual)
        if key:
            found.setdefault(key, "")
            continue
        link_label = _match_key(label, {k: k for k in linkable})
        if link_label and not filled_from(linkable[link_label], template):
            field = linkable[link_label]
            if any(row["key"] == field.key for row in links):
                continue
            links.append({"label": label, "key": field.key, "value": "",
                          "wants": field.link_class, "multi": field.is_multi,
                          "clear": True})

    # An author who has written the block themselves owns it. Composing over
    # their text would throw it away, and claiming their rows were placed when
    # they were not would hide work still to do.
    field = wa_templates.panel_field(template)
    written = ""
    if field:
        written = W.split_sections(canon_path.read_text(encoding="utf-8")).get(
            field.label, "").strip()

    panel_text, composed = compose_panel(sidebar_rows(canon_path), template)
    panel = None
    if composed and field and not written:
        panel = {"key": wa_templates.panel_key(template), "text": panel_text,
                 "rows": composed, "label": field.label}
    else:
        composed = []
    unknown = [u for u in unknown if u not in composed]

    return {"text": found, "links": links, "unknown": unknown,
            "warnings": warnings, "panel": panel}


def field_choices(template: str) -> list[dict]:
    """Every sidebar label this template offers, and what each one accepts.

    `options` is a closed list where one exists: the drop-down's own options
    for a choicesList field, the types the editor offers for a Type field, and
    the articles of the right class for a link field. Empty means free text.

    `order` is where the value appears on the published article, reading down:
    the header carries the naming fields, then Sidebar Panel Top holds the
    composed rows, then the template's own short fields in editor order. It is
    what the editor's sort button puts the rows into.

    Link candidates come from the cached world, so an article written since the
    last fetch will not appear. The label still takes what is typed; resolution
    at push time is what decides whether it names something.
    """
    out = []
    for field in wa_templates.fields(template, "sidebar"):
        if field.key.startswith(("sidepanel", "sidebar")):
            continue
        # An image, or the far side of a relationship another article owns.
        # Neither takes a typed value, so a row naming one goes nowhere, and
        # sidebar_plan already reports it as naming nothing.
        if field.kind == "other":
            continue
        # In the reference for the record only: the editor does not show it and
        # the API has never returned it, so nothing could reach it.
        if not field.offered:
            continue
        row = {"label": field.label, "key": field.key, "kind": field.kind,
               "multi": field.is_multi, "options": [], "closed": False,
               "composed": False, "offered": True,
               "order": 3000 + len(out),
               # The editor's own prompt for the field, shown under the row
               # while it is being edited, the way the editor shows it.
               "hint": wa_templates.hint(template, field.key),
               # Filled in from the other article's side and refused here, so
               # it is recognised on a row that has it and not suggested.
               "inverse": filled_from(field, template)}
        if row["inverse"]:
            row["offered"] = False

        if field.kind == "switch":
            # Offered as a drop-down of its two settings, the way any closed
            # list is.
            row.update(kind="choice", closed=True,
                       options=[wa_templates.SWITCH_ON, wa_templates.SWITCH_OFF])
        elif field.kind == "choice":
            entry = _choice_lists().get(f"{template.lower()}.{field.key}") or {}
            row["options"] = list(entry.get("options") or [])
            row["closed"] = bool(entry.get("complete"))
        elif field.link_class:
            captured = _choice_free_types().get(f"{template.lower()}.{field.key}")
            if captured:
                row["options"] = sorted(captured.get("options") or {})
                row["closed"] = bool(captured.get("complete"))
            else:
                accepted = set(_accepts(field.link_class))
                row["options"] = sorted(
                    {found["title"] for (cls, _), rows in _index().items()
                     if cls in accepted for found in rows})
        out.append(row)

    for index, (label, key) in enumerate(
            wa_templates.publishable_header(template).items()):
        out.append({"label": label, "key": key, "kind": "text",
                    "multi": False, "options": [], "closed": False,
                    "composed": False, "offered": True,
                    "order": 1000 + index,
                    "hint": wa_templates.hint(template, key)})

    # Labels with no field of their own that are still published, written into
    # the open-ended panel as a line of their own. Every one is listed, so a row
    # already using it is recognised rather than flagged as naming nothing, but
    # only the ones this kind of article actually carries are offered: a Person
    # has no Population, and a drop-down that says otherwise is wrong.
    in_use = _panel_labels_in_use().get(template.lower(), frozenset())
    for index, label in enumerate(composed_labels(template)):
        out.append({"label": label, "key": wa_templates.panel_key(template), "kind": "text",
                    "multi": False, "options": [], "closed": False,
                    "composed": True, "offered": label in in_use,
                    "order": 2000 + index,
                    # No field of its own, so World Anvil has no prompt for it.
                    "hint": ""})
    return sorted(out, key=lambda r: r["label"])
