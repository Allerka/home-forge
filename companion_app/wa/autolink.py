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

from wa.mentions import LABEL_TO_KEY, MENTION  # noqa: E402

# MENTION keeps its kind group lower-case; templateType can be camelCase.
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
    for path in sorted(CACHE.glob("*.json")):
        article = json.loads(path.read_text(encoding="utf-8"))
        title = (article.get("title") or "").strip()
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
    return [(m.start(), m.end()) for m in MENTION.finditer(text)]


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
    for existing in MENTION.finditer(canon):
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
