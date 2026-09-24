# Scripts

Command-line tools nothing imports. Everything else under `companion_app/` is a
module the editor or the suite reads; these three are run by hand, and two of
them were run once.

| Script | What it does | Still used |
|---|---|---|
| `wa_fetch.py` | Caches every article in a world at granularity 2, into `schemas/articles/`. | yes, before a re-bootstrap |
| `wa_discover.py` | Read-only schema capture. Writes `docs/TEMPLATES_API.md`. | yes, when a template changes |
| `wa_chronology.py` | The original chronology import. | **no — superseded, and it raises on launch** |

Run them from anywhere; each works out where it lives. That was not true
before they were moved here — `wa_fetch` and `wa_discover` wrote to paths
relative to the shell's working directory, so running either from the
repository root put `schemas/` in the wrong place.

`wa_chronology.py` reads `state/chronology.json` and looks its overlay up by
position. The markdown is authoritative for dates now, and the overlay has
been keyed by date since keying by position put every entry after an insert
out by one. Its own docstring says so at more length. The editor's chronology
page does this job.
