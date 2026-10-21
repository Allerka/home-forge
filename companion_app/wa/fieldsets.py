"""Template fields set aside for a kind of article, because that kind never uses them.

A template serves several kinds of article. Organization is a nation, a guild
and a faith; Character is a king and would be a god; Species is a basilisk and
would be a people. Each kind leaves a share of the template's fields empty on
purpose, and listing those beside the ones it does use buries the useful ones.

So the editor sets them aside: a field here is not listed among the empty
fields, not offered as a sidebar row, and not counted as a gap on the to-do
page. It is never hidden once it holds text, and the editor's "Every field"
switch brings the whole template back. Nothing here changes what is published.

The kind is the article's entity-type folder, the last part of `meridia/persons`
or `starverse/persons`, so both eras share one set. A folder not named here
sets nothing aside.

World Anvil's editor can hide fields too, but that setting is not in the API:
neither the world nor an article returns it, at any granularity. It is set on
the site by hand, and this table is the list to set it from.

Labels are the registry's, from docs/TEMPLATES.md. `selftest.py` checks every
one names a field of the template given beside it, so a renamed field cannot
quietly stop being set aside.
"""

from __future__ import annotations

# Character's divine group. Every Character article carries it, and it stays
# empty for a mortal. The corpus has no deity yet.
_DIVINE = ("Divine Domains", "Artifacts", "Holy Books & Codes", "Divine Symbols & Sigils",
           "Tenets of Faith", "Holidays", "Divine Goals", "Classification")

# Organization's faith fields, the Religion preset's share of the template.
_FAITH = ("Mythology", "Divine Origins", "Cosmological Views", "Tenets of Faith", "Ethics", "Worship",
          "Priesthood", "Granted Divine Powers", "Sects", "Deities", "Divines")

# Organization's Military preset: the fields a formation fills in.
_FORMATION = ("Formation Type", "Training Level", "Veterancy Level")

# Organization's state machinery, which a faith has no use for.
_STATE = ("Military", "Technological and Scientific Level", "Agriculture & Industry",
          "Trade & Transport", "Education", "Infrastructure", "Capital", "Head of State",
          "Head of Government", "Government System", "power structure system",
          "Economic System", "Gazetteer", "Official Currency", "Exports", "Imports",
          "Legislative Body", "Judicial Body", "Executive Body", "Official State Religion",
          "Neighboring Geopolitical Organizations", "Contested Locations",
          "Organization Vehicles", "Manufactured Items")

# Species' Civilization and Culture block, written for a sapient people. A
# beast keeps History and Myths and legends from it.
_CULTURE = ("Naming Traditions", "Major Organizations", "Beauty Ideals", "Gender Ideals",
            "Courtship Ideals", "Relationship Ideals", "Attained technological level",
            "Major Language Groups and Dialects", "Common etiquette", "Dress code",
            "Culture and Cultural Heritage", "Common customs and observed traditions",
            "Taboos", "Major historical figures", "Interspecies relations")

# kind -> (template, why, labels)
ASIDE: dict[str, tuple[str, str, tuple[str, ...]]] = {
    "persons": ("person", "a mortal has no divine domains, artifacts or sigils", _DIVINE),
    "nations": ("organization", "a nation is not a faith or a formation",
                _FAITH + _FORMATION),
    "organizations": ("organization", "a guild or alliance is not a faith or a formation",
                      _FAITH + _FORMATION),
    "religions": ("organization", "a faith holds no territory, treasury or army",
                  _STATE + _FORMATION),
    "dark-host": ("species", "a monster has no courtship, dress code or etiquette",
                    _CULTURE),
}


def kind(folder: str) -> str:
    """The kind of article a folder holds: `meridia/persons` is persons."""
    return folder.rstrip("/").rsplit("/", 1)[-1]


def aside(folder: str, template: str) -> list[str]:
    """The labels set aside for an article in this folder, of this template.

    An article whose template is not the one its folder expects sets nothing
    aside, since the table's labels belong to that one template.
    """
    found = ASIDE.get(kind(folder))
    if not found or found[0].lower() != template.lower():
        return []
    return list(found[2])
