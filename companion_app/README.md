# Home Forge

A local editor for the corpus that publishes to World Anvil through the Boromir
v2 API. `canon.md` on disk stays authoritative; the site is written from it.

## Running it

Double-click `companion_app/start.bat`. It starts whichever of the two servers
is not already running, each in its own window, and opens the page if the editor
was not already up. A server already listening is left alone, so running it
twice is harmless — which is what makes it the way to bring the backend back
after stopping it for a Python change, without collecting browser tabs.

`start.bat /nobrowser` never opens one.

The live app runs on the home server (`docs/DEPLOYMENT.md`), so `start.bat`
starts the backend in offline mode: files are edited on this computer, and
nothing reaches World Anvil. `start.bat /online` lifts that, for when the
server cannot be used. `docs/HOSTING.md` section 2 says why.

Two processes, if starting them by hand from the repository root:

```
companion_app/.venv/Scripts/python.exe -m uvicorn api.main:app --app-dir companion_app --port 8766
npm run dev --prefix companion_app/web
```

Then open http://localhost:5173. The frontend proxies `/api` to the backend, so
only that one address matters. Both are also in `.claude/launch.json`.

The backend does not reload itself, so a change to Python needs its window
stopped and `start.bat` run again. The page says so rather than leaving it to
be found out: it asks the backend whether the code it is running still matches
the files on disk, and raises a banner when it does not. It also says plainly
when the backend is not answering at all, and picks up on its own when it
comes back.

Each screen has its own address — `/e/norland`, `/todo`, `/chronology`,
`/publish` — so a reload comes back to what was open.

The API binds to localhost and has no authentication of its own. It is a
single-user tool reading and writing files this user already owns.

## Credentials

`WA_APP_KEY` and `WA_AUTH_TOKEN`, from the environment or from a gitignored
`.env` beside this file. The editor opens and edits without them; only the
publish path needs them, and it says so plainly when they are missing.

## What the editor does

- Lists every entity under its World Anvil category, nested and collapsible the
  way the site files them, marking what has drifted from the manifest. Stubs are
  hidden by default, the corpus folder is the other grouping, and which headings
  are folded is remembered.
- Edits each template field, with a word count and a per-field BBCode preview
  showing exactly what will be sent.
- Edits the Vital Statistics block as label/value pairs, which is what the
  World Anvil sidebar wants, offering the labels the template has and the
  options each one accepts.
- Checks an article against the live copy and reports which fields differ.
  Pushing is a separate, second action.
- Pulls the other way for an article edited on the site: it shows what World
  Anvil holds that the file does not, writes it in on a second press, and
  commits the result. No local field is ever emptied by a pull.
- Publishes the whole corpus from one page, entity by entity, with the same
  guards a single push has. The check, the push and the pull run on the
  backend, so other screens can be opened while they go: a strip at the top of
  every screen shows how far one has got, and the page picks it back up.
- Brings many back the other way. A check can only say that an article moved
  on the site, because it is working out what the file would send; asking the
  other way round names the fields, and pulls the chosen ones in one press.
- Edits the chronology against the markdown that owns the dates, and holds a
  to-do page listing what is empty, thin, or waiting on a decision.

A save touches only the fields it is given, and saving a field back unchanged
leaves the file byte for byte as it was. Saving also regenerates the entity's
`.bbcode`, and a push that lands commits that entity's files and the manifest
row recording it, by path, so nothing else in the tree is swept along.

## Command line

Everything the editor does is also a script, and some things only exist there.

| Script | What it does |
|---|---|
| `selftest.py` | Every invariant below. Local only, no network, no credentials needed. |
| `scripts/wa_fetch.py` | Caches every article in a world at granularity 2. |
| `wa/bootstrap.py` | Seeds local files from the cache. `--refresh` rewrites seeded files. |
| `wa/push.py` | Pushes one entity. Dry run without `--write`. |
| `wa/create.py` | Creates an article from a local file, as a private draft. |
| `wa/autolink.py` | Generates mentions. `--dedupe` reports or removes repeats. |
| `wa/mentions.py` | Folds mentions made on the site back into canon. |
| `wa/manifest.py` | `status` shows what has changed; `update` records it. |
| `wa/categories.py` | Lists the world's categories and where each article is filed. |
| `wa/icons.py` | Builds the icon picker's list from the vendored stylesheets. |

`../tools/wa_bbcode.py` holds the converter and is shared by all of them.
`scripts/` holds three more that nothing imports; `scripts/README.md` says
which of those are still worth running.

## Layout

```
companion_app/
  api/        the HTTP layer, thin, holding no logic of its own
  wa/         the World Anvil side: no web framework, imported by everything
  checks/     the suite, one module per subject
  scripts/    run by hand, imported by nothing
  state/      what the tool records; nothing here is hand-edited
  docs/       DESIGN.md and the two template references
  schemas/    the article cache and the captured drop-down lists
  web/        the editor
  selftest.py selftest_live.py selftest_writes.py start.bat
```

`wa/` is bound as `from wa import images as wa_images` rather than `import
wa.images`, because a function that imports a submodule lazily makes `wa`
local to the whole function — and two of these modules read credentials as
they load, so lazy importing is not optional.

## Tests

Three Python suites and one for the editor. Only one of the four touches the
network without being asked to.

```
companion_app/.venv/Scripts/python.exe companion_app/selftest.py
companion_app/.venv/Scripts/python.exe companion_app/selftest_live.py
companion_app/.venv/Scripts/python.exe companion_app/selftest_writes.py
npm test --prefix companion_app/web
```

`selftest.py` is local and needs no credentials: 515 checks over every entity,
every template and the converter. `selftest_live.py` performs the reads that
cannot be checked without World Anvil, and writes nothing.
`selftest_writes.py` is the only file here that changes anything on the site,
and it is a dry run until `--write`.

The editor's own suite — 374 tests across 19 files — covers the parts that
only exist in the browser: how the article list groups and folds, what a
failed call says to a person, which stored settings are trusted, and what each
screen's address means. Four bugs in one day lived in exactly that gap and none
of them were reachable from Python.

## What selftest guarantees

515 checks, none of which touch the network — which is checked by running it
with every outbound request made to raise, not merely intended. Among them:

- Every template in the registry has its full field set.
- Every markup case round-trips through markdown and back unchanged.
- No file holds a carriage return.
- Every entity resolves to a template, and no two claim one article.
- Saving any field on any entity leaves the file byte for byte as it was.
- Every `.bbcode` regenerates from its `canon.md` exactly.
- Creating, renaming and deleting, run against a scratch entity and cleaned up.
- A sidebar row reaches the field its label names, a drop-down value outside the
  editor's list never reaches a payload, and a hand-written panel is not
  composed over.
- A push commits the entity's own files and leaves anything else in the tree
  where it was, run against a scratch repository.
- Every read-only HTTP handler answers, and an unknown entity is a 404.
- A field can be emptied, and the emptiness reaches World Anvil rather than
  being skipped; a heading the file does not carry is left alone.
- The editor and the push agree on where a field ends.
- An article property declared once — an icon, a category — reaches the check,
  the push, the count and the manifest hash without being named in any of them.
- Opening an article reads it from World Anvil once.

## Safety

The tool never issues `DELETE`. Pushing refuses when the remote has changed
since this copy was read, showing both timestamps rather than overwriting.
Creating goes out as a private draft. Every write path is a dry run by default.
