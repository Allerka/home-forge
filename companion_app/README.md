# Home Forge: technical guide

This guide covers how the app is built: its parts, the data it keeps, its
command-line tools and its tests. The repository's main README covers what the
app does, installing it and running it.

## How the parts fit together

Home Forge has four parts:

- **`wa/`**, a plain Python package that does the actual work: reading and
  writing article files, building what gets sent to World Anvil, and talking to
  the API. It imports no web framework, so the command-line tools and the test
  suite can use it directly.
- **`api/`**, a FastAPI backend on port 8766. It exposes `wa/` to the browser
  over HTTP and adds the work that spans several articles, such as publishing
  the whole world.
- **`web/`**, the editor itself: React, TypeScript and Tailwind, built with
  Vite and served on port 5173. Vite forwards every `/api` request to the
  backend, so the browser only ever talks to 5173.
- **`../tools/wa_bbcode.py`**, the converter between the markdown in
  `canon.md` and the BBCode World Anvil stores. Everything that reads or
  writes article text goes through it.

There is no database. The article files are the data, and `state/manifest.json`
records what was last published for each article.

### What happens when an article is published

1. The editor saves a field to the article's `canon.md`. The converter
   regenerates `wa-article.bbcode` next to it.
2. On publish, the backend reads the live article from World Anvil and compares
   its `updateDate` with the one in the manifest. If they differ, someone has
   changed the article on the site, and the publish stops.
3. Only the fields whose text differs from the live copy are sent, as a
   `PATCH` request.
4. The article is read back and each sent field is compared with what was
   sent. Any field that did not save is reported.
5. The manifest row is updated with the new hash and `updateDate`, and the
   article's files and its manifest row are committed to git together.

A pull runs the other way. It reads the live article, shows the fields where
the site's text differs from the file, and writes the chosen ones into
`canon.md`. A field that is empty on the site never empties the local one.

## Layout

```
companion_app/
  api/          FastAPI backend
  wa/           the core package, used by everything else
  web/          the editor (React)
  checks/       the selftest's checks, one module per subject
  scripts/      tools run by hand, which nothing imports
  docs/         design notes and World Anvil references
  schemas/      cached articles and lists copied from the World Anvil editor
  state/        records the app writes; never edited by hand
  selftest.py, selftest_live.py, selftest_writes.py
  start.bat, deploy.bat
```

### `api/`

| Module | Purpose |
|---|---|
| `main.py` | Every HTTP route. It parses requests, calls the other modules and turns errors into responses. |
| `entities.py` | Reading and writing `canon.md` files in the shape the editor uses. |
| `publish.py` | Publishing, pulling, creating articles and categories, and the guards around them. |
| `sync.py` | The full comparison between the local files and World Anvil, and settling each difference. |
| `jobs.py` | The single long-running job (publish all, check all) the backend allows at once. |
| `records.py` | Commits files the app writes outside a publish, a few seconds after each save. |
| `changes.py` | Lists and commits the work done in offline mode. |
| `chronicle.py`, `chronology.py`, `legacy_chronology.py` | The two chronologies: dated entries in markdown and the World Anvil timelines they publish to. |
| `todo.py` | The to-do page: empty, thin or unfinished articles, worked out from the files. |

### `wa/`

| Module | Purpose |
|---|---|
| `templates.py` | The registry of every World Anvil template and its fields, parsed from `docs/TEMPLATES.md`. Every other module reads fields through it. |
| `push.py`, `create.py` | Sending an article to World Anvil, and creating a new one. |
| `manifest.py` | The per-article record of what was last published, and what has changed since. |
| `env.py`, `reading.py` | Credentials, offline mode, and retrying reads when World Anvil is slow or rate-limiting. |
| `bootstrap.py` | Creating local article folders from a downloaded copy of the world. |
| `categories.py`, `titles.py` | The world's categories and article titles as World Anvil currently lists them. |
| `sidebar.py`, `pairs.py`, `properties.py` | Sidebar values, link fields World Anvil stores on both articles, and article properties such as icon and category. |
| `autolink.py`, `mentions.py` | Adding article links to text, and bringing links made on the site back into the files. |
| `images.py`, `covers.py`, `icons.py` | Images and covers, and the icon picker's list. |
| `lineage.py`, `spouses.py` | Parents read from the site, and spouses kept locally because the API does not provide them. |
| `maps.py`, `boards.py`, `homepage.py`, `todos.py`, `settings.py`, `world.py` | Map pins, discussion boards, the world's front-page list, its to-do list, its settings, and its own descriptive text. |
| `fieldsets.py`, `retire.py` | Fields set aside for a kind of article, and moving aside cached articles the site no longer has. |

### `web/src/`

One component per screen or panel, named for what it shows: `Publish.tsx`,
`PublishAll.tsx`, `Chronology.tsx`, `SyncPage.tsx`, `Sidebar.tsx` and so on.
`App.tsx` holds the routing, `api.ts` every call to the backend, and
`route.ts` how each screen maps to an address (`/e/<article>`, `/todo`,
`/chronology`, `/publish`), so a reload returns to the same screen. Each
component's tests sit beside it as `*.test.tsx`.

## Data the app keeps

- **`state/`** holds what the app records about the world: the manifest, the
  chronology records and the front page's list. It is committed to git.
  `state/README.md` describes each file.
- **`schemas/`** holds two kinds of data. `schemas/articles/` is a cache of the
  live articles, which git ignores, because the app can download it again.
  The files starting with `_` are lists the API does not provide, copied from
  the World Anvil editor by hand, such as drop-down options, timeline entry
  types and the prompt shown under each field. Those are committed, since they
  cannot be downloaded.
- **`.env`** holds the credentials and is ignored by git.

## Offline mode

When the environment variable `MERIDIA_OFFLINE` is set, `wa/env.py` hands out
placeholder credentials and refuses every request to World Anvil before it is
sent. The editor still works on the files; publishing and pulling are blocked.
Every request to World Anvil goes through the `requests` library for this
reason, and new code that contacts the site must use it too.

`start.bat` starts the backend in offline mode by default, because the author
runs the live copy of the app on a home server and edits on other computers.
If you run Home Forge on one computer, start it with `start.bat /online` so it
can publish. `start.bat /nobrowser` starts it without opening a browser tab.

## Running it during development

- The backend does not reload itself when Python files change. Stop it and run
  `start.bat` again. The editor checks whether the backend's code matches the
  files on disk (`GET /api/health`) and shows a banner when it does not.
- Uvicorn's `--reload` option does not work reliably on Windows, and can leave
  an old process serving outdated code on the same port.
- The API only listens on localhost and has no login.

## Command-line tools

Run these from the `companion_app` folder with the virtual environment's
Python. The tools in `wa/` must be run as modules (`python -m wa.push`). Every
tool that changes something on World Anvil or in your files only reports what
it would do, until you add `--write`.

**Starting from an existing world**

| Command | What it does |
|---|---|
| `python scripts/wa_fetch.py <world-id>` | Downloads every article in the world into `schemas/articles/`. |
| `python -m wa.bootstrap [--only <name>] [--refresh] [--write]` | Creates a folder and `canon.md` for each downloaded article. `--refresh` rewrites folders that already exist. |
| `python scripts/wa_discover.py <world-id>` | Reads the fields each template returns and writes `docs/TEMPLATES_API.md`. Run it when World Anvil changes a template. Writes nothing to the site. |

**Publishing**

| Command | What it does |
|---|---|
| `python -m wa.push <article> [--write]` | Publishes one article. |
| `python -m wa.create <article> --world <world-id> [--title ...] [--template-type ...] [--write]` | Creates an article on World Anvil from a local file, as a private draft. |
| `python -m wa.manifest status` | Lists the articles that have changed since they were last published. |
| `python -m wa.manifest update` | Records the current state of the files in the manifest. |

**Links, categories and icons**

| Command | What it does |
|---|---|
| `python -m wa.autolink <article> [...] [--write] [--verbose]` | Adds links to other articles in the text. With `--dedupe`, removes repeated links to the same article instead. |
| `python -m wa.mentions <article> [--write]` | Brings links added on the site back into the local file. |
| `python -m wa.categories [--fetch] [--sync]` | Lists the world's categories and where each article is filed. `--fetch` reads the site again first; `--sync` writes each article's category into its frontmatter. |
| `python -m wa.icons [--write]` | Rebuilds the icon picker's list from the bundled icon stylesheets. |

**The converter**, run from the repository root:

| Command | What it does |
|---|---|
| `python tools/wa_bbcode.py check [<article> ...]` | Reports articles whose `.bbcode` is out of date with `canon.md`. |
| `python tools/wa_bbcode.py build [<article> ...]` | Regenerates the `.bbcode` files. |
| `python tools/wa_bbcode.py fields [<article> ...]` | Lists each article's fields with word counts. |
| `python tools/wa_bbcode.py seed <article>` | Creates `canon.md` from an existing `.bbcode`. |
| `python tools/wa_bbcode.py selftest` | Confirms every `.bbcode` regenerates exactly from its `canon.md`. |

`scripts/README.md` covers the remaining scripts, which are for deploying to a
server or are no longer used.

## Tests

| Suite | Needs | What it covers |
|---|---|---|
| `selftest.py` | the world's files | Everything that can be tested locally: the template registry, the converter, saving, publishing against stand-ins for World Anvil, the HTTP routes. |
| `selftest_live.py` | credentials | The reads that can only be checked against World Anvil. Writes nothing. |
| `selftest_writes.py` | credentials | Writes to World Anvil and checks the results. Only reports what it would do until given `--write`. |
| `npm test --prefix web` | Node | The editor's own tests (Vitest), for behavior that only exists in the browser: grouping, error messages, stored preferences, addresses. |

`selftest.py` never contacts World Anvil. Its checks replace the site with
stand-ins. One check sends a request to an address that does not exist
(`not-a-real-host.invalid`), to test how the app reports a site that is not
answering. Run the selftest without offline mode, because offline mode stops
that request before it is sent and the check fails.

The selftest checks, among other things, that:

- every template in the registry has its full set of fields;
- markdown converts to BBCode and back without changes;
- every article resolves to a template, and no two articles claim the same
  World Anvil article;
- saving any field without changing it leaves the file exactly as it was;
- every `.bbcode` regenerates exactly from its `canon.md`;
- creating, renaming and deleting an article work, using a temporary article
  that is removed afterwards;
- a sidebar value reaches the field its label names, and a drop-down value the
  editor would not accept is never sent;
- a publish commits only that article's files, tested in a temporary
  repository;
- every read-only HTTP route responds, and an unknown article returns 404;
- an emptied field is sent to World Anvil as empty, and a field missing from
  the file is left alone;
- the editor and the publisher agree on where each field ends.

A check must fail only because of a problem in the code. A check that needs a
particular kind of article takes the first one that fits, or builds a temporary
one, and skips with a warning when none exists. Problems in the world's own
content, such as a repeated link, are reported as warnings.

## Deploying to a server

The author runs the live app on a home server, from its own copy of the
repository. `deploy.bat` sends the desktop's commits to the server and brings
the server's commits back, and the server runs `selftest.py` before accepting
a deploy. `docs/HOSTING.md` describes what the server needs, and
`docs/DEPLOYMENT.md` the setup as built.

## Further reading

- `docs/DESIGN.md`: the design decisions, and everything learned about the
  World Anvil API by testing it.
- `docs/TEMPLATES.md`: every field of every template, in the editor's order.
  `wa/templates.py` parses this file, so editing it changes the app.
- `docs/TEMPLATES_API.md`: the fields the API returns for each template.
