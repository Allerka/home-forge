"""Create a World Anvil article from a local canon file.

Creates as a private draft. Publishing is left to the author in the editor, so a
new article never appears on the live world without a deliberate act.

Writes the returned article id back into the canon frontmatter as `wa_id`, so
the entity is tracked from the moment it exists.

Usage:
    python wa_create.py <entity> --world <world_id> [--write]
"""

from __future__ import annotations

import argparse
import json
import pathlib
import sys
import time

import requests

from wa_env import credentials

HERE = pathlib.Path(__file__).resolve().parent
REPO = HERE.parent
CACHE = HERE / "schemas" / "articles"
sys.path.insert(0, str(REPO / "tools"))

import wa_bbcode as W  # noqa: E402

BASE = "https://www.worldanvil.com/api/external/boromir"

APP_KEY, AUTH_TOKEN = credentials()
HEADERS = {
    "x-application-key": APP_KEY,
    "x-auth-token": AUTH_TOKEN,
    "Accept": "application/json",
    "User-Agent": "HomeForge (local, 0.1)",
}
WRITE_HEADERS = {**HEADERS, "Content-type": "application/json"}

# Conflict template fields, in editor order. Article Content plus the two groups.
CONFLICT_FIELDS = {
    "Article Content": "content", "Prelude": "prelude", "Deployment": "deployment",
    "Battlefield": "battlefield", "Conditions": "conditions",
    "The Engagement": "engagement", "Outcome": "outcome", "Aftermath": "aftermath",
    "Historical Significance": "history", "Legacy": "legacy",
    "In Literature": "literature", "Technological Advancement": "technology",
    "Footnotes": "footnotes", "Author Notes": "authornotes",
}

VITAL_TO_KEY = {
    "Start Date": "startingDate", "Ending Date": "endingDate",
    "Conflict Result": "result",
}


def frontmatter_value(canon: str, key: str) -> str | None:
    for line in canon.split("\n"):
        if line.startswith(key + ":"):
            return line.split(":", 1)[1].strip()
    return None


def build_payload(canon_path: pathlib.Path, world_id: str) -> dict:
    canon = canon_path.read_text(encoding="utf-8")
    template = frontmatter_value(canon, "wa_template") or ""
    if template.lower() != "militaryconflict":
        sys.exit(f"only the Conflict template is mapped here, got {template!r}")

    sections = W.split_sections(canon)
    payload: dict = {
        "title": canon_path.parent.name.replace("-", " ").title(),
        "templateType": template,
        "world": {"id": world_id},
        "state": "private",
        "isDraft": True,
        "isWip": True,
    }
    for label, key in CONFLICT_FIELDS.items():
        body = sections.get(label, "").strip()
        if body:
            payload[key] = W.md_to_bb(body)

    for line in sections.get("Vital Statistics", "").split("\n"):
        line = line.strip()
        if not line.startswith("- **"):
            continue
        label, _, value = line[4:].partition(":**")
        key = VITAL_TO_KEY.get(label.strip())
        if key and value.strip():
            payload[key] = value.strip()
    return payload


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("entity")
    parser.add_argument("--world", required=True)
    parser.add_argument("--title")
    parser.add_argument("--template-type")
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args()

    canon_path = next(REPO.glob(f"*/*/{args.entity}/canon.md"), None)
    if canon_path is None:
        sys.exit(f"no canon.md for entity {args.entity!r}")
    canon = canon_path.read_text(encoding="utf-8")
    if frontmatter_value(canon, "wa_id"):
        sys.exit(f"{args.entity} already has a wa_id; use wa_push.py to update it")

    payload = build_payload(canon_path, args.world)
    if args.title:
        payload["title"] = args.title
    if args.template_type:
        payload["templateType"] = args.template_type

    print(f"PUT /article  ->  world {args.world}")
    for key, value in payload.items():
        shown = json.dumps(value) if not isinstance(value, str) else value.replace("\n", " ")
        print(f"  {key:16} {shown[:88]}")

    if not args.write:
        print("\nDry run. Pass --write to create the article.")
        return

    response = requests.put(f"{BASE}/article", json=payload, headers=WRITE_HEADERS, timeout=30)
    if response.status_code == 422:
        sys.exit(f"422 rejected the payload: {response.text[:600]}")
    response.raise_for_status()
    body = response.json()
    if body.get("success") is False:
        sys.exit(f"PUT returned success=false: {body}")

    article_id = body.get("id")
    if not article_id:
        sys.exit(f"created, but no id came back: {json.dumps(body)[:400]}")
    print(f"\ncreated article {article_id}")

    time.sleep(0.5)
    fetched = requests.get(
        f"{BASE}/article", params={"id": article_id, "granularity": 2},
        headers=HEADERS, timeout=30,
    ).json()
    landed = [k for k in payload if k not in ("world",) and fetched.get(k)]
    missing = [k for k in payload if k not in ("world",) and not fetched.get(k)]
    print(f"  {len(landed)} field(s) landed")
    if missing:
        print(f"  {len(missing)} field(s) did NOT land: {', '.join(missing)}")

    updated = canon.replace("wa_template:", f"wa_id: {article_id}\nwa_template:", 1)
    canon_path.write_text(updated, encoding="utf-8", newline="\n")
    (CACHE / f"{article_id}.json").write_text(
        json.dumps(fetched, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    print(f"  wa_id written to {canon_path.relative_to(REPO)} and cached")


if __name__ == "__main__":
    main()
