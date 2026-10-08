# State

What the tool has recorded, rather than anything anybody wrote. None of it is
canon and none of it is edited by hand.

| File | Written by | Committed |
|---|---|---|
| `manifest.json` | every push | yes |
| `chronology-overlay.json` | the chronology editor | yes |
| `chronology-state.json` | the original chronology import | no, gitignored |
| `chronology.json` | the original chronology import | yes, and stale |
| `legacy-chronology-overlay.json` | the chronology editor, AD tab | yes |
| `legacy-chronology-state.json` | pushing AD entries | no, gitignored |
| `homepage.json` | the World page's front-page list settings | yes |

`homepage.json` says whether the front page's list of recent articles is kept,
how many articles it shows, and which of the world's four homepage blocks it is
written into. Absent, the list is on, at ten, in the first block.

`manifest.json` is one row per entity: the path, the World Anvil id, a hash of
the publishable fields as they would be sent, and the remote `updateDate` seen
at the last successful push. It is committed so drift detection works on a
fresh clone and so the history records what the site held each time it was
written to.

`chronology-overlay.json` holds the titles and significance values the editor
sets, keyed by date rather than by position — keying by position put every
later entry out by one the first time two entries were inserted.

**`chronology.json` is a stale artefact and nothing reads it but
`scripts/wa_chronology.py`, the one-off importer that wrote it.**
`meridia/_world/World_Chronology.md` is authoritative for dates;
`api/chronology.py` parses that markdown directly. This file had already
drifted to 104 entries against the markdown's 106 when that was found. It is
kept as the record of what the original import sent, not as a source.
