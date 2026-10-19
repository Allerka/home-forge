"""Link fields World Anvil keeps in pairs, one on each article.

A person's Affiliated Organization and that organization's Notable Members are
one relationship seen from both ends: setting either shows on the other. The
files held neither end of most of them, so a full comparison listed each
relationship twice, once on each article, and asked for a side both times.

Each pair is written as (the end a person sets, the end it shows on). The first
is the field an author reaches for, a person's own ethnicity, a settlement's
owner; the second is the list that gathers them on the other article. A
relationship the files hold neither end of is offered once, on the first.

Read from the saved copies of every article on 19 October 2026: for each link,
whether the article it points at links back, and in which field. The pairs here
link back in every case or all but a handful; one-off matches, such as the
person who is also the organization's Leader, are coincidence and left out.
"""

from __future__ import annotations

PAIRS: tuple[tuple[tuple[str, str], tuple[str, str]], ...] = (
    (("person", "ethnicity"), ("ethnicity", "people")),
    (("person", "otherethnicities"), ("ethnicity", "persons")),
    (("person", "organization"), ("organization", "people")),
    (("person", "vehicle"), ("vehicle", "crew")),
    (("settlement", "parent"), ("location", "children")),
    (("location", "parent"), ("location", "children")),
    (("landmark", "parent"), ("location", "children")),
    (("settlement", "organization"), ("organization", "locations")),
    (("location", "organization"), ("organization", "locations")),
    (("landmark", "organization"), ("organization", "locations")),
    (("settlement", "ethnicities"), ("ethnicity", "locations")),
    (("location", "ethnicities"), ("ethnicity", "locations")),
    (("organization", "ethnicities"), ("ethnicity", "organizations")),
    (("organization", "geographicLocation"), ("location", "includedOrganizations")),
    (("ritual", "organizations"), ("organization", "traditions")),
    (("ritual", "location"), ("location", "rituals")),
    (("ritual", "importantLocations"), ("settlement", "importantTraditions")),
    (("ritual", "importantLocations"), ("location", "importantTraditions")),
    (("species", "relatedOrganizations"), ("organization", "relatedSpecies")),
    (("species", "parents"), ("species", "children")),
    (("ethnicity", "relatedlanguages"), ("language", "ethnicities")),
    (("settlement", "founders"), ("person", "foundedLocations")),
    (("settlement", "additionalRulers"), ("person", "ruledLocations")),
    (("settlement", "person"), ("person", "locations")),
    (("landmark", "person"), ("person", "locations")),
    (("vehicle", "owner"), ("person", "vehicles")),
    (("vehicle", "vehicleLocation"), ("landmark", "vehiclesPresent")),
    # Seen once in the saved copies; World Anvil confirmed it by refusing a
    # write to the organization's end (see INVERSE in wa/sidebar.py).
    (("person", "church"), ("organization", "divines")),
    # The same field on both ends: neither is the one it shows on.
    (("organization", "neighbors"), ("organization", "neighbors")),
)


def _side(template: str, key: str) -> tuple[str, str]:
    return (template.lower(), key)


def paired(template: str, key: str) -> list[tuple[str, str]]:
    """The (template, key) fields at the other end of this one, if any."""
    me = _side(template, key)
    return ([b for a, b in PAIRS if a == me] + [a for a, b in PAIRS if b == me and a != me])


def shows_on(template: str, key: str) -> bool:
    """Whether this field is the end a relationship shows on, not the end
    set: an organization's Notable Members, an ethnicity's people."""
    me = _side(template, key)
    return any(b == me and a != me for a, b in PAIRS)


def set_on(template: str, key: str) -> list[tuple[str, str]]:
    """For an end it shows on, the fields that set it, for saying so."""
    me = _side(template, key)
    return [a for a, b in PAIRS if b == me and a != me]
