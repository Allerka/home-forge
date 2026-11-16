"""Reading from World Anvil, asked again when the site is slow to answer.

A sweep of the corpus is a hundred and more reads in a row, and World Anvil
now and then lets one of them hang past its timeout while answering the next
at once. Given up at the first of those, the sweep stopped there and reported
everything after it as unread.

Only reads go through here. A read asked twice costs a request. A write that
timed out may still have landed, and sending it again could make a second
article or undo an edit made in between, so writes are never repeated.
"""

from __future__ import annotations

import time

# How long to wait before each further try. Two more tries, the second after a
# longer pause, gets past a slow moment without holding a sweep up for long
# when the connection is gone.
PAUSES = (2.0, 6.0)

# Statuses that say the site is briefly broken. Anything else is an answer, and
# asking again would get the same one. A 429 is waited out for every request,
# writes included, by wa.env.wait_when_busy, so it is not repeated here.
PASSING = {500, 502, 503, 504}


def _read(method: str, url: str, **kwargs):  # noqa: ANN202 - a requests.Response
    import requests

    for pause in (*PAUSES, None):
        try:
            # Looked up on each call, so a check that stands in for the
            # library is the one asked.
            answer = getattr(requests, method)(url, **kwargs)
        except (requests.exceptions.Timeout, requests.exceptions.ConnectionError):
            if pause is None:
                raise
        else:
            if answer.status_code not in PASSING or pause is None:
                return answer
        time.sleep(pause)
    raise AssertionError("unreachable")


def get(url: str, **kwargs):  # noqa: ANN201 - a requests.Response
    return _read("get", url, **kwargs)


def listing(url: str, **kwargs):  # noqa: ANN201 - a requests.Response
    """A POST that only reads: the world's list of articles, categories and so on."""
    return _read("post", url, **kwargs)
