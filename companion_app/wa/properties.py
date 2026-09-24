"""The article's own properties: what it is, not what it says.

An icon and a category are not template fields. They sit in frontmatter, they
travel with a push, and every part of the tool that deals in "what has changed"
has to know about them — the check, the push, the count the bulk page shows, the
hash that decides whether an entity is looked at at all, and the pull that reads
the other way.

That was five places to edit by hand, and adding one property meant remembering
all five. Twice it did not get remembered, and both times the symptom was
silence: a changed icon, then a changed category, each reported as nothing to
publish. So the properties are declared here, once, and those five read this
table instead of holding a list of their own.

**Adding one:** append a `Property` below and give `api/publish.py` the two
lines its `kind` needs — how to read the live value, and what a PATCH wants.
Nothing else needs touching, and `selftest.py` proves it by adding a property at
runtime and asserting every path picks it up.
"""

from __future__ import annotations

import dataclasses


@dataclasses.dataclass(frozen=True)
class Property:
    """One article property, in the three places it is named.

    front   the frontmatter key a person edits
    key     the World Anvil field a PATCH writes
    label   what to call it in front of a person
    kind    how the value is read and sent: see `_metadata_plan`
    limit   longest value the editor's own field accepts, 0 for no limit
    """

    front: str
    key: str
    label: str
    kind: str
    limit: int = 0


# What World Anvil's own Icon field accepts: a free-text box, `maxlength="50"`,
# on both the article editor and the category editor. There is no picker on the
# site and no curated set behind it — the hint points at Font Awesome and RPG
# Awesome and leaves the class to the author.
ICON_MAX = 50

PROPERTIES = (
    Property(front="wa_icon", key="icon", label="icon", kind="text", limit=ICON_MAX),
    Property(front="wa_category", key="category", label="category", kind="category"),
)


def front_keys() -> tuple[str, ...]:
    """The frontmatter keys a push can send. Read at call time, never cached."""
    return tuple(p.front for p in PROPERTIES)


def by_front(key: str) -> Property | None:
    return next((p for p in PROPERTIES if p.front == key), None)
