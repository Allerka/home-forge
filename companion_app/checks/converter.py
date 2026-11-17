"""Markdown to BBCode and back, which is the one lossy place in the tool.

Every published copy is derived from a canon file through this, so a converter
that drops a tag silently rewrites the corpus on the next rebuild. The
guarantee is byte for byte over every entity, and these are the cases that
guarantee is made of.
"""

from __future__ import annotations

import pathlib
import sys

HERE = pathlib.Path(__file__).resolve().parent.parent
REPO = HERE.parent
for path in (str(HERE), str(REPO / "tools")):
    if path not in sys.path:
        sys.path.insert(0, path)

import wa_bbcode as W  # noqa: E402
from api import entities  # noqa: E402

from .report import check, warn  # noqa: E402


def converter_round_trips() -> None:
    print("\nmarkdown and BBCode conversion")
    cases = [
        "[h1]Sources[/h1]",
        "[h4]Deep[/h4]",
        "Intro.\n\n[ol]\n[li]first[/li]\n[li]second[/li]\n[/ol]\nAfter.",
        "Intro.\n\n[ul]\n[li]a[/li]\n[li]b[/li]\n[/ul]\nAfter.",
        "[familytree:430af8eb-5523-4f3e-b0b7-d210778d8428]",
        "Plain [b]bold[/b] and [i]italic[/i].",
        "A mention @[Norland](organization:69b90ae9-8c19-4ba3-b664-87ddde110090) inline.",
        "A possessive @[Aldwin VIII](person:430af8eb-5523-4f3e-b0b7-d210778d8428)'s reign.",
    ]
    bad = [c for c in cases if W.md_to_bb(W.bb_to_md(c)) != c]
    check("every markup case round-trips", not bad, f"{len(bad)} failed")

    glued = "Text.[ul] [li]a[/li] [li]b[/li] [/ul]Tail."
    once = W.md_to_bb(W.bb_to_md(glued))
    check("site-shaped inline lists normalise and settle",
          once == W.md_to_bb(W.bb_to_md(once)))
    # A list in three columns: one list behind a marker in canon, a row of
    # three [col3] on the site, and each side converts into the other unchanged.
    seven = "\n".join(f"- {n}" for n in "ABCDEFG")
    canon = "Intro.\n\n" + W.COLUMNS_MARK + "\n" + seven + "\n\nAfter."
    laid = W.md_to_bb(canon)
    check("a columns list goes out as a row of three columns",
          laid.count("[col3]") == 3 and laid.startswith("Intro.\n\n[row]"), laid[:60])
    check("and its items read down the first column before the next",
          laid.index("[li]C[/li]") < laid.index("[/col3]") < laid.index("[li]D[/li]"))
    check("a columns list comes back as the one list it was",
          W.bb_to_md(laid) == canon, repr(W.bb_to_md(laid))[:80])
    site = ("Intro.[row][col3][ul][li]A[/li][li]B[/li][/ul][/col3]"
            "[col3][ul][li]C[/li][/ul][/col3][/row]After.")
    check("columns run together the way the site stores them still read back",
          W.bb_to_md(site) == "Intro.\n\n" + W.COLUMNS_MARK + "\n- A\n- B\n- C\n\nAfter.",
          repr(W.bb_to_md(site))[:80])
    # A sub-list, indented under its item in canon, goes inside that item on
    # the site; before, it went out as "- " text outside the list.
    nested = "Intro.\n\n- Palace\n    - Walls\n    - Halls\n- Inn\n\n1. One\n    - Aside\n\nAfter."
    sent = W.md_to_bb(nested)
    check("a sub-list goes out inside the item above it",
          "[li]Palace\n[ul]\n[li]Walls[/li]\n[li]Halls[/li]\n[/ul]\n[/li]\n[li]Inn[/li]" in sent
          and "- " not in sent, sent)
    check("and comes back indented under it", W.bb_to_md(sent) == nested,
          repr(W.bb_to_md(sent)))
    stored = "Intro.[ul][li]Palace[ul][li]Walls[/li][/ul][/li][li]Inn[/li][/ul]After."
    check("a nested list run together the way the site stores it still reads back",
          W.bb_to_md(stored).strip() == "Intro.\n\n- Palace\n    - Walls\n- Inn\n\nAfter.",
          repr(W.bb_to_md(stored)))
    check("carriage returns do not survive conversion",
          "\r" not in W.bb_to_md("a\r\nb"))


def converter_handles_the_corpus() -> None:
    """The pieces of the converter the corpus actually leans on."""
    print("\nconverter internals")
    front, body = W.split_frontmatter(
        "---\nentity: x\ntype: nation\n---\n\n# Title\n\n## One\n\nalpha\n")
    check("frontmatter splits off", "entity: x" in front and "## One" in body)

    # The editor and the push read the same file and have to agree about where
    # a field ends. They did not: one stopped at any `---` or `# ` line, the
    # other at neither, so a rule written inside a field showed as half a field
    # and published whole — and the last body field carried the rule and the
    # Footer Fields heading into six live articles.
    from api import entities as ents
    probe = ("---\nentity: probe\nwa_template: organization\n---\n\n"
             "# Probe — Working Source\n\n"
             "## Culture\n\nOne.\n\n---\n\nTwo, after a rule.\n\n"
             "## History\n\nLater.\n\n---\n\n# Footer Fields\n\n"
             "## Footnotes\n\nA source.\n")
    both = W.split_sections(probe)
    span = ents._section_span(probe, "Culture")
    check("a rule inside a field belongs to the field, for both readers",
          probe[span[0]:span[1]].strip() == both["Culture"].strip()
          == "One.\n\n---\n\nTwo, after a rule.",
          repr(both["Culture"].strip()))
    last = ents._section_span(probe, "History")
    check("and the footer marker belongs to neither",
          probe[last[0]:last[1]].strip() == both["History"].strip() == "Later.",
          repr(both["History"].strip()))
    check("while the fields below the marker read normally",
          both["Footnotes"].strip() == "A source.")

    marked = [p.parent.name for p in entities.canon_paths()
              for value in W.split_sections(p.read_text(encoding="utf-8")).values()
              if "# Footer Fields" in value]
    warn("no field in the corpus carries the marker", not marked,
          ", ".join(sorted(set(marked))))

    sections = W.split_sections("# T\n\n## One\n\nalpha\n\n## Two\n\nbeta\n")
    check("sections split on their headings",
          sections.get("One", "").strip() == "alpha"
          and sections.get("Two", "").strip() == "beta",
          str(sorted(sections)))

    # A list is followed by a blank line in markdown and none in BBCode; both
    # directions have to agree or every rebuild reflows the file.
    md = "Intro.\n\n- a\n- b\n\nAfter."
    bb = W.md_to_bb(md)
    check("a list loses its trailing blank line on the way out",
          "[/ul]After." in bb.replace("\n", ""), bb[-40:])
    check("and gets it back on the way in", W.md_to_bb(W.bb_to_md(bb)) == bb)

    md = "He ||dies in the end||.\n\n||Two\n\nparagraphs.||"
    bb = W.md_to_bb(md)
    check("a ||spoiler|| goes out as a spoiler tag",
          "He [spoiler]dies in the end[/spoiler]." in bb
          and "[spoiler]Two\n\nparagraphs.[/spoiler]" in bb, bb)
    check("and comes back as pipes", W.bb_to_md(bb) == md, W.bb_to_md(bb))

    for level, hashes in ((1, "###"), (2, "####"), (3, "#####"), (4, "######")):
        tag = f"[h{level}]Deep[/h{level}]"
        check(f"h{level} maps to {hashes}",
              W.bb_to_md(tag).strip() == f"{hashes} Deep", W.bb_to_md(tag))


def converter_internals_hold() -> None:
    print("\nconverter pieces")
    check("bold and italic go out as tags",
          W.inline_to_bb("**bold** and *thin*") == "[b]bold[/b] and [i]thin[/i]",
          W.inline_to_bb("**bold** and *thin*"))
    check("and come back as asterisks",
          W.inline_to_md("[b]bold[/b] and [i]thin[/i]") == "**bold** and *thin*")
    check("nested emphasis closes in the right order",
          W.inline_to_bb("**bold *and* more**")
          == "[b]bold [i]and[/i] more[/b]",
          W.inline_to_bb("**bold *and* more**"))

    glued = "[ul][li]a[/li][li]b[/li][/ul]"
    check("the site's run-together lists get their own lines",
          W.split_inline_lists(glued).count("\n") >= 3,
          repr(W.split_inline_lists(glued)))

    check("a field heading is a field", W.is_field("Culture"))
    check("Vital Statistics is not published", not W.is_field("Vital Statistics"))
    check("Supplementary Detail is not published",
          not W.is_field("Supplementary Detail"))


def the_converter_on_invented_input() -> None:
    """Markup the corpus has not happened to contain yet.

    Every conversion check above is a case somebody thought of. These are
    built instead — the same shapes in orders nobody wrote — and asked to
    settle: converting twice has to give what converting once gave, and no tag
    may appear that was not there to begin with.
    """
    print("\nthe converter, on invented input")
    import random
    import re

    pieces = [
        "Plain text.",
        "[b]bold[/b]",
        "[i]italic[/i]",
        "[b]bold with [i]italic[/i] inside[/b]",
        "[ul]\n[li]one[/li]\n[li]two[/li]\n[/ul]",
        "[ol]\n[li]first[/li]\n[li]second[/li]\n[/ol]",
        "[h1]A heading[/h1]",
        "[h4]A small heading[/h4]",
        "@[Norland](organization:69b90ae9-8c19-4ba3-b664-87ddde110090)",
        "@[Aldwin VIII](person:430af8eb-5523-4f3e-b0b7-d210778d8428)'s reign",
        "[familytree:430af8eb-5523-4f3e-b0b7-d210778d8428]",
        "A line with — an em dash and a 'quote'.",
        "Numbers 1066 and symbols & < > in text.",
    ]

    settled, tags_gained, text_lost = 0, [], []
    shuffle = random.Random(20260921)   # fixed, so a failure can be repeated
    for _ in range(300):
        body = "\n\n".join(shuffle.sample(pieces, shuffle.randint(1, 5)))
        once = W.md_to_bb(W.bb_to_md(body))
        twice = W.md_to_bb(W.bb_to_md(once))
        if once != twice:
            settled += 0
            text_lost.append(repr(body[:60]))
            continue
        settled += 1
        was = set(re.findall(r"\[/?([a-z0-9]+)", body))
        now = set(re.findall(r"\[/?([a-z0-9]+)", once))
        if now - was:
            tags_gained.append(f"{sorted(now - was)} from {body[:40]!r}")

    check(f"conversion settles, {settled} of 300 shapes", not text_lost,
          "; ".join(text_lost[:2]))
    check("and invents no markup that was not there", not tags_gained,
          "; ".join(tags_gained[:2]))

    # The words themselves survive, whatever happens to the markup around them.
    losses = []
    for piece in pieces:
        before = re.sub(r"\[[^\]]*\]|@\[|\]\([^)]*\)", " ", piece).split()
        after = re.sub(r"\[[^\]]*\]|@\[|\]\([^)]*\)", " ",
                       W.md_to_bb(W.bb_to_md(piece))).split()
        if before != after:
            losses.append(f"{piece[:40]!r}: {before} -> {after}")
    check("and the words come through unchanged", not losses,
          "; ".join(losses[:2]))


def line_endings_are_uniform() -> None:
    print("\nfile hygiene")
    crlf = [p for p in REPO.glob("*/*/*/canon.md") if b"\r\n" in p.read_bytes()]
    check("no canon file holds CRLF", not crlf, f"{len(crlf)} files")
    crlf_bb = [p for p in REPO.glob("*/*/*/wa-article.bbcode") if b"\r\n" in p.read_bytes()]
    check("no derived copy holds CRLF", not crlf_bb, f"{len(crlf_bb)} files")


def derived_copies_match() -> None:
    print("\nderived copies")
    import subprocess
    result = subprocess.run(
        [sys.executable, str(REPO / "tools" / "wa_bbcode.py"), "selftest"],
        capture_output=True, text=True, encoding="utf-8",
    )
    warn("every .bbcode regenerates byte for byte", result.returncode == 0,
          (result.stdout or result.stderr).strip()[-120:])
