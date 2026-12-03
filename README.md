# Home Forge

A locally run editor for a [World Anvil](https://www.worldanvil.com) world.
Runs as a local web app that can publish new or edited articles to an existing
World Anvil world, and which can be run offline. Nothing is published until you
send it.

> **Still in early development.** Features, file formats and setup steps may
> change without notice, and parts of the app still assume the world it was
> written for. Back up your world before trying it on your own.

Home Forge stores a world as markdown files under git, one folder per article,
and publishes them through World Anvil's Boromir v2 API. The files on your disk
are the main copy. Changes made on the World Anvil site can be pulled back into
them.

It was built for one author's world and is shared as it is. Expect to read some
of the code before it fits yours; see [Status](#status).

## Features

- Lists every article under its World Anvil category and marks the ones that
  have changed since they were last published.
- Edits each template field separately, with a word count and a preview of the
  BBCode that will be sent.
- Edits sidebar values as label and value pairs, and only offers the options
  the World Anvil editor accepts for each field.
- Compares an article with the live copy on World Anvil and identifies the
  fields that differ. Publishing is a separate step.
- Pulls changes made on the site back into your files. A pull never empties a
  field you have filled in locally.
- Publishes the whole world in one pass, with the same safeguards as publishing
  a single article.
- Edits a chronology kept in markdown and publishes it as entries on a World
  Anvil timeline.
- Inserts article links (`@[Title](type:id)`) as you type, and suggests names
  in the text that could be linked.
- Commits each article's files to git once it has been published.

### Safety

- Home Forge never deletes an article from World Anvil. Deleting an article in
  the app removes only your local copy.
- Publishing is refused if the article has changed on the site since the app
  last read it. Both timestamps are shown so you can decide what to do.
- Every field sent is read back afterwards to confirm it was saved.
- New articles are created as private drafts.
- The command-line tools that write to World Anvil do nothing until you add
  `--write`.

## Limitations

Some things can only be done in the World Anvil editor, because the API does
not support them:

- **Uploading images.** World Anvil's API cannot upload or replace image files.
  Upload them on the site. Once uploaded, Home Forge can set an image as an
  article's cover, portrait or flag, place it in the text with an `[img:id]`
  tag, and edit its title, description, alt text and credits.
- **Family relationships other than parents.** Spouses, siblings, children and
  relationship notes are set in the character relationships panel in the
  editor, and the API does not return them. Parents can be read.
- **Hiding unused fields.** The editor setting that hides template fields you
  do not use is not available through the API.
- **Chronicles.** Events on a chronicle are added in the chronicle's own
  editor. Home Forge publishes to timelines.
- **Posting on discussion boards as a character.** Board posts can be made as
  your user account only.
- **World exports and backups.** These are started from a form on the site.
- **The Report and Military Conflict templates.** These came back empty in
  testing, so the app does not offer them.
- **Some world settings.** Changing whether the world is public, or its URL,
  is left to the site, where the consequences are explained.

Some lists the editor shows, such as the options in sidebar drop-downs and the
types of timeline entry, are not available from the API either. Home Forge
uses copies taken from the editor by hand, in `companion_app/schemas/` and
`companion_app/state/`. When World Anvil adds new options, those copies need
updating.

## Requirements

- Python 3.12 or later
- Node.js 20 or later
- git
- A World Anvil application key and user authentication token. API access
  depends on your World Anvil membership; check their current terms.

It was developed on Windows, which is why the launchers are `.bat` files. The
Python and the web app also run on macOS and Linux.

## Setup

```
git clone https://github.com/Allerka/home-forge.git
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

The editor works without them. You only need them to publish or pull.

## Running it

On Windows, run `companion_app/start.bat /online`. Without `/online` it starts
in offline mode, where you can edit but not publish or pull. On other systems,
start the two servers from the repository root:

```
companion_app/.venv/bin/python -m uvicorn api.main:app --app-dir companion_app --port 8766
npm run dev --prefix companion_app/web
```

Then open http://localhost:5173. The API only accepts connections from your own
computer and has no login, because it is a single-user tool for your own files.

`companion_app/README.md` is the technical guide: how the app is structured,
the data it keeps, the command-line tools and the test suites. `companion_app/docs/` contains the design notes and
the World Anvil template references.

## Your world's files

Home Forge expects your world in the same repository, one folder per article,
grouped by type:

```
<world>/
  nations/norland/canon.md
  persons/aldwin-i/canon.md
  ...
```

`canon.md` is the file you edit: YAML frontmatter, followed by one `## Heading`
per World Anvil template field. Next to it, `wa-article.bbcode` is the
generated copy that gets sent to World Anvil. If your world already exists on
World Anvil, `scripts/wa_fetch.py` downloads every article and
`wa/bootstrap.py` creates the folders from that download.

## Status

Home Forge is in daily use for the world it was written for, and parts of it
still assume that world:

- The world's folder name, calendar and some category names are set in the
  code.
- The selftest runs against the world's files. In a fresh clone with no world
  beside it, about 55 of its checks fail and the rest pass.
- The template references in `companion_app/docs/` were copied from the World
  Anvil editor by hand, and will go out of date as World Anvil changes it.

## Planned additions

- **Multiple worlds.** Choose a world at startup, with its settings, calendar
  and folder layout kept in configuration.
- **New World Anvil API features** as they are released, starting with the
  limitations listed above.
- **App organization.** Split up the largest modules, gather world-specific
  settings in one place, and tidy the layout of `companion_app/`.
- **A sample world**, so a fresh clone passes the full test suite and the
  editor has something to show.
- **Launchers for macOS and Linux** alongside `start.bat`.

## License

[MIT](LICENSE).

Home Forge is an unofficial fan project, made to work alongside World Anvil.
It is not affiliated with, endorsed by or supported by World Anvil, and makes
no claim to any of World Anvil's rights. World Anvil is a trademark of its
owners. The MIT license covers Home Forge's own code only.

Font Awesome Free and RPG Awesome are included in
`companion_app/web/public/icons/` under their own licenses, which are stated in
their stylesheets.
