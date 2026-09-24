"""Build the icon list the picker reads, from the stylesheets it renders with.

World Anvil stores an article's icon as a class name and offers no list of
them, so the editor carries its own: Font Awesome Free and RPG Awesome, both
vendored under `web/public/icons/`. This writes `icons.json` from those two
stylesheets, so the list and the glyphs that draw it cannot disagree.

**Every name, not one per picture.** Font Awesome gives many icons several
names, written as one rule with several selectors:

    .fa-bank,.fa-building-columns,.fa-institution,.fa-museum,.fa-university{--fa:"\\f19c"}

An earlier pass took the first of each group and dropped the rest, which lost
604 of 2,606 names — including `building-columns`, the modern name World Anvil
itself assigns. A name that does not appear cannot be searched for, and the
picker looked as though the icon on the article did not exist.

    python wa_icons.py            what it would write
    python wa_icons.py --write    write it
"""

from __future__ import annotations

import argparse
import json
import pathlib
import re

HERE = pathlib.Path(__file__).resolve().parent.parent
ICONS = HERE / "web" / "public" / "icons"
OUT = ICONS / "icons.json"

# `.fa-one,.fa-two{--fa:"\f19c"}` — the glyph rules, grouped or single.
RULE = re.compile(r'((?:\.fa-[a-z0-9-]+,)*\.fa-[a-z0-9-]+)\{--fa:"([^"]+)"\}')

# Everything after this is a brand mark and draws from another font file.
BRANDS_AT = '@font-face{font-family:"Font Awesome 7 Brands"'

# `.ra-axe:before{content:"\e001"}` — RPG Awesome names itself one at a time.
RA_RULE = re.compile(r'\.ra-([a-z0-9-]+):before')

# Not icons: the sizing, spinning and layout helpers share the prefix.
RA_NOT_ICONS = frozenset({
    "lg", "2x", "3x", "4x", "5x", "fw", "border", "pull-left", "pull-right",
    "spin", "rotate-90", "rotate-180", "rotate-270", "flip-horizontal",
    "flip-vertical", "stack", "stack-1x", "stack-2x", "fixed-width",
})


def font_awesome() -> list[dict]:
    """Every Font Awesome class the vendored stylesheet can draw."""
    css = (ICONS / "font-awesome.css").read_text(encoding="utf-8")
    brands_from = css.find(BRANDS_AT)
    if brands_from == -1:
        raise SystemExit("the brands section is not where it was; check the CSS")

    out = []
    for match in RULE.finditer(css):
        selectors, glyph = match.group(1), match.group(2)
        brand = match.start() > brands_from
        for selector in selectors.split(","):
            name = selector.strip()[len(".fa-"):]
            out.append({
                "cls": f"fa-{'brands' if brand else 'solid'} fa-{name}",
                "name": name,
                "set": "Font Awesome Brands" if brand else "Font Awesome",
                # Names sharing a glyph are the same picture under another
                # name, which is worth saying when two sit side by side.
                "glyph": glyph,
            })
    return out


def rpg_awesome() -> list[dict]:
    """Every RPG Awesome class, which names itself one rule at a time."""
    css = (ICONS / "rpg-awesome.css").read_text(encoding="utf-8")
    seen = {}
    for name in RA_RULE.findall(css):
        if name in RA_NOT_ICONS or name in seen:
            continue
        seen[name] = {"cls": f"ra ra-{name}", "name": name,
                      "set": "RPG Awesome", "glyph": ""}
    return list(seen.values())


def build() -> list[dict]:
    icons = font_awesome() + rpg_awesome()
    icons.sort(key=lambda i: (i["set"], i["name"]))
    return icons


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--write", action="store_true", help="write icons.json")
    args = parser.parse_args()

    icons = build()
    counts: dict[str, int] = {}
    for icon in icons:
        counts[icon["set"]] = counts.get(icon["set"], 0) + 1
    for name, count in sorted(counts.items()):
        print("  %-22s %5d" % (name, count))

    held = json.loads(OUT.read_text(encoding="utf-8")) if OUT.is_file() else []
    gained = {i["name"] for i in icons} - {i["name"] for i in held}
    lost = {i["name"] for i in held} - {i["name"] for i in icons}
    print("\n%d in the file now, %d here: %d gained, %d lost"
          % (len(held), len(icons), len(gained), len(lost)))
    if gained:
        print("  gained, for example: " + ", ".join(sorted(gained)[:8]))
    if lost:
        print("  lost: " + ", ".join(sorted(lost)[:8]))

    if not args.write:
        print("\nRead only. Pass --write to write it.")
        return 0
    OUT.write_text(json.dumps(icons, indent=1, ensure_ascii=False) + "\n",
                   encoding="utf-8")
    print("\nwrote %s" % OUT.relative_to(HERE.parent).as_posix())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
