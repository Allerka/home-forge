"""Credential loading for the World Anvil client, and offline mode.

Reads WA_APP_KEY and WA_AUTH_TOKEN from the process environment, falling back to
a .env file in companion_app/. Values are never printed, logged, or written back
to disk, and never appear in an exception message.

In offline mode the credentials are never read, and no HTTP request leaves the
process at all.
"""

from __future__ import annotations

import os
import pathlib

ENV_PATH = pathlib.Path(__file__).resolve().parent.parent / ".env"
REQUIRED = ("WA_APP_KEY", "WA_AUTH_TOKEN")

# Set by start.bat on a desktop. The app lives on the server, which publishes
# and commits; a desktop copy that also wrote to World Anvil would record
# timestamps the server has never seen, and its next publish there would be
# refused as a conflict. Offline, a desktop still edits files, and nothing it
# does reaches the site.
OFFLINE_FLAG = "MERIDIA_OFFLINE"
OFFLINE_REASON = ("Offline mode: this copy of the app does not contact World Anvil. "
                  "Commit and deploy the change, then publish from the server.")
# Stands in for both credentials offline. wa/push and wa/create build their
# headers as they load, and wa/manifest imports wa/push, so refusing to return
# anything here would stop the whole backend from starting.
PLACEHOLDER = "offline"


class Offline(RuntimeError):
    """World Anvil is off limits to this copy of the app."""


def offline() -> bool:
    """Whether this process runs in offline mode. Read from the environment only."""
    return os.environ.get(OFFLINE_FLAG, "").strip() not in ("", "0")


def refuse_requests() -> None:
    """Make every HTTP request made through `requests` fail before it is sent.

    The one layer every call to World Anvil passes through, whichever module
    makes it and however it builds its headers: `requests.get` and the rest
    open a session, and a session sends through HTTPAdapter.send. Called once
    offline mode is known; calling it again changes nothing.
    """
    import requests.adapters

    adapter = requests.adapters.HTTPAdapter
    if getattr(adapter.send, "refuses_offline", False):
        return

    def send(self, request, *args, **kwargs):  # noqa: ANN001, ANN202, ARG001 - HTTPAdapter.send
        raise Offline(OFFLINE_REASON)

    send.refuses_offline = True
    adapter.send = send


def load_env(path: pathlib.Path = ENV_PATH) -> None:
    """Populate os.environ from a .env file. An existing variable always wins."""
    if not path.is_file():
        return
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and not os.environ.get(key):
            os.environ[key] = value


def credentials() -> tuple[str, str]:
    """Return (app_key, auth_token), or exit with a message naming what is missing.

    Offline, returns placeholders without reading anything, and makes sure no
    request can leave, so a header built from them is never sent.
    """
    if offline():
        refuse_requests()
        return PLACEHOLDER, PLACEHOLDER
    load_env()
    missing = [name for name in REQUIRED if not os.environ.get(name)]
    if missing:
        raise SystemExit(
            "Missing credential(s): "
            + ", ".join(missing)
            + f"\nSet them in the environment, or write them as NAME=value lines in\n"
            f"{ENV_PATH}\nThat path is gitignored."
        )
    return os.environ["WA_APP_KEY"], os.environ["WA_AUTH_TOKEN"]
