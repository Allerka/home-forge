"""Seed local canon.md files from the cached World Anvil articles.

Reads the granularity-2 cache written by wa_fetch.py and writes one entity
folder per article, following the corpus file convention: frontmatter, then one
`## Field Label` section per non-empty template field in editor order.

Writes nothing outside the target tree and never touches an existing canon.md.
Dry run by default; pass --write to create files.

Usage:
    python wa_bootstrap.py [--write] [--only <templateType>]
"""

from __future__ import annotations

import argparse
import collections
import sys
import json
import pathlib
import re
import unicodedata

from wa import templates as wa_templates

REPO = pathlib.Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(REPO / "tools"))
CACHE = pathlib.Path(__file__).resolve().parent.parent / "schemas" / "articles"

# Where each template's articles land. Settled with the author: one folder per
# entity type, matching the rule that top-level folders are entity-type.
# Legacy of Meridia articles live in the same entity-type folders under
# starverse/ and were written locally from the Campfire export, never
# bootstrapped, so they have no row here.
FOLDERS = {
    "person": "meridia/persons",
    "organization": "meridia/organizations",
    "settlement": "meridia/cities",
    "ethnicity": "meridia/ethnicities",
    "language": "meridia/languages",
    "rank": "meridia/titles",
    "ritual": "meridia/traditions",
    "location": "meridia/locations",
    "vehicle": "meridia/vehicles",
    "landmark": "meridia/landmarks",
    "formation": "meridia/formations",
    "species": "meridia/species",
    # Treaties and charters, which CLAUDE.md files with the events.
    "document": "meridia/events",
    # Stories. Most are set in the wider Starverse; MERIDIA_STORIES below
    # names the ones set on Meridia.
    "prose": "starverse/stories",
}

# Stories set on Meridia, by the start of the title so a chapter or part
# number after it still matches.
MERIDIA_STORIES = ("the horror beneath the waves",)

# Articles already resolved into the corpus. Left alone; their ids are reported
# so the folders that hold them can be adopted by hand.
ADOPTED = {
    "69b90ae9-8c19-4ba3-b664-87ddde110090": "meridia/nations/norland",
    "68e58407-b62e-4a1a-af85-e19c93a533c8": "meridia/nations/eastmarch",
    "a9e83751-5976-481a-99cc-ef9ba9ae1ae9": "meridia/nations/southmere",
    "44cb121a-a7fd-4203-84c8-56223c440016": "meridia/nations/westerra",
    "5dc71fb0-8458-49dc-9b1d-17462814f74a": "meridia/nations/sunhold",
    "7b6fd457-1bd5-48e4-9b4b-e72e8b367e64": "meridia/cities/rivermouth",
}

# Species placed by what the article says. Bramblehorn is "corrupted and twisted by
# the Dark Host" and serves in its hierarchy; Zombie is found near sites of
# Dark Host influence; Basilisk is filed under The Dark Host on the site
# and the author placed it there. All three sit at the Starverse level,
# since the Dark Host spans both eras. Human and Ellowen are empty stubs with
# nothing to judge from, so they stay in the Meridia tree until there is text.
SPECIES_HOME = {
    "basilisk": "starverse/dark-host",
    "bramblehorn": "starverse/dark-host",
    "zombie": "starverse/dark-host",
}

# World Anvil's own onboarding articles. Not corpus content.
SKIP_TEMPLATES = {"article"}

# Faiths filed under religions/ rather than organizations/.
RELIGION_TITLES = {
    "upliftism",
    "universalist",
    "druids/druidism",
    "shen'da-o",
    "the order of dawn",
}

STUB_THRESHOLD = 200

# What the converter round-trips. Headings and ordered lists were added to it
# after this list was first written, so an article using them was reported as
# carrying markup nobody could handle when it converts cleanly.
KNOWN_TAGS = {"b", "/b", "i", "/i", "ul", "/ul", "ol", "/ol", "li", "/li",
              "h1", "/h1", "h2", "/h2", "h3", "/h3", "h4", "/h4",
              "row", "/row", "col3", "/col3", "spoiler", "/spoiler"}


# ---------------------------------------------------------------- templates

def parse_templates() -> dict[str, list[tuple[str, str, str]]]:
    """Kept for callers; the registry is the source now."""
    return {
        name: [(f.label, f.key, f.section) for f in fields]
        for name, fields in wa_templates.registry().items()
    }


def bb_to_md(text: str) -> str:
    """The shared converter. Mentions and unknown tags pass through untouched."""
    import wa_bbcode
    return wa_bbcode.bb_to_md(text).strip()


def unknown_tags(text: str) -> set[str]:
    found = re.findall(r"\[(/?[a-zA-Z][a-zA-Z0-9]*)[\]:]", text)
    return {t.lower() for t in found if t.lower() not in KNOWN_TAGS}


def slugify(title: str) -> str:
    t = unicodedata.normalize("NFKD", title)
    t = "".join(c for c in t if not unicodedata.combining(c))
    t = re.sub(r"['’]", "", t).lower()
    t = re.sub(r"[^a-z0-9]+", "-", t).strip("-")
    return t or "untitled"


# ---------------------------------------------------------------- planning

def destination(article: dict) -> str:
    template = article.get("templateType") or ""
    title = (article.get("title") or "").strip().lower()
    if template == "organization" and title in RELIGION_TITLES:
        return "meridia/religions"
    if template == "species" and title in SPECIES_HOME:
        return SPECIES_HOME[title]
    if template == "prose" and title.startswith(MERIDIA_STORIES):
        return "meridia/stories"
    return FOLDERS.get(template, "")


def build_plan() -> tuple[list[dict], list[tuple[str, str]]]:
    articles = [
        json.loads(p.read_text(encoding="utf-8"))
        for p in sorted(CACHE.glob("*.json"))
    ]
    taken = {p.parent.name for p in REPO.glob("*/*/*/canon.md")}

    # Articles a canon.md already claims by wa_id. Without this the slug is
    # simply deduplicated — bramblehorn becomes bramblehorn-species — and the article is
    # seeded a second time into a folder beside the one already holding it.
    claimed: dict[str, str] = {}
    for path in REPO.glob("*/*/*/canon.md"):
        for line in path.read_text(encoding="utf-8").split("\n"):
            if line.startswith("wa_id:"):
                claimed[line.split(":", 1)[1].strip()] = str(
                    path.parent.relative_to(REPO)).replace("\\", "/")
                break

    plan: list[dict] = []
    skipped: list[tuple[str, str]] = []

    for art in sorted(articles, key=lambda a: ((a.get("title") or "").lower(), a["id"])):
        title = (art.get("title") or "").strip()
        template = art.get("templateType") or "?"
        if art["id"] in ADOPTED:
            skipped.append((title or art["id"], "already adopted at " + ADOPTED[art["id"]]))
            continue
        if art["id"] in claimed:
            skipped.append((title or art["id"], "already held by " + claimed[art["id"]]))
            continue
        if template in SKIP_TEMPLATES:
            skipped.append((title or art["id"], "World Anvil onboarding article"))
            continue
        if not title:
            skipped.append((art["id"], "untitled " + template + " stub"))
            continue
        folder = destination(art)
        if not folder:
            skipped.append((title, "no folder mapped for template " + repr(template)))
            continue

        plan.append(plan_item(art, folder, taken))
    return plan, skipped


def plan_item(art: dict, folder: str, taken: set[str]) -> dict:
    """One article as the file it seeds, in `folder`. Adds its slug to `taken`.

    Shared by the batch seeder and the app's import of an article made on
    World Anvil, so the two write the same file for the same article.
    """
    title = (art.get("title") or "").strip()
    template = art.get("templateType") or "?"
    body: list[tuple[str, str]] = []
    sidebar: list[tuple[str, str]] = []
    footer: list[tuple[str, str]] = []
    unknown: set[str] = set()
    for field in wa_templates.fields(template):
        value = art.get(field.key)
        if not isinstance(value, str) or not value.strip():
            continue
        unknown |= unknown_tags(value)
        # An open-ended block holds markup rather than a short value, so it
        # is seeded as its own section like a body field. Left in the
        # sidebar list it would become a Vital Statistics row holding a
        # whole image tag or a paragraph of BBCode.
        if field.section == "body" or field.key in wa_templates.OPEN_BLOCK_KEYS:
            body.append((field.label, value))
        elif field.section == "footer":
            footer.append((field.label, value))
        else:
            sidebar.append((field.label, value))

    prose = sum(len(v) for _, v in body)
    slug = slugify(title)
    if slug in taken:
        slug = slug + "-" + template
    if slug in taken:
        slug = slug + "-" + art["id"][:6]
    taken.add(slug)

    return {
        "id": art["id"],
        "title": title,
        "template": template,
        "folder": folder,
        "slug": slug,
        "body": body,
        "sidebar": sidebar,
        "footer": footer,
        "prose": prose,
        "status": "stub" if prose < STUB_THRESHOLD else "canon",
        "unknown": sorted(unknown),
        "state": art.get("state"),
    }


# ---------------------------------------------------------------- writing

def render(item: dict) -> str:
    lines = [
        "---",
        "entity: " + item["slug"],
        "type: " + item["template"],
        # The Dark Host spans both eras: it fought the Long War and its
        # servants are still raiding Meridia a thousand years later. A
        # particular monster species walking around Meridia does not — those
        # are post-Fall, whichever era the force behind them belongs to.
        "era: " + (item.get("era") or (
            "both" if item["folder"].startswith("starverse/")
            and item["template"] != "species" else "post-fall")),
        "status: " + item["status"],
        "wa_id: " + item["id"],
        "wa_template: " + item["template"],
        "wa_state: " + str(item["state"]),
        "---",
        "",
        "# " + item["title"] + " — Working Source",
        "",
        "Seeded from the World Anvil copy. Section headings below are template fields",
        "in editor order, so each maps to one field on regeneration.",
        "",
        "",
    ]
    out = "\n".join(lines)
    if item["sidebar"]:
        out += "## Vital Statistics\n\n"
        for label, value in item["sidebar"]:
            out += "- **" + label + ":** " + bb_to_md(value) + "\n"
        out += "\n"
    for label, value in item["body"]:
        out += "## " + label + "\n\n" + bb_to_md(value) + "\n\n"
    return out.rstrip("\n") + "\n"


SEED_MARKER = "Seeded from the World Anvil copy."


def seeded_files() -> dict[str, pathlib.Path]:
    """-> {wa_id: canon path} for files this tool wrote.

    Matched on wa_id, since a slug can be suffixed to avoid a collision and the
    folder name is not a reliable key. Files without the seed marker are the
    author's own work and are never touched.
    """
    found = {}
    for canon in sorted(REPO.glob("*/*/*/canon.md")):
        text = canon.read_text(encoding="utf-8")
        if SEED_MARKER not in text:
            continue
        for line in text.split("\n"):
            if line.startswith("wa_id:"):
                found[line.split(":", 1)[1].strip()] = canon
                break
    return found


def refresh(write: bool) -> list[str]:
    """Rewrite seeded files from the cache using the current registry.

    The registry gained Article Content and Footnotes for ten templates that
    describe them in prose instead of a table, so files seeded before that are
    missing text the site holds.
    """
    plan, _ = build_plan()
    by_id = {item["id"]: item for item in plan}
    changed = []
    for wa_id, canon in seeded_files().items():
        item = by_id.get(wa_id)
        if item is None:
            continue
        item = dict(item, slug=canon.parent.name)
        new = render(item)
        if new == canon.read_text(encoding="utf-8"):
            continue
        gained = [l for l, _ in item["body"] + item["footer"]]
        changed.append("%-34s %s" % (canon.parent.name, ", ".join(gained[:6])))
        if write:
            canon.write_text(new, encoding="utf-8", newline="\n")
    return changed


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--write", action="store_true")
    parser.add_argument("--only")
    parser.add_argument("--refresh", action="store_true",
                        help="rewrite existing seeded files from the cache")
    args = parser.parse_args()

    if args.refresh:
        changed = refresh(args.write)
        for line in changed:
            print("  " + line)
        print("\n%d seeded file(s) %s"
              % (len(changed), "rewritten" if args.write else "would change"))
        if not args.write:
            print("Dry run. Pass --write to apply.")
        return

    plan, skipped = build_plan()
    if args.only:
        plan = [i for i in plan if i["template"] == args.only]

    by_folder = collections.Counter(i["folder"] for i in plan)
    print("Planned files by folder:")
    for folder, total in sorted(by_folder.items()):
        stubs = sum(1 for i in plan if i["folder"] == folder and i["status"] == "stub")
        print("  %-26s %4d  (%d stub, %d with content)" % (folder, total, stubs, total - stubs))
    print("\n%d files planned, %d skipped" % (len(plan), len(skipped)))

    odd = [i for i in plan if i["unknown"]]
    if odd:
        print("\n%d article(s) carry markup outside [b] [i] [ul] [li]:" % len(odd))
        for item in odd:
            print("  %-30s %s" % (item["slug"], ", ".join(item["unknown"])))

    if skipped:
        print("\nSkipped:")
        for title, why in skipped:
            print("  %-42s %s" % (title[:40], why))

    if not args.write:
        print("\nDry run. Pass --write to create these files.")
        return

    written = 0
    for item in plan:
        folder = REPO / item["folder"] / item["slug"]
        canon = folder / "canon.md"
        if canon.exists():
            print("  exists, left alone: " + str(canon.relative_to(REPO)))
            continue
        folder.mkdir(parents=True, exist_ok=True)
        canon.write_text(render(item), encoding="utf-8", newline="\n")
        written += 1
    print("\nwrote %d canon.md files" % written)


if __name__ == "__main__":
    main()
