"""The shape a new article is given, field by field, as the app fills it.

An article made in the app is built in pieces: created, given its Vital
Statistics, then its fields one at a time. Each step put its text where the
previous one stopped, and the seams showed: a heading hard against the last
sidebar row, Author's Notes in the body with no rule above it, an empty Vital
Statistics heading on an article that never had a row. The 51 cities and
locations made on 2 October 2026 had to be put right by hand.

Every check here builds its own scratch article and removes it, so none of it
depends on what the author has written.
"""

from __future__ import annotations

import pathlib
import re
import sys

HERE = pathlib.Path(__file__).resolve().parent.parent
REPO = HERE.parent
for path in (str(HERE), str(REPO / "tools")):
    if path not in sys.path:
        sys.path.insert(0, path)

from api import entities  # noqa: E402

from .report import check  # noqa: E402

FOLDER = "meridia/cities"
ROWS = [{"label": "Population", "value": "Probe"},
        {"label": "Owning Organization", "value": "Probe"}]


def _below_the_header(text: str) -> str:
    """Everything from the first `## ` heading on: the part the app lays out."""
    at = text.find("\n## ")
    return text[at + 1:] if at != -1 else ""


def _seams(text: str) -> list[str]:
    """Each place the layout departs from the corpus's, in words.

    Exactly one blank line above every `## ` heading and one below it, the
    footer rule and its heading set off the same way, and one newline to end
    the file. The frontmatter is skipped, since its `---` lines are not the rule.
    """
    if text.startswith("---"):
        text = text[text.find("\n---", 3) + 4:]
    lines = text.split("\n")
    found = []
    for i, line in enumerate(lines):
        if line.startswith("## ") or line in ("---", "# Footer Fields"):
            if i < 2 or lines[i - 1] != "" or lines[i - 2] == "":
                found.append(f"{line!r} has not exactly one blank line above it")
            if i + 2 >= len(lines) or lines[i + 1] != "" or lines[i + 2] == "":
                found.append(f"{line!r} has not exactly one blank line below it")
    if not text.endswith("\n") or text.endswith("\n\n"):
        found.append("the file does not end in exactly one newline")
    return found


def _make(title: str, made: list[str]) -> str:
    slug = entities.create_entity(title, "settlement", FOLDER)["entity"]["slug"]
    made.append(slug)
    return slug


def a_new_article_is_laid_out_like_the_corpus() -> None:
    print("\nthe layout of a new article")
    made: list[str] = []
    try:
        # The order the app's own pages fill one in.
        slug = _make("Selftest Layout Probe", made)
        path = entities.find(slug)
        fresh = path.read_text(encoding="utf-8")
        check("a new article carries no empty Vital Statistics heading",
              "## Vital Statistics" not in fresh, repr(fresh[-80:]))
        check("and ends in exactly one newline",
              fresh.endswith("\n") and not fresh.endswith("\n\n"), repr(fresh[-40:]))

        entities.rewrite_sidebar(slug, ROWS)
        entities.rewrite(slug, {"Government": "Probe government."})
        entities.rewrite(slug, {"Author's Notes": "Probe notes."})
        text = path.read_text(encoding="utf-8")
        expected = ("## Vital Statistics\n"
                    "\n"
                    "- **Population:** Probe\n"
                    "- **Owning Organization:** Probe\n"
                    "\n"
                    "## Government\n"
                    "\n"
                    "Probe government.\n"
                    "\n"
                    "---\n"
                    "\n"
                    "# Footer Fields\n"
                    "\n"
                    "## Author's Notes\n"
                    "\n"
                    "Probe notes.\n")
        check("create, sidebar, then fields lays the article out as the corpus does",
              _below_the_header(text) == expected, repr(_below_the_header(text)))

        # Fields arriving out of order, on both sides of the rule and on an
        # article that already has one.
        entities.rewrite(slug, {"Full Width Footer": "Probe footer.",
                                "Article Content": "Probe content.",
                                "History": "Probe history.",
                                "Demographics": "Probe demographics.",
                                "Footnotes": "Probe footnotes."})
        text = path.read_text(encoding="utf-8")
        headings = re.findall(r"^#{1,2} .+$|^---$", _below_the_header(text), re.M)
        check("later fields go in template order, the footer's below the rule",
              headings == ["## Vital Statistics", "## Article Content",
                           "## Demographics", "## Government", "## History",
                           "## Footnotes", "---", "# Footer Fields",
                           "## Full Width Footer", "## Author's Notes"],
              str(headings))
        check("with one blank line around every heading and the rule",
              not _seams(text), "; ".join(_seams(text)))
        read = {f["label"]: f["value"] for f in entities.detail(slug)["fields"]}
        check("and every field reads back as written, without the marker",
              read.get("Footnotes") == "Probe footnotes."
              and read.get("Author's Notes") == "Probe notes."
              and read.get("Full Width Footer") == "Probe footer.",
              str({k: read.get(k) for k in ("Footnotes", "Full Width Footer",
                                            "Author's Notes")}))
        check("and only one footer marker",
              text.count(entities.FOOTER_MARKER) == 1
              and text.count("# Footer Fields") == 1, str(text.count("# Footer Fields")))

        # The other way round: a footer field first, then a body field, then
        # the sidebar, which opens its block above the first field.
        slug = _make("Selftest Layout Reversed", made)
        path = entities.find(slug)
        entities.rewrite(slug, {"Author's Notes": "Probe notes."})
        text = path.read_text(encoding="utf-8")
        check("a footer field written first opens the rule and the heading",
              _below_the_header(text).startswith("## Author's Notes")
              and "\n\n---\n\n# Footer Fields\n\n## Author's Notes\n\nProbe notes.\n"
              in text and not _seams(text), repr(text[-120:]))
        entities.rewrite(slug, {"Government": "Probe government."})
        entities.rewrite_sidebar(slug, ROWS)
        text = path.read_text(encoding="utf-8")
        check("a body field written after it goes above the rule, and the "
              "sidebar above that",
              _below_the_header(text) == expected, repr(_below_the_header(text)))

        # A field with no sidebar ever written, on an article that has nothing
        # below its header yet.
        slug = _make("Selftest Layout Bare", made)
        path = entities.find(slug)
        entities.rewrite(slug, {"Government": "Probe government."})
        text = path.read_text(encoding="utf-8")
        check("an article never given a sidebar has no Vital Statistics heading",
              _below_the_header(text) == "## Government\n\nProbe government.\n"
              and not _seams(text), repr(_below_the_header(text)))

        # An article made before create stopped writing the empty heading, and
        # still holding it: the seam the sidebar left at the end of the file.
        slug = _make("Selftest Layout Older", made)
        path = entities.find(slug)
        entities.save_text(path, path.read_text(encoding="utf-8")
                           + "\n## Vital Statistics\n\n")
        entities.rewrite_sidebar(slug, ROWS)
        entities.rewrite(slug, {"Government": "Probe government."})
        entities.rewrite(slug, {"Author's Notes": "Probe notes."})
        text = path.read_text(encoding="utf-8")
        check("one made with the empty heading is laid out the same",
              _below_the_header(text) == expected, repr(_below_the_header(text)))
    finally:
        for slug in made:
            try:
                entities.remove(slug)
            except Exception:  # noqa: BLE001 - cleanup of a scratch entity
                pass
    left = [e.slug for e in entities.listing() if e.slug.startswith("selftest-layout")]
    check("and the scratch articles are gone", not left, ", ".join(left))
