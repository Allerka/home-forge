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

from wa.env import credentials
from wa import reading
from wa import templates as wa_templates

HERE = pathlib.Path(__file__).resolve().parent.parent
REPO = HERE.parent
CACHE = HERE / "schemas" / "articles"
sys.path.insert(0, str(REPO / "tools"))

import wa_bbcode as W  # noqa: E402

# Planning a push needs no credentials, so it lives beside the resolver and
# this module re-exports it for callers that already reach for it here.
from wa.sidebar import (  # noqa: E402,F401
    PANEL_BREAK, PANEL_LABELS, compose_panel, panel_is_composed,
    sidebar_plan, sidebar_rows, sidebar_values, _match_key,
)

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
    r = reading.get(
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
    # A switch arrives from the site as a boolean, and reads as the text a
    # Vital Statistics row holds for it.
    text = re.sub(r"\s+", " ", wa_templates.as_text(text)).strip()
    return re.sub(r"\s*(\[/?(?:ul|ol|li)\])\s*", r"\1", text)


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
        # A heading with nothing under it says the field is empty, and that is
        # sent: it is how a field is cleared on World Anvil. A heading the file
        # does not carry at all says nothing about the field, so it is left out
        # and the site keeps whatever it holds. Without the difference between
        # those two, clearing a field here was invisible to a push and the site
        # went on showing text the file no longer had.
        if label in sections:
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
    from wa import bootstrap as B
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
        remote = wa_templates.as_text(live.get(key))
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


def fetch_history(entry_id: str) -> dict:
    # Granularity 2: characters and organizations are missing below it.
    r = reading.get(f"{BASE}/history", params={"id": entry_id, "granularity": 2},
                     headers=HEADERS, timeout=30)
    r.raise_for_status()
    body = r.json()
    if body.get("success") is False:
        raise RuntimeError(f"history {entry_id} returned success=false")
    return body


def patch_history(entry_id: str, payload: dict) -> dict:
    r = requests.patch(f"{BASE}/history", params={"id": entry_id}, json=payload,
                       headers=WRITE_HEADERS, timeout=30)
    if r.status_code == 422:
        raise RuntimeError(f"422 rejected the entry: {r.text[:400]}")
    r.raise_for_status()
    body = r.json()
    if body.get("success") is False:
        raise RuntimeError(f"PATCH returned success=false: {body}")
    return body
