"""Push local canon to a live World Anvil article.

Dry run by default. Sends only the fields whose text actually differs, so a live
article is not re-written field by field for no reason.

Safety, per the hard rules:

- Never issues DELETE. Only PATCH, and only on fields named in the plan.
- Refuses to write when the remote has changed since the cached copy the plan
  was built against. Someone edited it in the editor; the operator resolves it.
- Throttles between requests.
- Re-fetches after writing and reports any field that did not land.

Usage:
    python wa_push.py <entity> [--write]
"""

from __future__ import annotations

import argparse
import json
import pathlib
import re
import sys
import time

import requests

from wa_env import credentials
import wa_templates

HERE = pathlib.Path(__file__).resolve().parent
REPO = HERE.parent
CACHE = HERE / "schemas" / "articles"
sys.path.insert(0, str(REPO / "tools"))

import wa_bbcode as W  # noqa: E402

BASE = "https://www.worldanvil.com/api/external/boromir"
THROTTLE = 0.5

APP_KEY, AUTH_TOKEN = credentials()
HEADERS = {
    "x-application-key": APP_KEY,
    "x-auth-token": AUTH_TOKEN,
    "Accept": "application/json",
    "User-Agent": "HomeForge (local, 0.1)",
}
WRITE_HEADERS = {**HEADERS, "Content-type": "application/json"}


def fetch(article_id: str) -> dict:
    r = requests.get(
        f"{BASE}/article", params={"id": article_id, "granularity": 2},
        headers=HEADERS, timeout=30,
    )
    r.raise_for_status()
    body = r.json()
    if body.get("success") is False:
        raise RuntimeError(f"article {article_id} returned success=false")
    return body


def patch(article_id: str, payload: dict) -> dict:
    r = requests.patch(
        f"{BASE}/article", params={"id": article_id}, json=payload,
        headers=WRITE_HEADERS, timeout=30,
    )
    if r.status_code == 422:
        raise RuntimeError(f"422 rejected the payload: {r.text[:400]}")
    r.raise_for_status()
    body = r.json()
    if body.get("success") is False:
        raise RuntimeError(f"PATCH returned success=false: {body}")
    return body


def normalise(text: str) -> str:
    """Collapse whitespace for comparison.

    World Anvil stores list items run together on one line where the generated
    copy puts each on its own. That renders identically, so it is not a change
    worth pushing.

    Whitespace is dropped entirely around the list structure tags, which are
    block-level and cannot hold a meaningful space. It is only collapsed
    elsewhere, because a space between two inline tags separates words.
    """
    text = re.sub(r"\s+", " ", text or "").strip()
    return re.sub(r"\s*(\[/?(?:ul|ol|li)\])\s*", r"\1", text)


def _match_key(label: str, available: dict[str, str]) -> str | None:
    """Find the World Anvil key a Vital Statistics label names.

    Matched loosely on case and spacing, because the hand-written blocks predate
    World Anvil and spell things their own way: "Location under" against
    "Location Under". A label that names nothing is left for a person; guessing
    which field the author meant is how the wrong value ends up published.
    """
    want = re.sub(r"[^a-z0-9]", "", label.lower())
    for candidate, key in available.items():
        if re.sub(r"[^a-z0-9]", "", candidate.lower()) == want:
            return key
    return None


def sidebar_values(canon_path: pathlib.Path,
                   template: str) -> tuple[dict[str, str], list[str], list[str]]:
    """-> (values to send, labels naming a link field, labels naming nothing).

    The three outcomes are different problems. A value whose label names a text
    field can be published. One naming a link field cannot: World Anvil wants an
    article id there, and a title string would replace a working link with text
    that only resembles one. One naming nothing at all is a label the author
    wrote before this world was on World Anvil, and where it belongs is theirs
    to decide.
    """
    plan = sidebar_plan(canon_path, template)
    return (plan["text"], [row["label"] for row in plan["links"]], plan["unknown"])


def sidebar_rows(canon_path: pathlib.Path) -> list[tuple[str, str]]:
    """The Vital Statistics block as label/value pairs, in file order."""
    rows = W.split_sections(canon_path.read_text(encoding="utf-8")).get("Vital Statistics", "")
    out = []
    for line in rows.split("\n"):
        line = line.strip()
        if not line.startswith("- **") or ":**" not in line:
            continue
        label, _, value = line[4:].partition(":**")
        if value.strip():
            out.append((label.strip(), value.strip()))
    return out


# Rows that name no World Anvil field on any template and have nowhere else to
# go. They are composed into the open-ended sidebar block instead, in the shape
# the author already used by hand: `[b]Symbol:[/b] A ring of ...`.
#
# Deliberately short. A row whose label does have a home — Government belongs to
# Government System, Language to Official Languages, a ruler to Leader — is left
# reported rather than swept into a text block, because hiding it there would
# make it look handled while the real field stayed empty.
PANEL_LABELS = ("Population", "Symbol", "Religious makeup", "Local currency")

# World Anvil's own line break. Southmere's hand-written panel ends with one,
# which is how the editor represents a new line in these blocks.
PANEL_BREAK = "[br]"


def compose_panel(rows: list[tuple[str, str]], template: str) -> tuple[str, list[str]]:
    """-> (block text, the labels that went into it).

    Only rows naming nothing in this template are taken. Settlement has a
    Population field of its own, so Rivermouth's Population publishes properly and
    only its Local currency comes here; an Organization is the other way round.
    """
    have = {f.label for f in wa_templates.fields(template, "sidebar")}
    have |= set(wa_templates.publishable_header(template))
    lines, used = [], []
    for label, value in rows:
        if label in PANEL_LABELS and not _match_key(label, {h: h for h in have}):
            lines.append(f"[b]{label}:[/b] {W.md_to_bb(value)}")
            used.append(label)
    return PANEL_BREAK.join(lines), used


def panel_is_composed(text: str) -> bool:
    """Whether a live block holds only lines of the shape this tool writes.

    A block carrying an image, an article block or prose was written by hand and
    is never overwritten: the author put something there this tool cannot
    reproduce, and composing over it would throw it away.
    """
    stripped = (text or "").replace(PANEL_BREAK, "\n").strip()
    if not stripped:
        return True
    return all(re.match(r"^\[b\][^\[]+:\[/b\]\s*\S", line.strip())
               for line in stripped.split("\n") if line.strip())


def sidebar_plan(canon_path: pathlib.Path, template: str) -> dict:
    """What the Vital Statistics block holds, sorted by what can be done with it.

    The three outcomes are different problems. A value whose label names a text
    or drop-down field can be published as it stands. One naming a link field
    has to be resolved to an article id first, and each such row carries either
    the link it resolved to or the reason it did not. One naming nothing at all
    is a label the author wrote before this world was on World Anvil, and where
    it belongs is theirs to decide.

    `text` is ready to send as it stands, `links` carry either the article they
    resolved to or the reason they did not, `unknown` names nothing this tool
    can fill, and `warnings` flag a drop-down value the rest of the world does
    not use — World Anvil stores those unchecked, so nothing else catches a typo.
    """
    import wa_sidebar

    # The Character naming fields sit in the header rather than the sidebar, but
    # a Vital Statistics row is where an author writes them, so they are matched
    # from the same block.
    textual = {**wa_templates.publishable_header(template),
               **wa_templates.publishable_sidebar(template)}
    linkable = wa_templates.sidebar_links(template)
    choices = {f.key: f for f in wa_templates.fields(template, "sidebar") if f.is_choice}

    found: dict[str, str] = {}
    links: list[dict] = []
    unknown: list[str] = []
    warnings: list[dict] = []
    for label, value in sidebar_rows(canon_path):
        key = _match_key(label, textual)
        if key:
            if key in choices:
                severity, note, value = wa_sidebar.choice_problem(template, key, value)
                if note:
                    warnings.append({"label": label, "key": key, "value": value,
                                     "note": note, "severity": severity})
                # A refused value is left out of `text` entirely, so no caller
                # can send it by reaching past the warning.
                if severity == "refuse":
                    continue
            found[key] = W.md_to_bb(value)
            continue
        link_label = _match_key(label, {k: k for k in linkable})
        if link_label:
            field = linkable[link_label]
            row = {"label": label, "key": field.key, "value": value,
                   "wants": field.link_class, "multi": field.is_multi}
            try:
                if field.is_multi:
                    row["targets"] = wa_sidebar.resolve_many(field, value, template)
                else:
                    row["target"] = wa_sidebar.resolve(field, value, template)
            except wa_sidebar.Unresolved as exc:
                row["problem"] = str(exc)
            links.append(row)
            continue
        # Either a field this tool cannot fill — an image, a panel slot — or a
        # label naming nothing in the template at all. Both are the author's.
        unknown.append(label)

    panel_text, composed = compose_panel(sidebar_rows(canon_path), template)
    panel = None
    if composed and wa_templates.panel_field(template):
        panel = {"key": wa_templates.PANEL_KEY, "text": panel_text, "rows": composed}
    unknown = [u for u in unknown if u not in composed]

    return {"text": found, "links": links, "unknown": unknown,
            "warnings": warnings, "panel": panel}


def local_fields(canon_path: pathlib.Path) -> dict[str, str]:
    canon = canon_path.read_text(encoding="utf-8")
    sections = W.split_sections(canon)
    template = "organization"
    for line in canon.split("\n"):
        if line.startswith("wa_template:"):
            template = line.split(":", 1)[1].strip()
            break
    out = {}
    for label, key in wa_templates.publishable(template).items():
        if label in sections and sections[label].strip():
            out[key] = W.md_to_bb(sections[label].strip())
    out.update(sidebar_values(canon_path, template)[0])
    return out


def resolve(entity: str) -> tuple[pathlib.Path, str]:
    canon_path = next(REPO.glob(f"*/*/{entity}/canon.md"), None)
    if canon_path is None:
        sys.exit(f"no canon.md for entity {entity!r}")
    for line in canon_path.read_text(encoding="utf-8").split("\n"):
        if line.startswith("wa_id:"):
            return canon_path, line.split(":", 1)[1].strip()
    import wa_bootstrap as B
    for wa_id, path in B.ADOPTED.items():
        if path.endswith("/" + entity):
            return canon_path, wa_id
    sys.exit(f"no wa_id for entity {entity!r}")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("entity")
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args()

    canon_path, wa_id = resolve(args.entity)
    print(f"{args.entity}  ->  article {wa_id}")

    cached_path = CACHE / f"{wa_id}.json"
    cached = json.loads(cached_path.read_text(encoding="utf-8")) if cached_path.is_file() else None

    live = fetch(wa_id)
    time.sleep(THROTTLE)

    if cached is not None:
        was = (cached.get("updateDate") or {}).get("date")
        now = (live.get("updateDate") or {}).get("date")
        if was != now:
            sys.exit(
                "REFUSING TO WRITE: the article changed on the site since the cached copy.\n"
                f"  cached updateDate: {was}\n"
                f"  live   updateDate: {now}\n"
                "Re-run wa_fetch.py, re-check the mentions, then try again."
            )

    mine = local_fields(canon_path)
    changed = {k: v for k, v in mine.items() if normalise(v) != normalise(live.get(k) or "")}

    if not changed:
        print("nothing to push; every field already matches.")
        return

    print(f"\n{len(changed)} field(s) differ:")
    for key in sorted(changed):
        remote = live.get(key) or ""
        print(f"  {key:26} site {len(remote):6} -> local {len(changed[key]):6} chars")

    unchanged = sorted(set(mine) - set(changed))
    if unchanged:
        print(f"\nunchanged, not sent: {', '.join(unchanged)}")

    if not args.write:
        print("\nDry run. Pass --write to PATCH the fields above.")
        return

    print("\nPATCHing...")
    patch(wa_id, changed)
    time.sleep(THROTTLE)

    after = fetch(wa_id)
    failed = [k for k, v in changed.items() if normalise(after.get(k) or "") != normalise(v)]
    if failed:
        print(f"\n{len(failed)} field(s) did NOT land: {', '.join(failed)}")
        sys.exit(1)
    print(f"all {len(changed)} field(s) verified on the site")

    cached_path.write_text(json.dumps(after, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"cache refreshed: {cached_path.relative_to(HERE)}")


if __name__ == "__main__":
    main()
