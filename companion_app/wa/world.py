"""The world's own prose: what it is about, what it is like, where it came from.

World Anvil's World Meta page holds around fifteen hundred words of
worldbuilding that is not an article and so was not in this corpus at all. It
lived in exactly one place, with no local copy and no history, which is the
thing this repository exists not to do.

So it is pulled into `meridia/_world/`, three files rather than one because
one would be a wall: Foundation is what the world is for, Setting is what it is
like, and Inspiration is what it came from. They are the groups World Anvil
itself uses on that page.

The files are markdown and are edited like any other file here. The conversion
to BBCode happens on the way out, the same as an article's.

**The keys are World Anvil's, read from a live response. The labels are this
tool's**, because the world has no template to read them from and nothing in
the API gives them. A label can be reworded freely; a key cannot.
"""

from __future__ import annotations

import pathlib
import re
import sys
from typing import Callable

HERE = pathlib.Path(__file__).resolve().parent.parent
REPO = HERE.parent
for path in (str(HERE), str(REPO / "tools")):
    if path not in sys.path:
        sys.path.insert(0, path)

import wa_bbcode as W  # noqa: E402

WORLD = "502ff6e8-1055-4223-bf20-6cff5e2d49db"
FOLDER = REPO / "meridia" / "_world"

# group -> (file, title, [(label, key)]). Order is the order they are written.
GROUPS: dict[str, tuple[str, str, list[tuple[str, str]]]] = {
    "foundation": (
        "Meridia_world_foundation.md",
        "Meridia — World Foundation",
        [
            ("Goal", "foundationGoal"),
            ("Motivation", "foundationMotivation"),
            ("What Makes It Different", "foundationUsp"),
            ("Genre", "foundationThemeGenre"),
            ("Feel", "foundationThemeFeel"),
            ("Tone", "foundationThemeTone"),
            ("Themes", "foundationThemeThemes"),
            ("Agency", "foundationThemeAgency"),
        ],
    ),
    "setting": (
        "Meridia_world_setting.md",
        "Meridia — World Setting",
        [
            ("Cosmology", "settingCosmology"),
            ("Geography", "settingGeography"),
            ("People and History", "settingPeopleAndHistory"),
            ("Species and Cultures", "settingPeopleSpeciesAndCultures"),
            ("Rules", "settingRules"),
            ("Size", "settingSize"),
            ("Needs and Relations", "settingNeedsAndRelations"),
        ],
    ),
    "inspiration": (
        "Meridia_world_inspiration.md",
        "Meridia — World Inspiration",
        [
            ("Books", "inspirationBooks"),
            ("Film and Television", "inspirationMoviesAndTv"),
            ("Music", "inspirationMusic"),
        ],
    ),
}

FIELDS: dict[str, str] = {key: label
                          for _, _, pairs in GROUPS.values()
                          for label, key in pairs}


def path_for(group: str) -> pathlib.Path:
    return FOLDER / GROUPS[group][0]


def _frontmatter(group: str) -> str:
    return (
        "---\n"
        "entity: world\n"
        f"type: world-{group}\n"
        "era: both\n"
        "status: canon\n"
        f"wa_id: {WORLD}\n"
        "---\n\n"
    )


def render(group: str, values: dict[str, str]) -> str:
    """One group's file, from the world's field values."""
    _, title, pairs = GROUPS[group]
    out = [_frontmatter(group), f"# {title}\n"]
    for label, key in pairs:
        body = W.bb_to_md(values.get(key) or "").strip()
        out.append(f"\n## {label}\n\n{body}\n" if body else f"\n## {label}\n")
    return "".join(out)


def local(group: str) -> dict[str, str]:
    """What the file says, as World Anvil's own field names.

    A heading the file carries that this tool does not know is ignored rather
    than guessed at, and reported by `unknown`.
    """
    path = path_for(group)
    if not path.is_file():
        return {}
    text = path.read_text(encoding="utf-8")
    body = re.sub(r"^---\n.*?\n---\n", "", text, count=1, flags=re.S)
    by_label = {label: key for label, key in GROUPS[group][2]}
    found = {}
    for heading, section in W.split_sections(body).items():
        key = by_label.get(heading.strip())
        if key is not None:
            found[key] = section.strip()
    return found


def unknown(group: str) -> list[str]:
    """Headings in the file that name no field, so nothing silently vanishes."""
    path = path_for(group)
    if not path.is_file():
        return []
    body = re.sub(r"^---\n.*?\n---\n", "", path.read_text(encoding="utf-8"),
                  count=1, flags=re.S)
    known = {label for label, _ in GROUPS[group][2]}
    return [h.strip() for h in W.split_sections(body) if h.strip() not in known]


def pull(live: dict) -> dict[str, list[str]]:
    """Write every group's file from the live world. -> which files changed."""
    FOLDER.mkdir(parents=True, exist_ok=True)
    written = []
    for group in GROUPS:
        path = path_for(group)
        text = render(group, live)
        before = path.read_text(encoding="utf-8") if path.is_file() else None
        if before != text:
            path.write_text(text, encoding="utf-8", newline="\n")
            written.append(group)
    return {"written": written, "groups": list(GROUPS)}


def survives(bbcode: str) -> bool:
    """Whether a field's markup comes back out of the converter as it went in.

    The converter knows four tags: bold, italic, and the two that make an
    unordered list. World Anvil's world meta also uses `[ol]`, which it drops
    on the way to markdown, leaving the items behind as bare `[li]`. A field
    like that is rendered into the file for reading but must never be sent
    back, or a numbered list returns as loose tags with no list around them.
    """
    from wa import push as wa_push
    if not (bbcode or "").strip():
        return True
    return wa_push.normalise(W.md_to_bb(W.bb_to_md(bbcode))) ==         wa_push.normalise(bbcode)


def plan(live: dict) -> list[dict]:
    """Which fields the files would send, and what is there now.

    A field the file leaves empty and the site also leaves empty is not a
    change. A field the file empties deliberately is, and says so.
    """
    from wa import push as wa_push

    out = []
    for group, (_, _, pairs) in GROUPS.items():
        held = local(group)
        for label, key in pairs:
            if key not in held:
                continue
            mine = W.md_to_bb(held[key]).strip()
            theirs = (live.get(key) or "").strip()
            row = {"group": group, "key": key, "label": label,
                   "local": len(mine.split()), "remote": len(theirs.split()),
                   "emptying": bool(theirs) and not mine}
            if not survives(theirs):
                # Rendered into the file so it can be read, never sent back:
                # the converter drops the ordered list this field is made of.
                out.append({**row, "emptying": False, "refused":
                            "an ordered list, which this tool's converter does "
                            "not keep. Shown here, edited on the site."})
                continue
            # World Anvil stores CRLF where the file has LF, which is not a
            # change anybody made. The article path compares the same way.
            if wa_push.normalise(mine) != wa_push.normalise(theirs):
                out.append(row)
    return out


def push(live: dict, patch: Callable[[dict], None],
         refetch: Callable[[], dict]) -> dict:
    """Send what the files say and read the world back to confirm it landed."""
    changes = [c for c in plan(live) if not c.get("refused")]
    refused = [c for c in plan(live) if c.get("refused")]
    if not changes:
        return {"pushed": [], "failed": [], "refused": refused, "verified": True}

    payload = {}
    for change in changes:
        held = local(change["group"])
        payload[change["key"]] = W.md_to_bb(held[change["key"]]).strip()

    patch(payload)
    after = refetch()
    failed = [key for key, value in payload.items()
              if (after.get(key) or "").strip() != value]
    return {"pushed": [k for k in payload if k not in failed],
            "failed": failed, "refused": refused, "verified": not failed}
