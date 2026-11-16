"""Credential loading for the World Anvil client, and offline mode.

Reads WA_APP_KEY and WA_AUTH_TOKEN from the process environment, falling back to
a .env file in companion_app/. Values are never printed, logged, or written back
to disk, and never appear in an exception message.

In offline mode the credentials are never read, and no HTTP request leaves the
process at all.
"""

from __future__ import annotations

import logging
import os
import pathlib
import time

log = logging.getLogger(__name__)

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


# How long to wait before each further try when World Anvil answers 429, Too
# Many Requests, unless its Retry-After header names a wait of its own.
BUSY_PAUSES = (2.0, 6.0, 15.0)
# The longest Retry-After honoured, so one answer cannot hold a request for long.
BUSY_LONGEST = 60.0
# Looked up on each wait, so a check can stand in for it without touching the
# time module the rest of the process shares.
_sleep = time.sleep


def _busy_wait(answer, fallback: float) -> float:  # noqa: ANN001 - a requests.Response
    """The pause before asking again: Retry-After in seconds if given, else fallback."""
    try:
        return min(float(answer.headers.get("Retry-After", "")), BUSY_LONGEST)
    except ValueError:
        return fallback


def _waiting(send):  # noqa: ANN001, ANN202 - HTTPAdapter.send, and its replacement
    """Wrap an adapter's send so a 429 is waited out and the request sent again.

    A 429 turns a request away before World Anvil acts on it, so sending it
    again is safe for a write as much as a read. That is the one case: a write
    that timed out or failed may still have landed, and is never repeated.
    """
    def wrapped(self, request, *args, **kwargs):  # noqa: ANN001, ANN202
        for pause in (*BUSY_PAUSES, None):
            answer = send(self, request, *args, **kwargs)
            if answer.status_code != 429 or pause is None:
                return answer
            wait = _busy_wait(answer, pause)
            log.warning("World Anvil is busy (429) on %s %s; trying again in %.0fs",
                        request.method, request.path_url.split("?")[0], wait)
            answer.close()
            _sleep(wait)
        raise AssertionError("unreachable")

    wrapped.waits_when_busy = True
    return wrapped


def wait_when_busy() -> None:
    """Make every request through `requests` wait out a 429 and go again.

    Installed at the same layer as refuse_requests, so it reaches every module
    and script however it builds its call. Does nothing offline, where nothing
    is sent, or a second time.
    """
    import requests.adapters

    adapter = requests.adapters.HTTPAdapter
    if getattr(adapter.send, "refuses_offline", False) or getattr(
            adapter.send, "waits_when_busy", False):
        return
    adapter.send = _waiting(adapter.send)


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
    wait_when_busy()
    return os.environ["WA_APP_KEY"], os.environ["WA_AUTH_TOKEN"]
