"""Generate World Anvil mentions in a local canon file.

Matches article titles in the prose and wraps them as `@[Title](kind:uuid)`.

Rules:

- One link per target per article, at its first occurrence, reading fields in
  document order. This is the rule the author asked for.
- Longest title wins, so "Lucilia Norland" is never broken up into "Norland".
- A title held by more than one article is never linked. "Norland" is both a
  nation and its founder, and nothing in the text says which is meant, so the
  ambiguity is reported for a human to resolve.
- Text already inside a mention is left alone, so a re-run adds without nesting.
- Author Notes and Footnotes are skipped. The first does not display and the
  second holds titles of works.

Dry run by default.

Usage:
    python wa_autolink.py <entity> [entity ...] [--write] [--verbose]
"""

from __future__ import annotations

import argparse
import collections
import json
import pathlib
import re
import sys

HERE = pathlib.Path(__file__).resolve().parent.parent
REPO = HERE.parent
CACHE = HERE / "schemas" / "articles"
sys.path.insert(0, str(REPO / "tools"))

import wa_bbcode as W  # noqa: E402

from wa import titles as wa_titles  # noqa: E402
from wa.mentions import LABEL_TO_KEY  # noqa: E402

# wa.mentions.MENTION keeps its kind group lower-case; templateType can be
# camelCase, so everything here matches with this one.
MENTION_FULL = re.compile(r"@\[([^\]]*)\]\(([A-Za-z]+):([0-9a-f-]{36})\)")

# Author Notes does not display; Footnotes holds titles of works.
SKIP_FIELDS = {"Author's Notes", "Footnotes"}

# World Anvil's own onboarding articles are not corpus content.
SKIP_TITLES = {
    "how to stage your world", "introduction to the atlas",
    "introduction to the encyclopedia", "welcome to world anvil - read me first",
}


# Where one title is held by several articles, which kind the prose usually
# means. Norland is both the nation and its founder, and the nation is referenced
# far more often. The other reading still has to be linked by hand, which is what
# the Norland article itself does for the founder.
PREFERRED = {"norland": "organization"}


def build_index() -> tuple[dict[str, tuple[str, str]], dict[str, int]]:
    """-> ({lowercase title: (title, kind:uuid)}, {lowercase title: article count}).

    A title with a PREFERRED kind resolves to that article and counts as one, so
    it links like any unambiguous name.
    """
    candidates: dict[str, list[tuple[str, str, str]]] = collections.defaultdict(list)
    listed, listed_at = wa_titles.load(), wa_titles.read_at()
    for path in sorted(CACHE.glob("*.json")):
        article = json.loads(path.read_text(encoding="utf-8"))
        title = _title(article, path, listed, listed_at)
        kind = article.get("templateType") or ""
        if not title or not kind or title.lower() in SKIP_TITLES:
            continue
        candidates[title.lower()].append((title, kind, article["id"]))

    counts: collections.Counter = collections.Counter()
    entries: dict[str, tuple[str, str]] = {}
    for lowered, found in candidates.items():
        preferred = PREFERRED.get(lowered)
        if preferred and len(found) > 1:
            picked = [c for c in found if c[1] == preferred]
            if len(picked) == 1:
                found = picked
        counts[lowered] = len(found)
        title, kind, article_id = found[0]
        entries[lowered] = (title, f"{kind}:{article_id}")
    return entries, counts


ARTICLES = {"the", "a", "an"}

# The "The" a title opens with, which a link leaves to the prose.
LEADING_THE = re.compile(r"the\s+", re.I)


def capitalised(matched: str) -> bool:
    """Whether the prose capitalises the name, ignoring a leading article."""
    for word in matched.split():
        if word.lower() in ARTICLES:
            continue
        return word[:1].isupper()
    return False


def short_forms(index) -> set[str]:
    """Titles that are also part of a longer article's title.

    "Akira" is an article in its own right and also the last word of "Wei Li
    Akira". A bare "Akira" in the Sunhold article is the emperor, so linking it
    to the other person would be wrong. Nothing in the text settles which is
    meant, so these are reported instead of linked. The same goes for "Adrian"
    against Adrian I through IV.

    Only titles of the same template count. "Norlish" the ethnicity sits inside
    "Norlish Wedding" the tradition, but those are different kinds of thing and
    the prose means the ethnicity; an actual occurrence of the longer phrase is
    already protected where it appears.
    """
    out = set()
    for lowered, (title, target) in index.items():
        kind = target.split(":", 1)[0]
        pattern = re.compile(r"\b%s\b" % re.escape(title), re.I)
        for other_title, other_target in index.values():
            if other_title == title or other_target.split(":", 1)[0] != kind:
                continue
            if pattern.search(other_title):
                out.add(lowered)
                break
    return out


def protected_spans(text: str) -> list[tuple[int, int]]:
    # The full pattern: a militaryConflict link went unseen under the
    # lower-case one, and a run wrapped it in a second link of its own.
    return [(m.start(), m.end()) for m in MENTION_FULL.finditer(text)]


def longer_title_spans(text: str, index) -> list[tuple[int, int, str]]:
    """Every occurrence of every indexed title, linked or not.

    A shorter name sitting inside a longer one must not be linked on its own.
    "Wei Li Akira" appears repeatedly in the Sunhold articles, and only the first
    gets a link; without this the bare "Akira" in a later one would be linked to
    a different person of that name.
    """
    found = []
    for lowered, (title, _) in index.items():
        for m in re.finditer(r"\b%s\b" % re.escape(title), text, re.I):
            found.append((m.start(), m.end(), lowered))
    return found


SHORT_FORMS: set[str] = set()


def link_field(text: str, index, counts, used: set[str], ambiguous: set[str]):
    """-> (new text, [(title, target)] linked in this field)."""
    spans = protected_spans(text)
    occurrences = longer_title_spans(text, index)
    edits: list[tuple[int, int, str, str, str]] = []

    # Longest title first so a longer name is never broken up by a shorter one.
    for lowered in sorted(index, key=len, reverse=True):
        if lowered in used:
            continue
        if counts[lowered] > 1 or lowered in SHORT_FORMS:
            ambiguous.add(lowered)
            continue
        title, target = index[lowered]
        pattern = re.compile(r"\b%s\b" % re.escape(title), re.I)
        for match in pattern.finditer(text):
            start, end = match.span()
            if any(s < end and start < e for s, e in spans):
                continue
            # Skip a name that is part of a longer name here, linked or not.
            if any(s <= start and end <= e and other != lowered
                   for s, e, other in occurrences):
                continue
            # The prose has to capitalise the name. "extend human knowledge" is
            # the common noun, not the Human species article, and "a king and
            # queen" is not the King title. A leading article does not count, so
            # "the Bastion Wars" still links on Bastion.
            if not capitalised(match.group(0)):
                continue
            # The title's own "The" stays in the prose, outside the link.
            article = LEADING_THE.match(match.group(0)) if lowered.startswith("the ") else None
            if article:
                start += article.end()
                title = untitled(title)
            edits.append((start, end, title, target, match.group(0)))
            spans.append((start, end))
            used.add(lowered)
            break

    linked = [(t, tgt) for _, _, t, tgt, _ in sorted(edits)]
    for start, end, title, target, _ in sorted(edits, reverse=True):
        text = text[:start] + "@[%s](%s)" % (title, target) + text[end:]
    return text, linked



# Vital Statistics feeds the sidebar, whose link fields World Anvil fills in
# itself. Those do not count against the one-link-per-target rule and are never
# touched here.
SIDEBAR_SECTION = "Vital Statistics"


def dedupe(entity: str, write: bool) -> list[str]:
    """Unwrap every mention of a target after the first, in document order.

    One link per target per article is the rule. A repeat adds nothing for the
    reader and clutters the prose, so later ones become plain text again.
    """
    canon_path = next(REPO.glob("*/*/%s/canon.md" % entity), None)
    if canon_path is None:
        return []
    canon = canon_path.read_text(encoding="utf-8")
    seen: set[str] = set()
    removed: list[str] = []
    updated = canon

    for label, body in W.split_sections(canon).items():
        if label == SIDEBAR_SECTION or "@[" not in body:
            continue

        def keep_first(match: re.Match) -> str:
            uuid = match.group(3)
            if uuid in seen:
                removed.append("%s / %s" % (label, match.group(1)))
                return match.group(1)
            seen.add(uuid)
            return match.group(0)

        new = MENTION_FULL.sub(keep_first, body)
        if new != body:
            updated = updated.replace(body, new, 1)

    if write and removed:
        canon_path.write_text(updated, encoding="utf-8", newline="\n")
    return removed


def process(entity: str, index, counts, write: bool, verbose: bool) -> int:
    canon_path = next(REPO.glob("*/*/%s/canon.md" % entity), None)
    if canon_path is None:
        print("  no canon.md for %r" % entity)
        return 0
    canon = canon_path.read_text(encoding="utf-8")
    sections = W.split_sections(canon)

    used: set[str] = set()
    ambiguous: set[str] = set()
    # Already-linked targets count as used, so a re-run does not add a second.
    for existing in MENTION_FULL.finditer(canon):
        used.add(existing.group(1).lower())

    updated = canon
    total = 0
    for label in LABEL_TO_KEY:
        if label in SKIP_FIELDS or label not in sections:
            continue
        original = sections[label]
        if not original.strip():
            continue
        new, linked = link_field(original, index, counts, used, ambiguous)
        if not linked:
            continue
        total += len(linked)
        updated = updated.replace(original, new, 1)
        if verbose:
            print("    %s: %s" % (label, ", ".join(t for t, _ in linked)))

    print("  %-10s %2d link(s)" % (entity, total))
    if ambiguous and verbose:
        print("    ambiguous, not linked: %s" % ", ".join(sorted(ambiguous)))
    if write and total:
        canon_path.write_text(updated, encoding="utf-8", newline="\n")
    return total


# ---------------------------------------------------------------------------
# Proposing links for the editor, and applying the ones accepted
# ---------------------------------------------------------------------------
#
# The command line above links and writes in one go. The editor asks first:
# every candidate is proposed with where it sits and what it would point at,
# the author accepts some, and those are applied to the text the editor holds,
# saved or not. Nothing here writes a file.

CONTEXT = 70          # characters of the sentence shown either side of a name

_INDEX: dict = {}


def _title(article: dict, path: pathlib.Path, listed: dict[str, str],
           listed_at: float) -> str:
    """An article's title now: the world list's, unless this copy is newer.

    The cached article holds the title it had when it was last pushed or pulled,
    so a rename made on the site is in the list and not in the copy. A rename
    pushed from here is the other way round: the push reads the article back
    into the copy, and the list, read up to five minutes earlier, still has the
    old title. Taking the list's every time left Wei Li Zhen offered as "Wei
    Li" after his rename was pushed.
    """
    try:
        newer = path.stat().st_mtime > listed_at
    except OSError:
        newer = False
    if newer:
        return (article.get("title") or listed.get(article.get("id")) or "").strip()
    return (listed.get(article.get("id")) or article.get("title") or "").strip()


def _catalogue() -> dict[str, list[dict]]:
    """Every article on World Anvil by lower-cased title, all that hold it."""
    found: dict[str, list[dict]] = collections.defaultdict(list)
    listed, listed_at = wa_titles.load(), wa_titles.read_at()
    for path in sorted(CACHE.glob("*.json")):
        try:
            article = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        title = _title(article, path, listed, listed_at)
        kind = article.get("templateType") or ""
        if not title or not kind or title.lower() in SKIP_TITLES:
            continue
        found[title.lower()].append(
            {"title": title, "kind": kind, "target": f"{kind}:{article['id']}"})
    for held in found.values():
        _tell_apart(held)
    return dict(found)


# Sidebar rows that hold another name an article goes by.
ALIAS_ROWS = ("Alternative Name(s)", "Alternative Names", "Nickname / Alias")
NUMERAL = re.compile(r"^[IVXLC]+$")

# First words of person titles that are a rank or a call sign, not a given
# name: "Arch-Deacon Tarvin", "Savior Pilot". A rank in capitals ("CPL
# Tiernan") is left out without being listed.
NOT_GIVEN = {"arch-deacon", "savior"}


def _other_names(text: str) -> list[str]:
    """The other names one canon file gives its article, as they would be written.

    Alternative names lose a leading "The", so "the Two-Crowned Nation" in
    running prose still matches. A nickname that starts with "the" is an
    epithet ("the Vicious"), which only names someone after their name, so it
    is left out.
    """
    out = []
    for label in ALIAS_ROWS:
        row = re.search(r"^- \*\*%s:\*\* *(.+)$" % re.escape(label), text, re.M)
        if not row:
            continue
        for part in re.split(r"[;,]", row.group(1)):
            name = part.strip().strip("\"'“”‘’ ").strip()
            if label == "Nickname / Alias" and name.lower().startswith("the "):
                continue
            name = re.sub(r"^the\s+", "", name, flags=re.I).strip().strip("\"'“”‘’ ")
            if name:
                out.append(name)
    return out


def _aliases(found: dict[str, list[dict]]) -> dict[str, list[dict]]:
    """Every article again under the other names it goes by.

    A place renamed, a faith's other name, a nickname, a person's surname
    where no one else has it ("Ashcombe" for Denia Ashcombe), and a person's
    given name ("Eliana" for Eliana I, "Aldwin" for all eight). Each comes back
    marked `alias`, so the editor can show that the link is to an article
    written under another name, and the prose keeps the name it uses. A name
    that is already a title, or the article's own title, is not added.
    """
    from wa import manifest as wa_manifest

    by_id = {c["target"].split(":", 1)[1]: c for held in found.values() for c in held}
    rows = wa_manifest.load()
    aliases: dict[str, list[dict]] = collections.defaultdict(list)

    def add(name: str, base: dict, surname: bool = False, given: str = "") -> None:
        lowered = name.lower()
        if lowered in found or lowered == base["title"].lower():
            return
        if any(c["target"] == base["target"] for c in aliases[lowered]):
            return
        # A given name never joins a name that is already something else's,
        # and nothing else joins a given name.
        if any(bool(c.get("given")) != bool(given) for c in aliases[lowered]):
            return
        entry = {"title": base["title"], "kind": base["kind"],
                 "target": base["target"], "alias": name}
        if surname:
            entry["surname"] = True
        if given:
            # The family name, so "Eliana Norland" is still her and
            # "Eliana Ithiel" is somebody else.
            entry["given"] = given
        aliases[lowered].append(entry)

    texts: dict[str, str] = {}
    for row in rows.values():
        base = by_id.get(row.get("wa_id"))
        if not base or not row.get("path"):
            continue
        try:
            texts[base["target"]] = (REPO / row["path"]).read_text(encoding="utf-8")
        except OSError:
            continue
        for name in _other_names(texts[base["target"]]):
            add(name, base)
        # Someone who married in is written by the name she was born with
        # before the wedding: "Ariel Petrovna" is Ariel I.
        maiden = re.search(r"^- \*\*Maiden Name:\*\* *(\S.*)$", texts[base["target"]], re.M)
        given = re.search(r"^- \*\*Given Name:\*\* *(\S.*)$", texts[base["target"]], re.M)
        if maiden and base["kind"] == "person":
            first = given.group(1).strip() if given else base["title"].split()[0]
            add(f"{first} {maiden.group(1).strip()}", base)

    # Words the corpus writes in lowercase, as ordinary words: "Pilot" in
    # Savior Pilot is a job, not a name.
    # The frontmatter is left out: its slugs are names in lowercase.
    ordinary = {w for text in texts.values()
                for w in re.findall(r"\b[a-z][a-z'-]+\b",
                                    re.sub(r"\A---\n.*?\n---\n", "", text, flags=re.S))}
    _ORDINARY.clear()
    _ORDINARY.update(ordinary)

    # Surnames, where only one person has the name and it is no other
    # article's title: the Family Name row where there is one, and otherwise
    # the last word of the title. Hanyan, Hanshi and Sunholdi names put the
    # family first, so their last word is a given name, and their family name
    # is a clan's ("the Harumi Yan"), so neither is taken.
    surnames: dict[str, list[dict]] = collections.defaultdict(list)
    for held in found.values():
        for c in held:
            if c["kind"] != "person":
                continue
            text = texts.get(c["target"], "")
            family = re.search(r"^- \*\*Family Name:\*\* *(\S.*)$", text, re.M)
            ethnicity = re.search(r"^- \*\*Ethnicity:\*\* *(.*)$", text, re.M)
            category = re.search(r"^wa_category: *(.*)$", text, re.M)
            eastern = re.compile(r"Hanyan|Hanshi|Sunhold")
            words = c["title"].split()
            if (ethnicity and eastern.search(ethnicity.group(1))) or (
                    category and eastern.search(category.group(1))):
                continue
            elif family:
                name = family.group(1).strip()
            elif len(words) >= 2 and not words[-2].endswith("."):
                name = words[-1]
            else:
                continue
            if NUMERAL.match(name) or not name[:1].isupper() or name.lower() in ordinary:
                continue
            surnames[name.lower()].append(c)
    for lowered, held in surnames.items():
        if len(held) == 1:
            name = re.search(re.escape(lowered), held[0]["title"], re.I)
            add(name.group(0) if name else lowered.title(), held[0], surname=True)

    # Given names: "Eliana" for Eliana I. The Given Name row where there is
    # one, and otherwise the first word of a western title. Several people
    # can share one, and then it comes with every one of them as a choice.
    for held in found.values():
        for c in held:
            if c["kind"] != "person":
                continue
            text = texts.get(c["target"], "")
            given = re.search(r"^- \*\*Given Name:\*\* *(\S.*)$", text, re.M)
            family = re.search(r"^- \*\*Family Name:\*\* *(\S.*)$", text, re.M)
            ethnicity = re.search(r"^- \*\*Ethnicity:\*\* *(.*)$", text, re.M)
            category = re.search(r"^wa_category: *(.*)$", text, re.M)
            eastern = re.compile(r"Hanyan|Hanshi|Sunhold")
            words = c["title"].split()
            if given:
                name = given.group(1).strip()
            elif len(words) >= 2 and not words[0].endswith(".") and not (
                    (ethnicity and eastern.search(ethnicity.group(1)))
                    or (category and eastern.search(category.group(1)))):
                name = words[0]
            else:
                continue
            if (" " in name or NUMERAL.match(name) or not name[:1].isupper()
                    or name.lower() in ordinary or (not given and (
                        name.isupper() or name.lower() in NOT_GIVEN))):
                continue
            add(name, c, given=family.group(1).strip() if family else words[-1])
    return dict(aliases)


# Words the corpus writes in lowercase, kept by `_aliases` for `_kin`.
_ORDINARY: set[str] = set()


def _kin(text: str, start: int, end: int, held: dict) -> bool:
    """Whether a surname at this spot names somebody else of the family.

    A surname belongs to a family, and the one person with an article is not
    every Hartwell: "Connor Hartwell" is her husband, "the Millbrook family"
    is all of them, and a list of family names is a list of names. A rank or
    honorific before it ("Lieutenant Grafton") is left for the author, since
    the corpus writes those in lowercase too and cannot tell whose it is.
    """
    if _listed_alone(text, start, end):
        return True
    if re.match(r"\s+famil(y|ies)\b", text[end:], re.I):
        return True
    before = re.search(r"\b([A-Z][\w'-]*)\s+$", text[max(0, start - 40):start])
    if before:
        word = before.group(1)
        given = held["title"].split()[0]
        if word != given and word.lower() not in _ORDINARY:
            return True
    return False


def _listed_alone(text: str, start: int, end: int) -> bool:
    """Whether the name is a list item on its own: a list of names, not a mention."""
    line_start = text.rfind("\n", 0, start) + 1
    line_end = text.find("\n", end)
    line = text[line_start:line_end if line_end >= 0 else len(text)]
    return bool(re.fullmatch(r"\s*[-*]\s*(\*\*)?%s(\*\*)?\s*" % re.escape(text[start:end]),
                             line))


def _named_on(text: str, end: int, held: list[dict]) -> bool:
    """Whether a given name here goes on into a surname none of them has.

    "Eliana Ithiel" is not Eliana I, whose family name is Norland. A numeral
    after it is a title's ("Eliana II"), and one the catalogue lacks is
    somebody else too.
    """
    after = re.match(r"[ \t]+([A-Z][\w'-]*)", text[end:])
    if not after or after.group(1).lower() in _ORDINARY:
        return False
    return after.group(1) not in {c["given"] for c in held}


def _person_details(wa_id: str, rows: dict, lineage: dict) -> list[str]:
    """What tells one person from another of the same name, best first.

    Their years, then their parents, then their category, then the opening
    words of the article. Empty where the file has no such thing.
    """
    slug = next((s for s, r in rows.items() if r.get("wa_id") == wa_id), None)
    path = REPO / rows[slug]["path"] if slug and rows[slug].get("path") else None
    try:
        text = path.read_text(encoding="utf-8") if path else ""
    except OSError:
        text = ""

    def row(label: str) -> str:
        found = re.search(r"^- \*\*%s:\*\* *(.*)$" % re.escape(label), text, re.M)
        return found.group(1).strip() if found else ""

    born, died = row("Year of Birth"), row("Year of Death")
    years = (f"{born}–{died}" if born and died else f"born {born}" if born
             else f"died {died}" if died else "")

    parents = [p.get("title") for p in
               ((lineage.get(slug) or {}).get("parents") or {}).values() if p.get("title")]
    child = {"female": "daughter", "male": "son"}.get(row("Sex").lower(), "child")
    of = f"{child} of {' and '.join(parents)}" if parents else ""

    category = re.search(r"^wa_category: *(.+)$", text, re.M)
    opening = ""
    content = re.search(r"^## Article Content\n+(.+)$", text, re.M)
    if content:
        words = MENTION_FULL.sub(r"\1", content.group(1)).split()
        opening = " ".join(words[:6]) + ("…" if len(words) > 6 else "")
    return [years, of, category.group(1).strip() if category else "", opening]


def _tell_apart(held: list[dict]) -> None:
    """Give people who share a title a detail that says which is which.

    Two people of one title read the same in the link list, the two Felicias
    among them, so each gets the first of their details that differs between
    them all and that every one of them has.
    """
    people = [c for c in held if c["kind"] == "person"]
    if len(people) < 2:
        return
    from wa import lineage as wa_lineage
    from wa import manifest as wa_manifest
    rows = wa_manifest.load()
    lineage = wa_lineage.load().get("people") or {}
    details = [_person_details(c["target"].split(":", 1)[1], rows, lineage) for c in people]
    for level in range(4):
        said = [d[level] for d in details]
        if all(said) and len(set(said)) == len(said):
            for c, detail in zip(people, said):
                c["detail"] = detail
            return


def _index() -> dict:
    """The catalogue and its short forms, worked out again when the cache moves.

    Reading two hundred articles and testing each title against every other is
    a second's work, and the editor asks for it per article, so it is kept
    until a file in the cache changes.
    """
    files = list(CACHE.glob("*.json"))
    try:
        titled = wa_titles.PATH.stat().st_mtime
    except OSError:
        titled = 0
    try:
        # Other names are read from the corpus files the manifest points to,
        # and a publish or a pull that moves one records the manifest too.
        from wa import manifest as wa_manifest
        filed = wa_manifest.MANIFEST.stat().st_mtime
    except OSError:
        filed = 0
    stamp = (len(files), max((f.stat().st_mtime for f in files), default=0), titled, filed)
    if _INDEX.get("stamp") != stamp:
        catalogue = _catalogue()
        # Short forms are worked out from titles alone: another name is matched
        # as written and is never a part of something longer.
        first = {k: (v[0]["title"], v[0]["target"]) for k, v in catalogue.items()}
        catalogue.update(_aliases(catalogue))
        _INDEX.update(stamp=stamp, catalogue=catalogue, short=short_forms(first))
    return _INDEX


def targets() -> list[dict]:
    """Every article a link can go to, for a link typed by hand.

    Titles and other names both, so typing "Southmere City" finds Harborough and
    the link keeps the name typed. People who share a title carry the detail
    that tells them apart. In title order, other names after the titles.
    """
    held = [c for entries in _index()["catalogue"].values() for c in entries]
    return sorted(held, key=lambda c: (bool(c.get("alias")),
                                       (c.get("alias") or c["title"]).lower()))


def _choices(lowered: str, index: dict, own: str) -> list[dict]:
    """Every article a name could mean, other than the article it is in.

    A short form ("Akira") could mean its own article or any longer title of
    the same kind that holds it ("Wei Li Akira"), so those are offered too.
    """
    catalogue = index["catalogue"]

    def other(c: dict) -> bool:
        return not own or not c["target"].endswith(own)

    out = [c for c in catalogue.get(lowered, []) if other(c)]
    if lowered in index["short"]:
        kinds = {c["kind"] for c in catalogue.get(lowered, [])}
        word = re.compile(r"\b%s\b" % re.escape(lowered), re.I)
        for title, held in catalogue.items():
            if title != lowered and word.search(title):
                out += [c for c in held if c["kind"] in kinds and other(c) and c not in out]
    return out


def propose(fields: dict[str, str], every: bool = False, own: str = "") -> list[dict]:
    """Every link the text could take, without changing it.

    `fields` maps each field's label to its text, in the order the article
    reads. With `every` false a name is proposed once, at its first unlinked
    mention, and not at all when the article already links it: the house rule.
    With it true, every capitalised mention not already a link is proposed,
    and the ones after the first are marked as repeats.

    `own` is the article's own World Anvil id, so it never links to itself.

    A name that could mean more than one article comes with `choices` and no
    `target`, for the author to settle, unless one reading is the preferred one
    (`PREFERRED`), which is proposed and can still be changed.
    """
    index = _index()
    catalogue = index["catalogue"]
    linked = {m.group(3) for text in fields.values() for m in MENTION_FULL.finditer(text)}
    options = {lowered: _choices(lowered, index, own) for lowered in catalogue}
    # Another name is searched for as itself; a title as the title.
    patterns = {lowered: re.compile(r"\b%s\b" % re.escape(held[0].get("alias")
                                                         or held[0]["title"]), re.I)
                for lowered, held in catalogue.items()}
    seen: set[str] = set()               # names proposed once already
    out: list[dict] = []

    for label, text in fields.items():
        if label in SKIP_FIELDS or not text.strip():
            continue
        taken = [(m.start(), m.end()) for m in MENTION_FULL.finditer(text)]
        # Every title wherever it falls, so a shorter name inside a longer one
        # is left alone: "Akira" inside "Wei Li Akira" is not a second person.
        occurrences = [(m.start(), m.end(), lowered)
                       for lowered, pattern in patterns.items()
                       for m in pattern.finditer(text)]
        found: list[dict] = []
        # Longest first, so a longer name is never broken up by a shorter one.
        for lowered in sorted(catalogue, key=len, reverse=True):
            choices = options[lowered]
            if not choices or (not every and lowered in seen):
                continue
            # In Aldwin VIII's own article a bare "Aldwin" is him.
            if own and any(c.get("given") and c["target"].endswith(own)
                           for c in catalogue[lowered]):
                continue
            single = len(choices) == 1 and lowered not in index["short"]
            target = choices[0] if single else next(
                (c for c in choices if c["kind"] == PREFERRED.get(lowered)), None)
            already = bool(target and target["target"].split(":", 1)[1] in linked)
            if already and not every:
                continue
            for match in patterns[lowered].finditer(text):
                start, end = match.span()
                # "The Border War" is found whole but linked without its
                # article: the prose's own "the" stays outside, in its own case.
                article = LEADING_THE.match(match.group(0)) if lowered.startswith("the ") else None
                if article:
                    start += article.end()
                if any(s < end and start < e for s, e in taken):
                    continue
                if any(s <= start and end <= e and other != lowered
                       for s, e, other in occurrences):
                    continue
                # "extend human knowledge" is not the Human species, and "a
                # king and queen" is not the King title.
                if not capitalised(match.group(0)):
                    continue
                if single and target.get("surname") and _kin(text, start, end, target):
                    continue
                if choices[0].get("given") and (_named_on(text, end, choices)
                                                or _listed_alone(text, start, end)):
                    continue
                found.append({
                    "id": f"{label}:{start}",
                    "field": label,
                    "start": start,
                    "end": end,
                    "matched": text[start:end],
                    "target": target,
                    "choices": [] if single else choices,
                    "before": text[max(0, start - CONTEXT):start],
                    "after": text[end:end + CONTEXT],
                    # A later mention of a name already proposed or linked.
                    "repeat": lowered in seen or already,
                })
                taken.append((start, end))
                seen.add(lowered)
                if not every:
                    break
        out += sorted(found, key=lambda p: p["start"])
    return out


def mention(matched: str, target: dict) -> str:
    """The tag for one accepted link.

    The display text is the article's own title, so capitalisation follows the
    title, less a leading "The", which the prose keeps outside in its own case:
    "the @[Border War](…)". Where the name written is a short form of the
    title chosen ("Akira" for Wei Li Akira), the prose keeps what it says.
    """
    title = untitled(target["title"])
    shown = title if title.lower() == matched.lower() else matched
    return "@[%s](%s)" % (shown, target["target"])


def untitled(title: str) -> str:
    """A title without the "The" it opens with: what a link to it shows."""
    return title[LEADING_THE.match(title).end():] if LEADING_THE.match(title) else title


def apply(fields: dict[str, str], accepted: list[dict]) -> dict[str, str]:
    """Put the accepted links into the text. -> only the fields that changed.

    Each carries the field, the span, the text it expected there and the
    article chosen. A span whose text no longer matches means the text moved
    since the links were found, and the whole lot is refused rather than
    landing a link in the wrong place.
    """
    by_field: dict[str, list[dict]] = collections.defaultdict(list)
    for link in accepted:
        if link.get("field") not in fields:
            raise ValueError(f"no field called {link.get('field')!r}")
        target = link.get("target") or {}
        if ":" not in str(target.get("target", "")) or not target.get("title"):
            raise ValueError(f"{link.get('matched')!r} has no article chosen")
        by_field[link["field"]].append(link)

    out: dict[str, str] = {}
    for label, links in by_field.items():
        text = fields[label]
        last = len(text)
        for link in sorted(links, key=lambda item: item["start"], reverse=True):
            start, end = int(link["start"]), int(link["end"])
            if text[start:end] != link["matched"]:
                raise ValueError(
                    f"{label} has changed since the links were found; find them again")
            if end > last:
                raise ValueError(f"two links overlap in {label}")
            text = text[:start] + mention(link["matched"], link["target"]) + text[end:]
            last = start
        out[label] = text
    return out


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("entities", nargs="+")
    parser.add_argument("--write", action="store_true")
    parser.add_argument("--verbose", action="store_true")
    parser.add_argument("--dedupe", action="store_true",
                        help="unwrap repeats of a target instead of adding links")
    args = parser.parse_args()

    if args.dedupe:
        total = 0
        for entity in args.entities:
            removed = dedupe(entity, args.write)
            total += len(removed)
            if removed:
                print("  %-12s %d repeat(s): %s" % (entity, len(removed), "; ".join(removed)))
        print("\n%d repeat(s) %s" % (total, "removed" if args.write else "found"))
        if not args.write:
            print("Dry run. Pass --write to apply.")
        return

    index, counts = build_index()
    SHORT_FORMS.update(short_forms(index))
    duplicates = sorted(t for t, n in counts.items() if n > 1)
    print("%d linkable titles" % (len(index) - len(set(duplicates) | SHORT_FORMS)))
    print("  %d held by more than one article: %s"
          % (len(duplicates), ", ".join(duplicates)))
    print("  %d also part of a longer title of the same kind: %s\n"
          % (len(SHORT_FORMS), ", ".join(sorted(SHORT_FORMS))))

    grand = sum(process(e, index, counts, args.write, args.verbose) for e in args.entities)
    print("\n%d link(s) %s" % (grand, "written" if args.write else "proposed"))
    if not args.write:
        print("Dry run. Pass --write to apply.")


if __name__ == "__main__":
    main()
