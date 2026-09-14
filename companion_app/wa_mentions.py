"""Fold World Anvil mentions from a live article back into the local canon.

Mentions are created in the World Anvil editor and exist only on the site. The
corpus treats canon.md as authoritative, so a push would overwrite them. This
carries them the other way: local prose wins, and each mention is re-anchored to
the word it marked on the site.

Anchoring works on a word-level diff between the two copies, so a mention lands
correctly even where the local prose has been revised around it. A mention whose
anchor cannot be found is reported and left alone; it is never guessed at.

Usage:
    python wa_mentions.py <entity> [--write]
"""

from __future__ import annotations

import argparse
import difflib
import json
import pathlib
import re
import sys

HERE = pathlib.Path(__file__).resolve().parent
REPO = HERE.parent
CACHE = HERE / "schemas" / "articles"
sys.path.insert(0, str(REPO / "tools"))

import wa_bbcode as W  # noqa: E402

from wa_bootstrap import bb_to_md  # noqa: E402  handles [li] written inline

MENTION = re.compile(r"@\[([^\]]*)\]\(([a-z]+):([0-9a-f-]{36})\)")

# Canon heading -> API payload key, for the Organization template.
LABEL_TO_KEY = {
    "Structure": "structure", "Culture": "culture", "Public Agenda": "publicAgenda",
    "Assets": "assets", "History": "history", "Disbandment": "disbandment",
    "Demography and Population": "demographics", "Territories": "territory",
    "Military": "military", "Technological Level": "technology",
    "Religion": "religion", "Foreign Relations": "foreignrelations", "Laws": "laws",
    "Agriculture & Industry": "agricultureAndIndustry",
    "Trade & Transport": "tradeAndTransport", "Education": "education",
    "Infrastructure": "infrastructure", "Footnotes": "footnotes",
    "Author Notes": "authornotes",
}

WORD = re.compile(r"\S+")

# Punctuation and markdown emphasis that can sit against a word without being
# part of it. A mention wraps the word itself, so these stay outside it.
EDGE = ".,;:!?()[]{}\"'‘’“”*_—–-"


# A possessive clitic is not part of the name. "Aldwin VIII's decision" links
# the name and leaves the "'s" outside the link as plain text.
CLITIC = re.compile(r"['’]s?$", re.I)


def split_edges(word: str) -> tuple[str, str, str]:
    """-> (leading punctuation, the word itself, trailing clitic and punctuation)."""
    stripped = word.lstrip(EDGE)
    lead = word[: len(word) - len(stripped)]
    body = stripped.rstrip(EDGE)
    trail = stripped[len(body):]
    clitic = CLITIC.search(body)
    if clitic and clitic.start() > 0:
        trail = clitic.group(0) + trail
        body = body[: clitic.start()]
    return lead, body, trail


def core(word: str) -> str:
    return split_edges(word)[1]


def strip_mentions(text: str) -> str:
    return MENTION.sub(lambda m: m.group(1), text)


def site_mentions(text: str) -> list[tuple[int, int, str, str, str]]:
    """-> [(start_word, end_word, display, kind, uuid)] against the stripped text."""
    out = []
    cursor = 0
    plain_parts = []
    found = []
    for m in MENTION.finditer(text):
        plain_parts.append(text[cursor:m.start()])
        found.append((sum(len(p) for p in plain_parts), m.group(1), m.group(2), m.group(3)))
        plain_parts.append(m.group(1))
        cursor = m.end()
    plain_parts.append(text[cursor:])
    plain = "".join(plain_parts)

    starts = [w.start() for w in WORD.finditer(plain)]
    for offset, display, kind, uuid in found:
        try:
            first = next(i for i, s in enumerate(starts) if s >= offset)
        except StopIteration:
            continue
        out.append((first, first + len(display.split()), display, kind, uuid))
    return out


def fold(site_text: str, local_text: str) -> tuple[str, list[str], list[str]]:
    """-> (local text with mentions inserted, placed, unplaced)."""
    plain = strip_mentions(site_text)
    marks = site_mentions(site_text)
    if not marks:
        return local_text, [], []

    site_words = plain.split()
    local_words = local_text.split()
    # Diff on the bare words so punctuation and emphasis do not break alignment.
    matcher = difflib.SequenceMatcher(
        None, [core(w).lower() for w in site_words],
        [core(w).lower() for w in local_words],
        autojunk=False,
    )
    mapping: dict[int, int] = {}
    for i, j, n in matcher.get_matching_blocks():
        for k in range(n):
            mapping[i + k] = j + k

    placed, unplaced = [], []
    placed_by_fallback: set[str] = set()
    edits: list[tuple[int, int, str]] = []
    for start, end, display, kind, uuid in marks:
        target = display.split()
        span = [mapping.get(start + k) for k in range(len(target))]
        ok = (
            all(p is not None for p in span)
            and span == list(range(span[0], span[0] + len(span)))
            and [core(local_words[p]).lower() for p in span]
            == [core(t).lower() for t in target]
        )
        if not ok:
            # The passage was rewritten, so the diff cannot pair this occurrence.
            # Fall back only when the name appears exactly once in the field and
            # is not already claimed: one candidate means no choice to get wrong.
            target_lower = [core(t).lower() for t in target]
            hits = [
                i for i in range(len(local_words) - len(target) + 1)
                if [core(local_words[i + k]).lower() for k in range(len(target))]
                == target_lower
                and not any(lo <= i < hi for lo, hi, _ in edits)
            ]
            if len(hits) != 1:
                unplaced.append(f"{display} ({kind})")
                continue
            span = list(range(hits[0], hits[0] + len(target)))
            placed_by_fallback.add(display)
        lead = split_edges(local_words[span[0]])[0]
        trail = split_edges(local_words[span[-1]])[2]
        inner = display  # the article title, so its capitalisation is kept
        edits.append((
            span[0], span[-1] + 1,
            "%s@[%s](%s:%s)%s" % (lead, inner, kind, uuid, trail),
        ))
        note = " [by name, passage rewritten]" if display in placed_by_fallback else ""
        placed.append(f"{display} ({kind}){note}")

    for lo, hi, replacement in sorted(edits, reverse=True):
        local_words[lo:hi] = [replacement]
    return " ".join(local_words), placed, unplaced


def rewrap(original: str, folded_words: str) -> str:
    """Restore the original line structure after word-level editing."""
    out, cursor = [], 0
    new_words = folded_words.split()
    for line in original.split("\n"):
        count = len(line.split())
        out.append(" ".join(new_words[cursor:cursor + count]) if count else "")
        cursor += count
    return "\n".join(out)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("entity")
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args()

    canon_path = next(REPO.glob("*/*/%s/canon.md" % args.entity), None)
    if canon_path is None:
        sys.exit("no canon.md for entity %r" % args.entity)
    canon = canon_path.read_text(encoding="utf-8")

    wa_id = None
    for line in canon.split("\n"):
        if line.startswith("wa_id:"):
            wa_id = line.split(":", 1)[1].strip()
            break
    if not wa_id:
        # The five nations and Rivermouth predate wa_id in frontmatter.
        import wa_bootstrap as B
        wa_id = next((k for k, v in B.ADOPTED.items() if v.endswith("/" + args.entity)), None)
    if not wa_id:
        sys.exit("no wa_id in frontmatter and no adopted mapping for %r" % args.entity)

    cached = CACHE / ("%s.json" % wa_id)
    if not cached.is_file():
        sys.exit("no cached article for %s; run wa_fetch.py first" % wa_id)
    site = json.loads(cached.read_text(encoding="utf-8"))

    sections = W.split_sections(canon)
    updated = canon
    total_placed, total_unplaced = [], []

    for label, key in LABEL_TO_KEY.items():
        if label not in sections:
            continue
        value = site.get(key)
        if not isinstance(value, str) or "@[" not in value:
            continue
        local_md = sections[label]
        # Idempotent: drop mentions already folded in, then re-anchor from the
        # site, so a re-run after the site changes replaces rather than nests.
        bare = strip_mentions(local_md)
        folded, placed, unplaced = fold(bb_to_md(value), bare)
        total_placed += ["%s / %s" % (label, p) for p in placed]
        total_unplaced += ["%s / %s" % (label, u) for u in unplaced]
        if placed:
            updated = updated.replace(local_md, rewrap(bare, folded), 1)

    print("%d mention(s) anchored:" % len(total_placed))
    for item in total_placed:
        print("  " + item)
    if total_unplaced:
        print("\n%d could not be anchored and were left alone:" % len(total_unplaced))
        for item in total_unplaced:
            print("  " + item)

    if not args.write:
        print("\nDry run. Pass --write to update %s" % canon_path.relative_to(REPO))
        return
    canon_path.write_text(updated, encoding="utf-8", newline="\n")
    print("\nwrote %s" % canon_path.relative_to(REPO))


if __name__ == "__main__":
    main()
