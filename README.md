# Home Forge

A locally run editor for a [World Anvil](https://www.worldanvil.com) world.

Home Forge keeps a world as plain markdown files under git, one folder per
article, and publishes them to World Anvil through its Boromir v2 API. The
files on disk are the authoritative copy. The site is written from them, and
edits made on the site can be pulled back in.

It was built for one author's world and is shared as it stands. Expect to read
some code before it fits yours; see [Status](#status).

## What it does

- Lists every article under its World Anvil category, marking what has changed
  since it was last published.
- Edits each template field on its own, with a word count and a preview of the
  exact BBCode that will be sent.
- Edits sidebar values as label and value pairs, offering only the options the
  World Anvil editor accepts for each field.
- Compares an article with the live copy and names the fields that differ.
  Publishing is a separate, second step.
- Pulls edits made on the site back into the files, and never empties a local
  field to do it.
- Publishes the whole world in one pass, with the same safeguards as a single
  article.
- Edits a chronology kept in markdown and publishes it as World Anvil timeline
  entries.
- Inserts article links (`@[Title](type:id)`) as you type, and finds names in
  the text that could be linked.
- Commits each article's files to git when its publish lands.

### Safety

- Home Forge never sends a delete request to World Anvil.
- A publish is refused when the article has changed on the site since it was
  last read, and both timestamps are shown.
- Every field sent is read back to confirm it landed.
- New articles go out as private drafts.
- Command-line write tools are dry runs unless given `--write`.

## Requirements

- Python 3.12 or later
- Node.js 20 or later
- git
- A World Anvil application key and user authentication token. API access
  depends on your World Anvil membership; check their current terms.

Development has been on Windows, which is why there are `.bat` launchers. The
Python and the web app are not Windows-specific.

## Setup

```
git clone https://github.com/allerka/home-forge.git
cd home-forge

python -m venv companion_app/.venv
companion_app/.venv/Scripts/pip install -r companion_app/requirements.txt   # Windows
companion_app/.venv/bin/pip install -r companion_app/requirements.txt       # macOS, Linux

npm install --prefix companion_app/web
```

Put your credentials in `companion_app/.env`, which git ignores:

```
WA_APP_KEY=...
WA_AUTH_TOKEN=...
```

The editor opens and edits without them. Only publishing and pulling need them.

## Running it

On Windows, run `companion_app/start.bat`. Elsewhere, start the two servers
from the repository root:

```
companion_app/.venv/bin/python -m uvicorn api.main:app --app-dir companion_app --port 8766
npm run dev --prefix companion_app/web
```

Then open http://localhost:5173. The API binds to localhost and has no
authentication of its own: it is a single-user tool for files you already own.

`companion_app/README.md` covers the editor, the command-line tools and the
test suites in more depth, and `companion_app/docs/` holds the design notes and
the World Anvil template references.

## Your world's files

Home Forge expects the world beside it in the same repository, one folder per
article, grouped by kind:

```
<world>/
  nations/norland/canon.md
  persons/aldwin-i/canon.md
  ...
```

`canon.md` is the working text: YAML frontmatter, then one `## Heading` per
World Anvil template field. A `wa-article.bbcode` beside it is the generated
copy that gets sent. To start from a world that already exists on World Anvil,
`scripts/wa_fetch.py` caches every article and `wa/bootstrap.py` writes the
folders from that cache.

## Status

Home Forge works day to day for the world it was written for, and several
things in it still assume that world:

- The world's folder name, calendar and a few category names are set in code.
- The selftest runs against the world's files, so in a fresh clone with no
  world beside it about 55 of its checks fail. The rest pass.
- The template references in `companion_app/docs/` were captured from the
  World Anvil editor by hand, and will drift as World Anvil changes it.

## Planned additions

- **Multiple worlds.** Choose a world at startup and keep its settings,
  calendar and folder layout in configuration.
- **New World Anvil API features** as they are released, starting with
  whatever the editor can do that the API cannot yet.
- **App organization.** Split the largest modules, move world-specific
  settings into one place, and tidy the layout of `companion_app/`.
- **A sample world**, so a fresh clone runs the full test suite and shows the
  editor with something in it.
- **Cross-platform launchers** alongside `start.bat`.

## License

[MIT](LICENSE).

Font Awesome Free and RPG Awesome are bundled under
`companion_app/web/public/icons/` under their own licenses, which are noted in
their stylesheets.
