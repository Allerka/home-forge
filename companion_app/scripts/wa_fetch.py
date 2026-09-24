"""Fetch every article in a world at granularity 2 and cache it on disk.

Read-only. Issues no PUT, PATCH or DELETE. The cache under schemas/articles/ is
the input to the bootstrap that seeds local files from the site.

Usage:
    python wa_fetch.py <world_id>
"""

from __future__ import annotations

import json
import pathlib
import sys
import time

import requests

HERE = pathlib.Path(__file__).resolve().parent.parent
REPO = HERE.parent
for path in (str(HERE), str(REPO / "tools")):
    if path not in sys.path:
        sys.path.insert(0, path)

from wa_env import credentials  # noqa: E402

BASE = "https://www.worldanvil.com/api/external/boromir"
OUT = HERE / "schemas" / "articles"
THROTTLE = 0.4

APP_KEY, AUTH_TOKEN = credentials()
HEADERS = {
    "x-application-key": APP_KEY,
    "x-auth-token": AUTH_TOKEN,
    "Accept": "application/json",
    "User-Agent": "HomeForge (local, 0.1)",
}
POST_HEADERS = {**HEADERS, "Content-type": "application/json"}


def list_articles(world_id: str) -> list[dict]:
    out: list[dict] = []
    offset = 0
    while True:
        r = requests.post(
            f"{BASE}/world/articles", params={"id": world_id},
            json={"limit": 50, "offset": offset}, headers=POST_HEADERS, timeout=30,
        )
        r.raise_for_status()
        batch = r.json().get("entities", [])
        out.extend(batch)
        time.sleep(THROTTLE)
        if len(batch) < 50:
            return out
        offset += 50


def fetch(article_id: str) -> dict:
    r = requests.get(
        f"{BASE}/article", params={"id": article_id, "granularity": 2},
        headers=HEADERS, timeout=30,
    )
    r.raise_for_status()
    body = r.json()
    if body.get("success") is False:
        raise RuntimeError(f"article {article_id} returned success=false")
    time.sleep(THROTTLE)
    return body


def main() -> None:
    if len(sys.argv) < 2:
        sys.exit("Usage: python wa_fetch.py <world_id>")
    world_id = sys.argv[1]
    OUT.mkdir(parents=True, exist_ok=True)

    stubs = list_articles(world_id)
    print(f"{len(stubs)} articles listed", flush=True)

    failures: list[tuple[str, str]] = []
    for n, stub in enumerate(stubs, 1):
        try:
            detail = fetch(stub["id"])
        except (requests.HTTPError, RuntimeError) as exc:
            failures.append((stub["id"], str(exc)))
            print(f"  [{n}/{len(stubs)}] FAILED {stub.get('title') or stub['id']}: {exc}", flush=True)
            continue
        (OUT / f"{stub['id']}.json").write_text(
            json.dumps(detail, indent=2, ensure_ascii=False), encoding="utf-8"
        )
        if n % 25 == 0:
            print(f"  [{n}/{len(stubs)}]", flush=True)

    print(f"\ncached {len(stubs) - len(failures)} of {len(stubs)} into {OUT}")
    if failures:
        print(f"{len(failures)} failed:")
        for aid, msg in failures:
            print(f"  {aid}  {msg}")


if __name__ == "__main__":
    main()
