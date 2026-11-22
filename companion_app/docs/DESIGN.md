# Home Forge — Design

A local-first publishing tool for a World Anvil world. Articles, historical
entries and related content are authored as files on disk and pushed to World
Anvil through the Boromir (v2) API. Local files are the authoritative copy.

---

## 1. Goals

- Author everything locally in plain text under version control.
- Publish to World Anvil without touching the web editor.
- Set template fields, tags, categories and publication state from the source file.
- Detect when something on the site has drifted from the local copy.
- Import the existing 104-entry chronology as the first real workload.

**Non-goals for v1:** editing World Anvil content and syncing it back down,
image management, maps, manuscripts, and any form of automatic merge.

---

## 2. Constraints

**Content format.** World Anvil articles are BBCode with a proprietary mention
syntax for cross-references. Local files are Markdown, so a converter sits
between the two. Conversion runs one direction only — local to remote.
Round-tripping BBCode back to Markdown loses fidelity on WA-specific blocks and
is not attempted.

**Authentication.** Two secrets are required: an application key (requested
manually from World Anvil, gated to Grandmaster and above) and a user auth
token. Both come from the environment. Neither is ever written to disk or
committed.

**Rate limits.** The API is rate limited. Every write path throttles and the
push loop is resumable, because a full publish is 100+ sequential requests.

**World export.** The web UI can produce a zip containing the whole world
serialized as JSON plus an HTML rendering, covering articles in all states
including drafts and private. It is capped at roughly once per day depending on
tier, is triggered through a web form rather than the API, and community reports
say world meta is excluded. Treated as a nightly reconciliation and
disaster-recovery input, never as the pre-push freshness check.

**The API cannot start one.** Checked rather than assumed, because the export
is the last place a spouse might be readable from: nothing export-shaped is in
the published spec, and `world/export`, `world/exports`, `export`, `exports`,
`world/backup`, `world/backups`, `backup`, `world/download`, `world/archive`,
`world/dump`, `user/export` and `user/exports` all 404. The form needs a
signed-in web session, and the API credentials do not open one — a rendered
article page answers 403 with them. So an export is something the author
produces, and this tool can only read the file afterwards.

---

## 3. Local file format

One file per article. Markdown body, YAML frontmatter for everything else. The
directory tree mirrors the World Anvil folder/category structure.

```
world/
  history/
    ce-0980-battle-of-ridley.md
  locations/
    norland.md
  people/
    lucilia-norland.md
```

```yaml
---
wa_id: null              # filled in on first successful push; never hand-edited
template: settlement     # World Anvil article template
title: Norland
category: Locations
tags: [city, norland, capital]
state: public            # draft | private | public
fields:                  # template-specific; schema discovered per template
  founding_date: "14 Octavo, CE 191"
  population: "~180,000"
---

Body text in Markdown.

:::bbcode
[container:sidebar]raw BBCode passthrough[/container]
:::
```

The `:::bbcode` fence is the escape hatch for anything Markdown cannot express.
Its contents pass through the converter untouched.

`fields` is deliberately a nested map rather than flat frontmatter keys, so
template-specific data stays separated from tool-level metadata and a template
schema change never collides with a reserved key.

---

## 4. Template schemas

Each World Anvil template — person, settlement, organization, item, historical
entry and so on — carries a different field set, including sidebar and footer
panels. The tool needs a schema per template to know which fields exist and what
values the drop-downs accept.

`TEMPLATES.md` covers this. It was captured from the article editor at World
Anvil 0.9.15.050 and lists every field, in editor order, for all 25 templates
behind the 29 article types, with the internal key and input type for each.
`fields` keys in frontmatter use those internal keys directly.

Three things it does not settle:

- **Editor keys versus API keys.** The reference was read off the editor, not
  off an API response. The two almost certainly agree, but one spot-check
  against a granularity-2 article fetch confirms it before anything is built on
  the assumption.
- **Article-level metadata.** Tags, publication state, category and folder are
  not template fields and do not appear in the reference. Those payload keys
  still come from a live fetch.
- **Historical entries.** Not an article type, so not covered at all. The
  chronology import needs its own capture.

Validation on push happens against the reference, so an unknown key in `fields`
is an error rather than a silently dropped value.

One discrepancy the reference itself flags and leaves open: Organization has no
Wildlife field, yet nation articles contain wildlife text. That text is sitting
in some other field and needs tracing before nation articles round-trip
correctly.

---

## 5. Sync model

Local is authoritative and the remote is never merged into local automatically.
Writing in the other direction is a second, deliberate act with its own button,
described under **Pull** below.

**Manifest** — one row per tracked file, holding the local path, the remote
entity id, the entity type, a hash of the last successfully pushed content, and
the remote `updateDate` observed at that time.

The hash has to cover **everything a push can send**, which is more than the
text in the file. Two parts are worked out rather than read: the rows composed
into the sidebar panel, and the rows naming another article, which go over as
ids. Both were once left out, and the effect was quiet — adding two Vital
Statistics rows left the entity reading as unchanged, so Publish All's default
scope skipped it, nothing was sent, and the push that would have committed the
file never ran. The author had published and the article had not moved.

**Clearing a sidebar value.** A Vital Statistics row written with nothing after
its label (`- **Given Name:**`) clears that field: a text field is sent empty,
a link to one article is sent as `null`, and a link to several as `[]`. A
number is sent as `null` too: the years and Age sit in numeric columns, and an
empty string for one was refused whole with a 422 quoting the database update
(`UPDATE people SET dod = ?, age = ?`). Every empty one reads back as `null`.
Text for one of them ("Unknown" as Conrad LeBlanc's Year of Death) has not been
sent and is not expected to land. With Year of Death and Age both empty the site shows a person as
living and works the age out to the current year, so a death of unknown date
takes an estimated year, and the doubt goes in Circumstances of Death. A row
taken out of the block says nothing about the field, and the site keeps what it
holds, the same difference an empty body heading and a missing one make.
Removing rows from Tai Tzu-Lan's sidebar changed nothing on the article, which
is what prompted this. `null` is the clear World Anvil takes for a parent link;
for the other sidebar links it is the same shape and the read-back confirms it,
the first push of one being its test.

Deleting a row writes it empty when the field is one a push sends and the
article is on World Anvil, and the push takes the row out once the site is
confirmed empty there (`_tidy_clears`, before the hash is recorded), so the
file ends as though the row had simply been deleted. The save does this
itself (`entities.rewrite_sidebar`): the editor empties the row too, but a
value deleted first and the row removed after still dropped it, and Aldwin
I's Given Name and Family Name went on showing on the site. Only the push's
tidying and a sync that takes the site's empty side remove such a row. A missing row is never read as a clear on its
own: many articles hold sidebar values on the site that were never rows in the
file, and a check would offer to wipe them all.

**Titles.** A push sends an article's title only when it was renamed in the app.
The rename keeps the site's old title in the manifest row as `titleWas`, the
row counts as changed while it is there, and the plan offers the new title
under the article's properties. It goes once the site's copy carries the new
title. One the site renamed meanwhile to something else is reported and not
sent. Every other heading is left alone: 24 articles carried a heading that
differed from the site's title with nobody having chosen it ("Meridia" against
"Meridia Moon"), and sending every heading would have renamed those as well.

**Push decision** for each file:

1. No `wa_id` in frontmatter and no manifest row → create (`PUT`).
2. Hash unchanged since last push → skip.
3. Hash changed, remote `updateDate` matches the manifest → update (`PATCH`).
4. Hash changed and remote `updateDate` does not match → **stop and report.**
   Someone opened that article in the web UI. Never overwrite silently.

**Forcing.** The refusal above cannot resolve the case where the local copy is
the one to keep, and that case is common: opening an article in the editor
saves it, which moves the timestamp and can change the article — one visit to
Alex Girard cleared `languages`, a field the API had set, and left a bare
`[right][/right]` in Sidebar Bottom. So a push can be forced, but only as its
own act: the interface shows both timestamps, asks, and the live article is
written whole to `schemas/overwritten/` before anything is sent. That directory
is the one thing under `schemas/` that is committed and cannot be fetched
again — the version it holds stops existing the moment the push lands.

**Pull.** Four forms. A bootstrap that seeds the local tree from the API; a
read-only drift check that compares remote state to the manifest and writes
nothing; a per-article pull that writes what the site holds into the files, for
the case a field was edited in the World Anvil editor; and the same across many
articles at once. The per-article one is the mirror of a push and is checked
before it is taken, the same way:

- The comparison is `status` read the other way round — the same field list,
  the same `normalise`, so what one direction calls a difference the other does
  too. Prose comes back as a `## Label` section, converted BBCode to markdown;
  short values come back as Vital Statistics rows; the icon and the category
  come back as frontmatter.
- **Nothing local is ever emptied.** A field the site holds blank while the file
  has text is reported and left, because a blank there means "never pushed" as
  often as it means "cleared on purpose", and the file is where the writing is.
- An open block holding rows this tool composed is not read back. The rows are
  already in Vital Statistics, and taking the block as prose would put a second
  copy of them in the file.
- **A check cannot say what moved on the site, only that something did.** It
  works out what each file would send, so an article edited in the editor comes
  back as a conflict and a pair of timestamps. The publish page offered the
  titles and the advice to open each one and re-check it, which for a dozen
  articles is a dozen round trips through the editor.

  So the conflicts take a second pass in the other direction: `pull_plan_all`
  reads each with `pull_status` and reports the field labels coming back, the
  ones the site holds empty that will be kept rather than pulled, and whether
  the file has work git has no copy of. `pull_all` then performs the chosen
  ones through the same per-article path, so every guard above still holds.

  Both run the way the bulk check does, as a job on the backend: the page
  says where it has got to, leaving it does not stop the run, a failure on one
  carries on, and an article that goes unanswered is asked again at the end.
  Only three in a row unanswered stop the run, rather than waiting out a
  timeout per article.
- A row is matched to an existing one loosely, on case and punctuation, so
  "Location under" is filled rather than joined by a second "Location Under".
- The file is copied to `schemas/pulled-over/` first when git does not already
  hold it — what is committed is recoverable from the history, and a copy of
  every pull would be noise. That directory stays in the ignored half of
  `schemas/`.
- The result is verified the way a push is: the file is read back and compared
  against the site field by field, and a pull that landed in full commits the
  entity and its manifest row as `Pull <title>`.

**Anything written to World Anvil is read back into what this tool holds.**
Not a nicety: the cached article is what a check compares timestamps against,
so a write that does not refresh it makes the tool's own edit indistinguishable
from somebody editing on the site. Sending an icon did exactly that — the next
check reported the site as newer and refused to push over it. The manifest row
is the other half; an entity whose row is not updated goes on reading as
changed with nothing to send.

Every write path therefore ends in `_cache()` for the article, `record()` for
the manifest, and `refetch_categories()` where a category moved. `selftest.py`
reads `api/publish.py` and fails when a function that writes does not refresh,
with an exemption list that has to give a reason.

**Deletion is out of scope.** The tool never issues `DELETE`. Removing a local
file un-tracks it and leaves the remote article alone.

**A push that lands commits itself.** The entity's own folder and the manifest
row recording the push, by path, through `git commit --only`. Never `add -A`:
whatever else is in flight in the tree stays where it is, staged or not. Three
cases do not commit — a push with a field that did not land, since the file and
the site then disagree and a commit saying otherwise is the record a person
trusts later; a tree with nothing changed in those paths; and any git failure,
which is reported rather than raised, because the article is already published
by then and losing that result to a git problem would be worse.

Two derived files follow canon and are committed with it: the `.bbcode`
publishing copy, regenerated whenever a field is saved, and the manifest hash.
An entity whose edit matches what the site already holds still records, or it
reads as locally changed for good — the push has nothing to send, so nothing
would ever clear the mark. A forced push commits the copy of the live article
it kept in `schemas/overwritten/` in the same commit.

**Everything else the app writes is committed by a sweep, not by its writer.**
Each writer remembering to commit was how files fell through: on 30 September
2026 the chronology and its overlays, the world's prose, `_images.json`, the
copies kept before a forced push, and the old path of a renamed or removed
folder had no commit anywhere in the app. On the server that meant work that
never reached a desktop, and deploys refused over files nobody had committed.
`api/records.py` now commits them. A middleware in `api/main.py` notes every
request that saves something, which is any but a GET. The author asked for a
commit per save rather than per request: a first version counted reads too,
since opening an article writes `_images.json`, and that made commits out of
browsing. Now what a read writes goes in with the next save. One press of
Save sends up to three requests (fields, sidebar, frontmatter), so three
seconds after the saving requests stop, a worker commits what
differs from HEAD under the corpus (`meridia/`, `starverse/`),
`companion_app/state/` and the tracked half of `companion_app/schemas/`, by
path, under the `_WRITING` lock. Removing, renaming and moving an entity name
their paths with `records.touch`, so the old folder, the new one and the
manifest row go in one commit described by what was done ("Rename x to y").
Anything else is subject "Record" and what changed, article titles first
("Record Norland, the chronology and the image addresses"), and the body
names the requests.

An article's edits are swept too, as they are saved. Originally they waited
for the article's publish, and on the server that kept unpublished writing
off every desktop and refused any deploy touching the same file, so the
author chose on 30 September 2026 to sweep them. The "Publish" commit, which
names the fields sent, is still the record of what reached World Anvil; a
"Record" commit says nothing about the site. The manifest is what says what
was published, so it is swept only when touched: a push with a field that did
not land writes its row and deliberately commits nothing. While a publish job
runs, articles are left to it and only the rest is swept. The sweep never
runs in offline mode, where the Commit changes button is the way to commit,
and the suite, which calls modules directly, never reaches it.

With edits swept, the uncommitted mark in the listing is a desktop matter: on
the server it lasts the few seconds before a sweep. Nothing depended on it
there. A check finds unpublished edits through the manifest hash, and a pull
that finds its file committed leaves the copy it would have kept to the
history.

### Full sync

The Sync page (`api/sync.py`) reads every article once and lists each way the
file and the site differ, with both versions: text fields, sidebar values and
links, the title, icon and category, and public/private with Draft. A field
the site holds while the file has no heading or row for it is listed too. A
push never touches one, since a missing heading says nothing about the field,
and that is how Connor's dropped sections stayed on the site.

The author picks a side for each difference. An article is settled only when
every difference in it has one, so the push that follows sends exactly the
file's picks and nothing undecided. Settling reads the article again first and
refuses it if the site's date moved since the scan, or if its differences are
no longer the ones the scan found. With every difference in that reading
decided, the reading becomes the copy the push compares against: the site's
side of each is either coming into the file or being replaced by choice, and
the live article is kept in `schemas/overwritten/` first. The site's picks are
written into the file, the file's side of a missing field becomes an empty
heading or row so the push clears it, the push runs, a state change goes last,
and the article is committed as "Sync <title>" naming which side each field
came from. The composed sidebar panel has only the file's side and shows it
picked. Nothing else is picked for the author: a side left alone because the
other has a problem can be the destructive one. Norland's Notable Members
offered only the file's side, no row at all, because two articles are titled
Haverly, and taking it would have cleared forty names. A difference where the
file has no heading or row can instead be left as it is, since a push then
leaves the field alone; any other would be sent by the push regardless.

World Anvil keeps most link fields in pairs: a person's Affiliated
Organization shows as the organization's Notable Members, and setting either
end shows on the other. The first scan listed each such link twice, once from
each article, and the files held neither end of most. `wa/pairs.py` holds the
pairs, read from the saved copies on 19 October 2026 by asking of every link
whether the article it names links back and in which field. Each is written as
the end a person sets and the end it shows on. A link on the end it shows on is
not listed when every article it names is in the corpus, since each of those
offers it on the end that sets it. A link on the end that sets it is not listed
when the other article's file already names this one. Push and pull are
unchanged: a row on either end sends the same relationship.

---

## 6. Application structure

Two processes. A FastAPI backend on uvicorn at 127.0.0.1:8766, and a Vite dev
server at 5173 serving React, TypeScript and Tailwind, which proxies `/api` to
the backend so the browser sees one origin.

Core logic is a plain Python package with no web framework in it: the API
client, the converter, frontmatter parsing, template registry, sidebar
resolution, sync decisions. `api/` is a thin HTTP layer over it — `entities`,
`publish`, `chronology`, `todo`. The same modules are the CLI tools and are
what `selftest.py` exercises, so nothing the app does is reachable only through
a browser.

- **State:** no database. The corpus files are authoritative.
  `state/manifest.json` holds one row per entity with the `wa_id`, a hash of
  the last pushed content, and the remote `updateDate` seen at that time.
  `schemas/articles/` caches every article at granularity 2; `_choices.json`
  and `_types.json` hold the drop-down options and type taxonomies captured
  from the editor.
- **CLI:** `scripts/wa_fetch.py`, `scripts/wa_discover.py`,
  `scripts/wa_chronology.py`, and `wa/bootstrap.py`, `wa/push.py`,
  `wa/create.py`, `wa/autolink.py`, `wa/categories.py`, with
  `tools/wa_bbcode.py` for
  the derivation.
- **Where things sit.** `api/` is the HTTP layer, `wa/` the core, `checks/`
  the suite, `scripts/` what is run by hand and imported by nothing, `state/`
  what the tool records, `docs/` this and the template references. Everything
  but those and `schemas/`, `web/`, two markdown files, three suite entry
  points and `start.bat` used to be loose at the app root — 34 files, with the
  core indistinguishable at a glance from the tests.

  **`wa/` is bound as `from wa import images as wa_images`.** `import
  wa.images` reads better and does not work: a function that imports a
  submodule lazily makes `wa` local to that whole function, so an earlier
  `wa.templates.x` in it raises `UnboundLocalError`. Fifty-five functions
  import lazily, because `wa/push.py` and `wa/create.py` read credentials as
  they load and the editor has to keep working for somebody who has set none —
  which is what `_push_module()` in `api/publish.py` is for. Binding the
  submodule leaves no `wa` to shadow.
- **Credentials** are read from the environment by the backend and never reach
  the browser, which is one of the reasons the backend exists at all.
- **Hosting.** The app can run from a working copy on a home server, updated
  from a desktop by `scripts/deploy.py`. The app commits where it runs, so a
  deploy merges the server's commits back before pushing, and the server only
  fast-forwards to a commit whose suite passed in a throwaway worktree.
  `docs/HOSTING.md` holds the requirements and the setup.

`wa_push` is dry-run by default and requires an explicit flag to write. The
app's own push path is explicit by construction: reading a plan and sending it
are separate calls.

Django and MySQL were the original plan, recorded through section 5 above. They
were dropped before anything was built: the state that would have gone in a
database is a hash and a timestamp per entity, which is a JSON file, and the
admin interface they were chosen for was not the interface this needed.

---

## 7. Phasing

1. **Discovery.** Auth working, identity and world listing, one article of each
   template fetched at granularity 2, schemas written. No writes.
2. **Bootstrap.** Pull existing content down into the local tree. Confirms the
   converter's input assumptions and gives a real corpus to test against.
3. **Chronology import.** Push the 104 historical entries. Known data, single
   entity type, self-contained. This is the first write path and the first real
   test of the push loop and throttling.
4. **Articles.** Full template coverage, categories, tags, publication state.
5. **Cross-references.** Resolve `[[Article Name]]` style links in Markdown into
   World Anvil mention syntax against the local manifest. Unresolvable names are
   reported, never silently emitted as plain text.
6. **Interface polish and nightly reconciliation** against the world export.

---

## 8. Chronology data

`chronology.json` holds 104 entries, sorted, with the Part 1 revisions applied.
Per entry: `title`, `year`, `month`, `day_start`, `day_end`, `utd_start`,
`utd_end`, `short`, `full`.

Calendar: ten 28-day months — Primo, Secundo, Tertio, Quarto, Quinto, Sexto, Septimo,
Octavo, Nono, Decimo — giving a 280-day year. First year is CE 1; there is no
year zero. Weekdays are undefined in the calendar config. `utd_start` is
day-of-year, 1 through 280.

`short` is the first sentence, `full` is the entire entry body. Three entries
span two or three days and carry a `day_end`.

Deferred by decision, not oversight: the CE 492 Joining and the CE 685 Third
Barbarian Wars outbreak (both lack a day and month), and the optional closing
paragraph on the CE 980 Ridley entry.

---

## 9. Discovery results

Phase 1 ran against the live world on 14 September 2026. Meridia is world
`502ff6e8-1055-4223-bf20-6cff5e2d49db`. Findings, all from granularity-2
responses:

**`TEMPLATES.md` is accurate.** Every key on a live Organization and Settlement
response matches the reference, `territory`, `agricultureAndIndustry`,
`publicAgenda`, `tradeAndTransport`, `technology`, `gazetteer`, `defences` and
`geography` included. The editor keys and the API payload keys are the same
names. Nothing in the reference needed correcting.

**`templateType` names the template**, lower case, alongside `entityClass` in
CamelCase. Neither appears on the stubs returned by `POST /world/articles`;
only `entityClass` does. A template census therefore needs a detail fetch per
article, and the article list can be grouped by `entityClass` instead.

**The article payload is a flat superset.** All 142 keys come back on every
article with `null` for the fields that template does not use. An unknown key
cannot be detected by its absence, so validation against `TEMPLATES.md` on the
way out stays necessary.

**Wildlife lives in `territory`**, written as a `[b]Wildlife[/b]` subsection.
Confirmed against Norland. The open question is closed and the corpus already
matches.

**`tags` is a delimited string**, not an array. Empty on everything so far.

**`state` is a string on the article payload** — `public` or `private` — and
`isDraft` and `isWip` are separate booleans. Of 154 articles, 129 are public,
25 private, 96 draft and 150 WIP.

**Sidebar link fields take the same shape as a category**: `PATCH /article` with
`{"parent": {"id": "<article uuid>"}}`, confirmed by moving Rivermouth's Location
Under and reading it back. The class named in the editor covers a family rather
than one class — a `search → Location` field holds Settlement and Landmark
articles as well as Location ones, which is how Eastmarch's Capital holds Ironhold.
Every other class in the world matches its name exactly across all 154 articles.

**A `choicesList` field is a plain string on the wire**, not a linked object:
`economicsystem` holds "Mixed economy", `veterancy` holds "Veteran". World Anvil
does not check the value against the drop-down's own list, so whatever is sent
is stored and shown in the editor as an option that does not exist.

**`category` is a linked object** on the payload rather than a separate call.
Writing it takes the same shape: `PATCH /article?id={id}` with
`{"category": {"id": "<category uuid>"}}`, confirmed by moving an article and
reading it back. The id alone is enough; the title and slug are ignored on the
way in. Categories nest through `parent`, which is only visible at granularity
2, and two can carry the same title, so frontmatter stores the full path
(`Locations / Westland / Cities`) and the id is resolved from it at push time.
There is no discovered way to say "no category" — World Anvil's own holding pen
is the Staging Area category, which is named like any other.

**Historical entries** carry the date as separate `year`, `month` and `day`
string fields, with `endingYear`, `endingMonth`, `endingDay` and a `displayRange`
boolean for spans. `type` is `historical`. `significance` is an integer. The body
is `content`; `parsedContent` is the rendered copy. `timelines` is a list. This
maps onto `chronology.json` directly.

**The site holds far more than the corpus.** 154 articles against a local tree
covering six entities, including 88 Person articles that exist nowhere else. For
most of the world the site is the only copy, so "local is authoritative" holds
only for entities the corpus has actually adopted. Everything else needs pulling
down before it can be said to be tracked.

**Drift already exists.** Norland's `footnotes` on the site uses `[h1]` and bare
`-` lines inside a `[ul]`, where the local copy uses `[li]` items. `[h1]` is
outside the four-tag set the corpus documents.

**`templateType` on a create is not always the lower-cased template name.**
`PUT /article` rejected `militaryconflict` with a 422 naming the field, and
accepted `militaryConflict`. Every other template in use is a single lower-case
word, so nothing before this distinguished the two spellings. The accepted value
has to be confirmed per template on first create rather than derived.

**Timelines, chronicles and the calendar.** Four endpoints not in the documented
list, all read-only so far:

- `POST /world/calendars` and `GET /calendar?id=<n>`. The world has one calendar,
  "Common Era", id 100517. Its `months` array holds the ten names in order:
  Primo, Secundo, Tertio, Quarto, Quinto, Sexto, Septimo, Octavo, Nono, Decimo. Note
  the id is an integer, where every other entity uses a uuid.
- `POST /world/chronicles` and `GET /chronicle?id=<uuid>`. One chronicle,
  "History (Chronicle View)", public and currently holding no entries.

Both existing timelines reported `version: "legacy"` when first read and carried
no calendar reference, which is why a historical entry rendered as a bare "3 /2"
instead of a date.

As read on 8 October 2026, that has changed. History (Timeline View) reports
`version: "horae"`, `type: "master"` and the Common Era calendar, and Legacy of
Meridia is also horae; only the Development Changelog is still legacy. A
historical entry carries `timelines` as a list and `lane` as an object keyed by
timeline id, so one entry can sit on several timelines, and the event editor
offers every world timeline for it.

**The chronicle cannot be filled from here.** It holds a timeline of its own,
History of Meridia, which `POST /world/timelines` does not list and the event
editor does not offer, so no historical entry can be placed on it. The chronicle
itself reads back as a title and description only, at every granularity, and
`POST /chronicle/{timelines,histories,events,maps,markers}` all answer 404.
Chronicle events are made in the chronicle's own editor, by hand. The decision
taken: History (Timeline View) stays the full chronology the app keeps in step,
and the chronicle, if used, holds a hand-picked few events with map markers.

This also explains the `/eras` 404: eras belong to the newer system.

**The chronology is imported.** All 104 entries are live on History (Timeline
View), created 14 September 2026. Confirmed: 107 entries on the site against 3
pre-existing, no duplicate ids, and a spot check of four against the source
matches on title, year, month, day and significance.

Settled in the process:

- `month` counts from one. Month 1 renders as Primo once a calendar is linked.
- `significance` is an integer indexed from the top of the editor's list, 0
  Milestone/Era Changing through 5 Not significant.
- A timeline switched from `legacy` to `horae` changes nothing in the API
  contract for a historical entry: same date fields, same `timelines` linkage,
  no calendar reference on the entry itself. `/eras` 404s under both.
- Linking a calendar to the timeline is what makes month names render. Once
  linked, the timeline object carries `calendar: {"id": 100517, ...}`.
- World Anvil's public pages sit behind Cloudflare and return 403 to a plain
  request, so rendering cannot be checked from here. Anything that depends on
  how a page looks needs the author to look at it.

**An article's `state` is the inner door, not the outer one.** The world object
carries its own `state`, and while it is `private` nothing is readable
without a login whatever an individual article says. World Anvil's own
configuration guide puts it plainly: a public world may hold private content,
but "a private world can't have public content", access being given through
subscriber groups instead. The world was private when this was built and is
public now, so an article's own `state` is what decides whether a reader who
is not signed in sees it. The world also carries `articlesPrivateOnCreation`
(false here, so a new article is not forced private), `activateVisibilityToggle`
and an `accessCode` for sharing a private world — that code is a secret and does
not belong in this file or in any output.

**An article is made public or private from the frontmatter panel.** A switch
there sends `PATCH /article` with `{"state": "public"}` or `"private"` and
nothing else, reads the article back through the cache, and writes whatever
the site then holds into the file's `wa_state`. Creating had always sent
`private`, and nothing changed it afterwards. The read-back is the point: World
Anvil answers a write it quietly ignored with the same success as one it
kept, as the calendar setting showed, so the switch says "did not take" when
the site still holds the old value, and commits the file only when the change
landed. Whether a PATCH of `state` is kept had not been tried when this was
built; the first press answers that. The world's own state gates every
article, so a public article in a private world stays unseen.

**Making an article public turns Draft off.** Every article created here
starts as a private Draft (`isDraft: true` in the creating payload), and the
switch at first changed `state` alone. On 29 September nineteen articles
switched to public were all still Drafts and none showed on the site; World
Anvil's own guides describe Draft as hiding an article. So going public sends
`isDraft: false` with it and is only called done when both read back; going
private leaves Draft alone. The panel says when an article is public and still
a Draft, with a way to take it out. The first press of the switch kept `state`,
which answered whether a PATCH of it holds.

**How a new article goes out is chosen when it is made.** The New dialog asks
public or private, and Draft or not, and writes the answer into the file as
`wa_state` and `wa_draft`; the frontmatter panel can change it until the
article is created. The creating request sends it — a file with neither goes
as a private Draft, as every article did before — and creation reads back
what the site holds and writes that into the same two keys, which from then
on say what the site holds and are changed only by the switch.

`isDraft` and `isWip` are two further flags, independent of `state` and of each
other; all four combinations exist in this world. World Anvil's own guides
describe WIP as having no functional effect at all, a marker that drives a list
of unfinished articles. They describe Draft as hiding an article, which does not
square with the 73 articles here that are `public` and `isDraft` together.
Whether Draft gates anything cannot be settled from here: the public pages sit
behind Cloudflare, which refuses an automated fetch of any World Anvil page, so
it needs a person looking at a public, Draft article in a logged-out browser.

**The chronology's source is the markdown, not the JSON.**
`meridia/_world/World_Chronology.md` is authoritative for dates, so
`api/chronology.py` parses it and `chronology.json` is a stale artefact of the
original import. Nothing regenerated that file and it had drifted to 104
entries against the markdown's 106. Entries are keyed by date, `YEAR-Month-DAY`,
because titles, significance and the record of what is live were all keyed by
position and inserting two entries put every later one out by one.

**An entry's Type and links.** Read from Sample Event, which the author made
in the editor on 29 September 2026 with every field filled.

- **Type** is `category`, an object of class `HistoricalEntryCategory` with an
  id and a title, such as "Disaster / Destruction". It is not `type`, which is
  the entry's kind, always `historical`. The author reports Type can be changed
  after creation in the editor.
- **Links:** `article`, `location` and `species` hold one linked object each,
  and `characters` and `organizations` hold lists. The lists are missing below
  granularity 2, so an entry is read back at 2.
- **Not offered:** `report` and `militaryConflict` came back empty with every
  field filled, so the editor does not offer them and neither does the app.

No endpoint lists the Types, and the entries listing does not carry them, nor
does the editor page's HTML: the editor is a React app that loads them into its
own state. The author read all 50 out of that state on 1 October 2026, and
they are in `state/history-types.json`, which is tracked so the server has
them. "Disaster / Destruction" in that list carries the id Sample Event
returned through the API. A Type a live entry is read back with is added to
the file if it is new.

Links are kept in the overlay under `related`, per entry, as id and title.
Only a field set in the app is sent, so a link made in the editor stays until
it is set here. A link taken off is sent as null or [], and the read-back
compares ids. The first update carrying links is the first test of that write
shape. Before it, the shape was known only from reading.

**The two chronologies are one piece of code.** `api/chronicle.py` holds a
`Chronicle`: parsing the file, the overlay of titles, significance, Type and
links, rewriting the file, moving a date with its sidecars, and what is sent.
`api/chronology.py` (Common Era) and `api/legacy_chronology.py` (AD) each name
their files, their timeline and a calendar, which says how a date is written:
ten months of 28 days for Common Era, a year alone for AD. They had been two
copies that drifted, so the AD one had no links, no new entries and no moved
dates. The routes are one set under `/api/chronology/{book}`, `ce` or `ad`, and
the page is one `ChronologyBook` component drawing its date boxes from the
calendar the survey carries. Each file keeps its own state and moves file
(`chronology-moves.json`, `legacy-chronology-moves.json`), both shaped alike:
the entries' ids under `entries`, the timeline's id beside them. The Common Era
state once held its ids at the top level and is read that way until its next
write.

What first stayed apart, and should not have: the Common Era timeline was a
fixed id while the AD one was looked up by title; the two state files had
different shapes; only the AD tab named its timeline; the page placed the era
by asking whether it was "CE"; and each chronology had checks of its own that
asserted different things, so an AD-only check failed a deploy over content.
Now each chronology names its timeline by title and known id, and either is
found on the site the same way if that id is ever missing (`pick_timeline`,
then `check_calendar`, which holds a timeline to its own calendar where that is
known and never to another chronology's). The calendar carries where its era
is written. Every check in `checks/chronology.py` runs against both, asking the
calendar, never the chronology, where the two differ.

Moving a date used to leave the id saved under the old key: the move was
recorded first, and the ids were then read through it, so the old key was
already gone. It was found again only by way of the moves file. The ids as
saved are read now, and the move is written into them.

**A publish check finds the timeline entries to send.** Any check not narrowed
to named articles ends with both timelines (`publish.pending_histories`): new
titled entries to create, and live ones whose update differs from what they
were last sent. What each live entry was last sent is kept by its World Anvil
id in `state/history-sent.json`, which a date change does not move; per
machine, like the ids beside it, since the server pushes. A live entry with
nothing recorded is read from the site once and recorded if it matches, so the
first check reads every live entry and later ones read none that were not
edited. The page sends the ticked ones as one job (`push_histories`), each
created or updated as the chronology page would, and read back.

Moving an entry's date left its title and significance behind. The overlay is
keyed by part (titles, significance, now related) and then by entry, and the
move looked for the entry at the top level. Only the article id in the state
file moved.

**`PUT /history` creates an entry; `PATCH /history?id=` updates one.** On an
update `type` is the single field that is refused, returning 500 where title,
significance, year, month, day, content, world and timelines all return 200. It
is set once at creation and never resent. The entry's `state` is not resent
either, so publishing a draft stays the author's decision.

**The AD chronology has its own timeline.** Legacy of Meridia is dated in AD,
and an entry carries no calendar: it is read in the one its timeline is linked
to. So `api/legacy_chronology.py` parses
`starverse/_world/Legacy_of_Meridia_chronology.md` and sends its entries,
a year and nothing finer, to a timeline titled "Legacy of Meridia". The app
has never created a timeline or linked a calendar through the API, so neither
payload is known; the author makes the timeline on the site and links the AD
calendar there. The first push finds it by title through `POST
/world/timelines`, reads it at granularity 2, and refuses it with no calendar
linked or with Common Era linked. Its id is then kept in
`state/legacy-chronology-state.json`. Creating and updating go through the same
`create_history` and `update_history` as the Common Era entries, told which
chronology they are for. Everything the Common Era tab does, the AD tab does
too. The file's undated entries are counted and left there.

**Timeline entries are created public.** The author's decision of 29 September
2026: an entry is a dated line on a timeline already chosen for publishing,
and the world itself was private then, so nothing reached a reader until the
world was opened. Articles still arrive private. Both chronologies have a Push all that
creates every titled entry not yet live, throttled, stopping when three in a
row go unanswered, and naming any untitled entries it left out. An entry that
went unanswered is not sent again, since it may have been made anyway.

**Drop-down and type lists are read off the editor page.** Each is a real
`<select>` with the id `contentbundle_<template>_<key>`, and the option's value
is what the form posts: a plain string for a choicesList field, a uuid where the
field is a Type. That is the only source — every plausible endpoint 404s. A
captured value is matched ignoring case and surrounding space and the option's
own spelling is sent, because World Anvil offers `"Civic, Law "` with a trailing
space of its own and the site should carry what its editor would write.

**Sidebar fields that hold several articles** take a list of the same linked
objects a single one takes, and a write replaces the list rather than adding to
it. A field that is the far side of another field's relationship cannot be
written at all: `children` follows from each child's `parent` and a PATCH is
refused with "Tried to update association from owned side".
`includedOrganizations` on a Location is another: pushing Earth's was refused
the same way on 29 September, and every location in the world that has one is
named by that organization's `geographicLocation` (Geographic Location / Base
Settlement / HQ) — Eastland by Norland, Eastmarch and Southmere, Thornbury by the Order
of Light. `wa/sidebar.py` holds these in `INVERSE` with where each is set; a
row naming one is not sent, and the editor shows it with that note.

**The Character naming fields sit in the header**, not the body — `honorific`,
`firstname`, `middlename`, `lastname`, `maidenname`, `suffix`, `nickname` — with
`pronunciation`, `subheading` and `credits`. All are plain strings and all
publish. `title` belongs to renaming, `icon` is a picker, and `seeded` is
Storyteller Seeds and author-only, so those three are never written.

**All four open-ended blocks are on every template.** Sidebar Top, Sidebar
Panel Top, Sidebar Panel Bottom and Sidebar Bottom: the editor shows them
together under Sidebar Sections, and every article returns all four keys
whatever its template. The capture caught them unevenly — Sidebar Top on two
templates of twenty-six, Sidebar Bottom on two — so the registry completes them
rather than trusting the tables.

**Where the composed rows go depends on the template.** A nation's are the
sidebar's headline facts and sit in Sidebar Panel Top, above the fields. A
character's are incidental — a personality type, a favourite colour — and sit
in **Sidebar Panel Bottom**, under the fields and still inside the panel.
Sidebar Bottom is the block below the whole panel, which is a different place
and reads as detached from the fields it belongs with. Moving rows between
blocks means clearing the one they came from in the same push, or the same rows
read twice.

**They are separated by a blank line.** Measured on a rendered article: World
Anvil's own sidebar entries sit 10px apart, a single `[br]` gives 0 and runs
them together, `[br][br]` gives 26, and a blank line gives 18. None of them is
10 — that comes from CSS on World Anvil's own markup, which a free-text block
cannot reach — and 18 is the closest of the three.

**`sidepanelcontenttop` is the open-ended block a row with no field goes into.**
It exists on 24 of the 26 templates, Settlement included. Rows are composed into
it as `[b]Label:[/b] value` lines joined by `[br]`, which is the shape the author
had already used by hand on Eastmarch and Southmere. A block holding anything else —
an image, an article block, prose — is never overwritten, because what is there
cannot be rebuilt from the rows.

**The world's TODO list is readable.** Probed 20 October 2026 with read-only
requests. `POST /world/todos?id={world}` lists them (the usual limit/offset
body); `todolists`, `todo`, `tasks`, `notebooks` and `notes` under `/world/`
answer 404. `GET /todo?id={id}&granularity=2` reads one: `title`,
`description`, `priority`, `isCompleted`, `completionDate`, `creationDate`,
`article` (the linked article, as a reference), `template` (that article's),
`state`, `tags`, `payload`, `origin`, `world`. Both items held on that date,
Constitution Class and Dustfall Desert, read `isCompleted: 1` and `priority: 1`
while the site's panel shows both under Open. `isCompleted` is the status menu's
position, not a flag: the panel offers Incomplete, In Progress, In Review and
Complete, and with Dustfall Desert set to In Review it read 2 while Constitution
Class, In Progress, read 1. Incomplete as 0 and Complete as 3 follow from the
order and have not been seen yet. Archive sits apart from the four in the menu
and is not yet seen in a reading either. `priority` runs either side of zero
down the menu's Critical, High, Normal, Low, Trivial: Dustfall Desert at High
read 1 and Constitution Class at Low read -1, so Critical is 2, Normal 0 and
Trivial -2 by the same order. `wa/todos.py` names both.

Writing works, tried 19 October 2026 on three test items made for the author to
delete. `PUT /todo` with `title`, `description`, `priority`, `isCompleted`,
`world: {id}` and optionally `article: {id}` creates one, private, and each
value reads back as sent; `PATCH /todo?id=` changes `description`, `priority`
and `isCompleted` the same way. Setting `isCompleted` to 3 left
`completionDate` empty. The listing carries `description`, so the page needs
no read per item. Archive is not a field: it is a fifth status, 4, which the
site's menu lists apart from the other four, and its Open and Archived tabs
are the list filtered on it. Unlinking an article is `article: null`. Every
value of both menus has now been set through the API and seen in the site's
panel as named in `wa/todos.py`: statuses 0 to 4 and priorities 2 to -2.

**The world's discussion boards are readable, and a character's post only in
part.** Neither boards nor posts are in the published spec; pywaclient 1.8.2
added them on 10 November 2026. Probed 16 November 2026 with read-only requests
against three posts the author made on General Discussion for the purpose.
`POST /world/boards?id={world}` and `POST /world/boardposts?id={world}` list
them (the usual limit/offset body), each row carrying only the reference
fields: id, title, state, updateDate. `GET /board?id=&granularity=2` reads one:
`boardType` (`thread` for General Discussion; pywaclient's test makes one of
type `category` with a `parent`), `description`, `weight`, `direction`,
`showOoc`, `showDice`, `showInstructions`, `showPostSignature`, `followers`,
`creationDate`, `isEditable`. `GET /boardpost?id=&granularity=2` reads a post:
`contents`, `ooc`, `diceResult`, `diceDescription` (HTML, as
`Roll to determine what to roll | <strong>3d20 + 1d6</strong>`),
`instructionTitle`, `instructionContent`, `instructionTargetId`, `actor`,
`actorType`, `actorImage`, `actorDisplayName`, `creationDate`, `isLocked`,
`isPinned`, `isEditable`. A post that starts a thread carries `board`; a reply
carries `parent`, the post it answers, and no `board`, and World Anvil titles
it "untitled". `contents` is BBCode: a reply typed with `[b]Bold[/b]` in the
site's editor, which offers no formatting buttons, reads back with the tag
unchanged. A post made as the user reads `actorType: user`; one made as a
character reads `actorType: person`, the name the Character template goes by
in the corpus too.

A character's post cannot be read whole. At granularity 2 it answers 422
"0 - Entity does not exist", the trace failing in
`BoardPostFactory::getRef(NULL)`, World Anvil building a reference to nothing.
Granularity 1 and 0 read it, text, `actorType`, `actorDisplayName` and
`actorImage` included, but not `board`, `parent` or `actor`. So the thread such
a post belongs to, and the article it was made as, cannot be learned. A post
made as the user reads whole at every granularity. `wa/boards.py` reads at 2,
falls back to 1 on exactly that 422, and the page lists such posts apart.

**A post is created with plain ids, and not with the objects it reads back
with.** `wa/boards.py` sends `PUT /boardpost` with `contents`, `worldId`,
`postType` (`thread` or `reply`), `actorType: user`, `ooc` when given, and
`title` and `boardId` for a thread or `parentId` for a reply. Every post is read
back before it is called sent: text, title and `actorType`, and `board` or
`parent` against the id sent. The world's post listing carries no board or
parent, so reading the boards is a request per post.

How that was found, on 16 November 2026, from the server. The first sends from
the page, built on the readings and on pywaclient's example, carried
`world: {id}` and `board: {id}` or `parent: {id}`; both answered 422 "No World
Id Provided". `world` as an object or a string in the body, and `world`, `id`
or `worldId` in the query, are refused the same way; `worldId` in the body is
found. `postType` is then required, though no reading of a post at any
granularity carries it. `board` and `parent` are refused on create as
"forbidden fields". A body of `worldId`, `postType` and `boardId` or `parentId`
**naming an id that does not exist is accepted**: World Anvil makes an empty,
public post with no board, parent, text or actor, so a made-up id is no guard
against creating. Four such posts were made and sit on no board, out of sight:
`9cbc8cf8-7223-4b37-a529-35fdf6df265c`, `7d0b326d-f048-441c-9930-64304244399b`,
`378cc12a-b2df-495d-bbaa-f25593076a7d`, `3439bcfa-1634-48a3-b842-4f57cbae6bc0`.
Then, with the author's approval, a thread titled "API test" sent with
`boardId` naming General Discussion and `postType: thread` landed on the board
(`07d9d6fe-0030-4373-9cba-209f1961a9ad`), and a reply with `parentId` naming it,
`postType: reply` and `actorType: user` landed under it
(`afba69d6-f434-4b24-80a8-9a902e2cda5e`). The thread, sent without `actorType`,
read back with none.

**A post cannot be made as a character yet.** A reply sent with
`actorType: person` and `actorId` naming a Character article was kept
(`e59a4877-920a-46ca-a415-da7fba407a8f`, in the API test thread) with
`actorType: person` and no `actorDisplayName`, and it answers 422 at
granularity 2 like the empty posts. So `actorId` is not read as the article,
and the field that is has not been found; `actor` is very likely refused as
`board` and `parent` are. Until it is, `wa/boards.py` refuses a post as a
character before sending anything, and the page offers no one to post as. That
422 at granularity 2 looks to be what a post with no actor answers, which is
the likelier reason a character's post made on the site cannot be read whole.

## 10. Open questions

**Answered since.** The API does accept mention syntax in a field body. The form
is `@[Display Text](templateType:uuid)`, the display text carries the target
article's own title, and mentions survive a PATCH intact. 116 of them are live
across the five nations.

**Also answered.** A historical entry's `month` counts from one: a month set to
2 reads back as 2 and the editor treats it as Secundo, which the author
confirmed against a pushed entry. The Conflict Type and Battlefield Type
drop-downs are captured, 17 and 9 options. `templateType` on a create agrees
with `create_type()` for every template in local use, read back from what each
article reports it was made with.

What remains open is in section 12, which is the live list.

## 11. The app

Built and running. FastAPI backend importing the converter and registry
directly, React and Tailwind frontend through Vite, the JSON manifest as state.
No database: the only durable facts are the files, and the manifest holds a
content hash and the remote updateDate per entity. README.md covers running it.

The five gaps this section previously listed are closed:

1. One template registry, `wa/templates.py`, used by every tool.
2. Field maps for all thirteen templates in local use, not just Organization.
3. Round-trip coverage: 47 entities have a derived copy and every one
   regenerates byte for byte.
4. The converter handles the whole markup set in the corpus, headings, ordered
   lists and id-carrying blocks included. Spoilers are `||text||` in canon
   and `[spoiler]text[/spoiler]` on the site, the form read back on 25 October
   2026 from a Durandal Character article, where the tag sits mid-sentence
   inside a field.
5. The manifest exists, and a push updates it.

`selftest.py` holds the invariants and runs without credentials or network.

### Categories

A category is made and moved through the same two calls an article uses, both
confirmed against the live world:

- `PUT /category` with `{title, world: {id}}`, and `parent: {id}` to nest it.
  It arrives `private`, the way a created article does.
- `PATCH /category?id=` with `{title}` to rename, `{parent: {id}}` to move it
  inside another, `{parent: null}` to bring it back to the top.

**Categories have a page of their own**, at `/categories`. They were first
managed from a box under each article's category field, which read as though
it changed that article; and moving one meant renaming it to its own title
with a box ticked. The page shows the tree with each category's articles and
what it opens, and offers rename, move, open an article and new inside on every
row. A move is the rename call with a parent and no title, so it is planned and
confirmed the same way, with the count of files it rewrites. Making a category
no longer offers it to an article, since no article is open where it is made;
a file naming a path the site lacks is listed at the top of the page.

The tree folds, per category and all at once, sorts siblings by name or by how
many articles they hold, and shows each category's own articles above the
categories inside it when asked. Folding, sorting and showing articles are
view settings kept in the browser. A category or an article can be dragged onto
another category. A dropped category goes through the same plan and question
as a move, and a drop that would file it inside itself, or where it already is,
is not taken. A dropped article saves its file with the new category and then
pushes the category alone, as the article's own Move button does; when that
push fails the file still says the new place and the publish page sends it.
Dragging is HTML5 drag and drop, which a touch screen may not start, so the
move button stays on every row.

**A write is not immediately on every read.** Refreshing the local copy the
instant a PATCH returned brought back the old title, and the picker went on
offering a category by a name it no longer had. The category is read back until
it says what was written before the refresh runs.

**A path is how frontmatter names a category**, so renaming one has to rewrite
every file below it in the same act — the category's own articles and those of
every category filed inside it. Otherwise each is left naming somewhere that no
longer exists, and the next push has nowhere to send it. The rename says how
many files it will touch before it touches them, and commits them afterwards.

**World Anvil drops parentheses from a category's title.** On 28 September 2026
a rename to "Westerra (People)" was sent as typed and stored as "Westerra People",
with a 200. Its own editor does the same to a category made there, so this is
the site's rule and not the API's. "Norland (People)" keeps its parentheses,
presumably from before the rule, so a move sends only the new parent: sending
its unchanged title along with it would have stripped them. The Westerra
rename reported success anyway,
because the read-back gave up and nothing looked at what it had found, and it
would have rewritten files to the path asked for, which did not exist. So the
read-back returns the title World Anvil holds, and a rename or a creation uses
that for the path it reports and for every file it rewrites, and says when it
differs from what was typed.

**Creating an article makes the category its file names**, a level at a time
from the top, before the article itself is sent. The Legacy of Meridia import
arrived as thirty-odd files naming a branch of categories the world did not
have, and creating each into a category that did not exist left it filed
nowhere. The confirmation, for one article or many, lists the categories that
will be made. A title World Anvil stores differently, such as one with
parentheses, stops the create before the article is made, since every level
below it and the article would name a path that does not exist.

A push never makes one by itself. A slip typed by hand into a file's
frontmatter would otherwise become a category nobody asked for. The check
refuses the path and names the levels World Anvil lacks, and the page offers to
make them: a button on the refusal for one article, one notice across the bulk
check for all of them. Either asks first, listing the categories and saying to
cancel and correct the file if a path is mistyped, then checks again so the
category goes out with the next push. A bare title shared by several
categories stays ambiguous, and it is never taken as a request for another
category by that name.

**A category made is recorded, not re-read.** Making one used to re-read every
category in the world, a request each, to learn of it. Making the Legacy of
Meridia branch was hundreds of requests, and on 29 September 2026 World Anvil
dropped the connection (an SSL EOF) partway through one of those re-reads,
after the category it followed had been made. The local list never learned of
it, so trying again would have made it twice. The category is now written into
the local list from what the create returned. And before making any level, the
world's categories are listed once, and one with the same title under the same
parent is taken instead, so a run that stopped partway is picked up where it
left off.

**A rename or a move is recorded too.** Each one used to re-read every
category in the world afterwards. On 1 October 2026 a move dragged on the
categories page took 36 seconds that way, from the plan at 12:35:06 local time to
the answer at 12:35:42 in the server's log. The page showed nothing in between,
and the author took the move, which had landed, for one that had failed. Now
the category is read back once for its title and, after a move, until it
reports its new parent; only that category's row is rewritten in the local
list, and its descendants follow through their parent ids. A move World Anvil
does not keep is refused before any file is rewritten. The page also says what
it is doing while any write is on its way.

**A rename made on the site is followed by reading the categories again.** A
rename in World Anvil's own editor left every file filed in the category naming
a path that no longer existed. Categories are known by id under their paths, so
`sync_categories` reads them again, pairs old paths with new by id, and
rewrites the files below each one, deepest match first so a renamed parent
carries everything under it. The categories page's "Read again" runs it.

A check of everything on the publish page runs it too, before reading any
article. Moving a category on the site changes no article's date and no
article's category id, so on 29 September four branches moved from under
Notable Persons to People and a full sweep saw nothing. Only the articles the
author had refiled one at a time came back.

**Who can see each article is taken from the site the same way.** After the
categories, a check of everything runs `sync_states`: one listing of the world
gives every article's `state` and `isDraft`, and each file's `wa_state` and
`wa_draft` are set to match and committed. An article made public in World
Anvil's own editor had changed nothing here; on 12 October 29 files said
private for articles public since 30 September, and 11 said nothing at all.
The article page's switch was right throughout, because it reads the live
article, but nothing wrote that reading back.

Pairing by id finds nothing when the category list was read again somewhere
else first, since before and after then agree. Files naming a path the site no
longer has are then placed from the cached article. When that article's
category id now has a path ending in the same title, the category is the same
one moved, and every file naming the old path follows it. The same run showed
the need: the suite read the categories while the files still named the old
paths.

**A category picked and then renamed before saving** is in no file, so the
rename did not carry it, and saving wrote the old path. That is how Charles
VII came to name "Westerra" after it had become "Westerra People". The article's
frontmatter panel now carries an unsaved choice through a rename made on the
categories page, which tells it through `categoryChange` while it sits hidden
behind that page, and refuses to save a path the site does not have unless the
file already named it.

**A category can open an article in place of its own page.** A category read
at granularity 2 carries `articleRedirect`, alongside `isBook`,
`displayBookTitle`, `isCollapsed`, `description`, `excerpt` and a `systemMeta`
string holding the category page's column layout. On 1 October 2026 all forty
of the world's categories had `articleRedirect` null and `isBook` false. The
categories page's "open an article" sends `PATCH /category?id=` with
`{"articleRedirect": {"id": "<article uuid>"}}`, the linked-object shape
`parent` and an article's `category` take, and `null` to clear it. Confirmed
on 1 October 2026, when the author pointed Locations / Eastland at Eastland and
Locations / Westland at Westland and both read back holding them. The write is
read back every time and called done only when the category reports that
article. Clearing with `null` has not been tried.
What a reader sees when a redirecting category also holds articles, whether it
still lists them in the world's navigation, needs a person looking at the
site. No file names a redirect, so nothing local is rewritten; the category
list records it as `redirect` and `refetch_categories` reads it.

**An article can also nest under another article**, through `articleParent`
and the `displayChildrenUnder` switch on the article payload. None of the
world's articles had a parent on 1 October 2026. Nothing here reads or writes
it.

**An unpublished, empty category can be deleted.** On 1 October 2026 the
author made Science & Technology / Nano-forging by mistake, and World Anvil's
own pages would have had it published before it could be deleted there. The
categories listing carries each one's `state`, which the local list now
records. The categories page offers delete only on a category with nothing in
it or below it that is not known to be public, and the backend reads it from
World Anvil first: it must be `private` with no `articles` and no `children`,
and no file here may name it. The request is `DELETE /category?id=`,
confirmed on 1 October 2026 when the author deleted Nano-forging from the page
at 13:20 local time: the world's listing no longer carried it, and reading it by id
answered 404 with `{"success":"false","error":"resource_not_found"}`. Note the
`success` there is the string "false".
The delete counts only once a read of the category finds it gone, by a 404 or
`success: false`, and only then is it taken out of the local list. Anything
public, or holding anything, is deleted on World Anvil itself. Nothing else
in the tool issues a DELETE.

**Links are found across the whole article from the editor.** World Anvil's
own auto-link takes one block of text at a time. "Find links" in the editor
hands every field's text to `autolink.propose`, saved or not, and lists what
it finds. Accepted links go into the editor as unsaved edits through
`autolink.apply`, so the editor's Save writes them. The unsaved-changes
warning covers them like any other edit.

The rules are the command line's:
- The longest title wins.
- Only capitalised names are linked.
- Text already inside a link is left alone.
- Author Notes and Footnotes are skipped.

Three things differ from the command line:
- **A name several articles hold is offered with a choice** instead of
  skipped. This covers a short form of a longer title of the same kind, such
  as "Akira" against Wei Li Akira. Where `PREFERRED` names a reading, it is
  proposed and can be changed.
- **An article never links to itself.**
- **A short form linked to the longer article keeps its own words**, so
  "Akira" stays "Akira" in the prose.

There are three modes:
- **First mention of each** is the house rule and the default. It proposes
  nothing for an article the text already links.
- **Every mention** proposes all of them and marks the later ones. The author
  asked for it on 1 October 2026 "just in case", against the rule.
- **One by one** walks every mention. Linking an article passes over its later
  mentions, and skipping one offers the next.

`apply` refuses the lot when a span no longer holds the words it was found
with, so text edited between finding and adding cannot take a link in the
wrong place.

## 12. Still open

- **Two entities hold their prose in one field.** `order-of-dawn` and
  `shen-dao` were written before the field convention existed. Both publish now,
  through Article Content, which is where text with no assigned field belongs —
  it reaches a reader rather than sitting in a file the tooling reads as empty.
  Splitting them across the Organization fields is the author's work. The
  duplicate folders the bootstrap made from the site, `the-order-of-dawn` and
  `shenda-o`, were merged into these and are gone.
- **Every template's create value and fields are confirmed.** The thirteen
  that had no article were settled by probe on 18 September (see "The thirteen
  templates with no article, settled by probe" below), Technology, Material and
  Prose among them. What the probes could not give is the editor's prompts,
  since those need a page with the article still on it.
- **Prose was confirmed again on 12 October 2026** from Sample Story, made in the
  site's editor and read at granularity 2. It reports `templateType` "prose",
  which `create_type()` gives, and holds its story in `prose`, with Commentary
  in `sidenotes`. The editor has no Article Content and no sidebar, so the
  registry leaves both off (`BARE` in `wa/templates.py`), though the API
  returns their keys empty. Stories land in `starverse/stories`, except the
  titles `MERIDIA_STORIES` in `wa/bootstrap.py` names, which go to
  `meridia/stories`.
- **`GET /eras?id=<world>` returns 404.** The era listing is shaped differently
  from the other collection endpoints and the correct call is not known.
- **One row still names nothing.** Rivermouth's Ruler / Owner holds "The Council
  of Families", and that field wants a Person; the body it names is already in
  Owning Organization. Every other Vital Statistics row in the corpus resolves —
  390 publish as text and 22 as links.

## 12b. The editor is the authority on field labels

`TEMPLATES.md` was transcribed rather than read off the page, and 52 of its
sidebar and header labels did not match what the editor shows. `currency` is
**Official Currency**, not Currency. A settlement's `person` is **Ruler /
Owner**, not Owner/Ruler — which is what Rivermouth's row had said all along,
against a registry that did not know the name. Keys were never wrong; every one
in the registry exists on the live articles and nothing the articles carry is
missing from it.

Read them back from an article's own editor page, where each field sits in a
`.card-box` under an `h4.header-title`, and the link fields are
`div.relation-picker` with `id="<key>Form"`:

```js
const out = {};
const put = (k, box) => { const h = box && box.querySelector('h4.header-title');
  if (h && !(k in out)) out[k] = h.textContent.trim(); };
for (const el of document.querySelectorAll('[name^="contentbundle_"]'))
  { const m = el.getAttribute('name').match(/\[([^\]]+)\]$/); if (m) put(m[1], el.closest('.card-box')); }
for (const d of document.querySelectorAll('div.relation-picker[id$=Form]'))
  put(d.id.replace(/Form$/, ''), d.closest('.card-box'));
```

The article's cached JSON carries `editURL`, which is the page to open. The
body fields are spread across tabs (Generic, Geopolitical, Religious, Military
on an Organization) but all of them are in the DOM without clicking.

**The body labels followed**, 73 of them, with the `## Heading` in every canon
file that carried one and the publishing copies regenerated. Nothing published
moved: a heading names a field, the text under it did not change, and no push
had anything to send afterwards.

One rename is refused and the reason generalises. The editor labels both
`species.geographicalOrigin` and `species.locations` Geographic Distribution,
and a template cannot hold two fields under one label, so that field keeps the
older Geographic Origin and Distribution. Where the editor is ambiguous, the
registry has to stay distinct.

428 fields compared across the thirteen templates in use, 352 already matching.
The four the capture never had — `location.parentLocation`,
`militaryconflict.name`, `rank.weight`, `species.isExtinct` — are fields the
editor shows and TEMPLATES.md did not list at all.

`species.isExtinct` is listed now, as the registry's one `switch` input. The
editor shows it as an on/off switch under the portrait, and every Species
article the API returns holds it as a JSON boolean or null (`schemas/species.json`
reads `false`). A Vital Statistics row writes it as `Is it Extinct?: Yes` or
`No`, and the editor offers those two as a closed list. Locally a switch is
compared as text, "Yes" for on and empty for off or null (`as_text`), so the
check, the pull, the Sync page and the hash need nothing of their own; a row
holding anything else is refused. `_payload` sends it as `true` or `false`.
That the PATCH takes a boolean is read off the shape the API returns and is
not yet confirmed by a write: the first push of the field is the test, and its
read-back says whether it landed.

`rank.weight` is listed now too, as Comparative Weight, the label the editor
gives it, with a number input (the editor's box takes digits and "e"), so an
emptied one goes out as null. Location Under was already in the reference as
`parent`; `location.parentLocation` is a separate key no article in the world
has ever returned, and is not listed. Species also returns `isIntelligent` and
`isSentient` as booleans, but the editor shows no switch for either, so
neither is listed.

**68 fields in the reference exist nowhere else.** Neither on the editor page
nor in any article the API returns, and they carry the note "not on the editor
page, never returned by the API" in the table. `Field.offered` reads it and the
drop-down leaves them out; nothing else changes, because a field nothing can
reach was never going to be filled.

Sampling one article per template is not enough to establish this, and the
first pass of it was wrong for that reason: an empty link field is left out of
a response entirely, so the Riksdag looks as though Organization has no
Recognised/Official Languages while Norland, which has one set, returns the
key. The union across every article in the world is the test, and the editor
page is the other half of it.

Two kinds sit in the 68. Most are the far side of a relationship another
article owns — Characters in Location, Included Locations, Related Reports —
which World Anvil fills in itself and refuses on a write. The rest look gone:
`currentRanks` and `pastRanks` are the clearest, the second of which this file
had been calling **Past Rabks** and explaining away as World Anvil's own typo.
No article has ever carried either, and the editor shows one free-text Titles
field where the two used to be.

### The thirteen templates with no article, settled by probe

A blank private article was created for each and read back, then its editor
page was read the same way as the rest. That closes three questions at once.

**The create value.** Every one was accepted under its own name except
`generic`: `PUT /article` answers 422, "Invalid templateType given, 'generic'",
and the world's own Generic article reports `templateType: article`.
`CREATE_TYPE` maps it and `create_type()` is now confirmed by a create for
every template rather than derived for most of them.

**The fields.** 39 labels corrected, 42 fields added that the reference did not
list at all — most of the Plot template's structure among them, Exposition
through Resolution — and 14 more marked absent.

**What a blank article proves and what it does not.** It returns every scalar
field, empty, and leaves out every empty link field, so the API alone still
cannot tell an absent field from an unused one. The editor page is what settles
that, and a probe gives one.

**The widget is in the DOM, so no field ever has to be filled in to read it.**
A `<select>` carries its whole option list. A link field is a
`div.relation-picker` whose `data-source-entity` names the class it searches
and whose `data-is-multi` says whether it takes several. A text field is a
textarea or an input with its type. That settled the 26 fields a probe had
given a label and a key but no kind, and it closed the last eight drop-down
lists at the same time: condition's type, origin, rarity and cycle, document's
type and medium, material's type, profession's type. All 19 are complete.

The probes were deleted once they had been read. Nothing in the corpus or the
cache ever referred to them: they were fetched straight from the API and were
never bootstrapped into entities, so their removal left nothing behind.

### The editor's own prompts

Under every field heading the editor prints a line or two saying what the field
is for, often with examples. It is in the page as `p.form-control-description`
inside the field's `.card-box`, whether the field is empty or full.

238 of them across the twelve templates that have any, in
`schemas/_hints.json` keyed by template and key, and the editor shows one under
each field label. The open-ended blocks keep the wording this tool gives them,
since what they do — composing the rows that name no field — is ours rather
than World Anvil's.

Military Formation prints none at all. Ethnicity has two, Language four. The
long ones are Organization at 56 and Character at 47.

Nothing was captured for the thirteen templates with no article: the probes
were deleted, and a prompt needs an editor page. Writing the first article of
one of those types is what would settle it, the same as the fields were.

**The editor was rebuilt by 29 October 2026**, on Chakra, and
`p.form-control-description` is gone. A prompt now sits as plain text below the
field's box, shown and hidden by an info icon beside the heading, and the
heading is a `p.chakra-text`. Class names are generated, so the capture goes by
layout instead: every leaf element outside the text editors and toolbars with
more than 40 characters in it, paired with the last short `p.chakra-text`
before it in the nearest enclosing element that has one. Run in the author's
browser on an article's editor page, it copies `[{label, hint}]`:

```js
(() => { const skip = e => e.closest('[contenteditable], .cm-editor, [class*="toolbar"]'); const texts = [...document.querySelectorAll('p, div, span')].filter(e => e.children.length === 0 && !skip(e) && e.textContent.trim().length > 40); const out = texts.map(d => { let a = d.parentElement, label = ''; while (a && !label) { const c = [...a.querySelectorAll('p.chakra-text')].filter(p => p !== d && p.textContent.trim().length < 60 && (p.compareDocumentPosition(d) & Node.DOCUMENT_POSITION_FOLLOWING)); if (c.length) label = c[c.length - 1].textContent.trim(); a = a.parentElement; } return {label, hint: d.textContent.trim()}; }); copy(JSON.stringify(out)); return out.length + ' prompts copied'; })()
```

The result also holds the page's own furniture (the timeline panel, drag help,
the previewer's blurb), which is left out by hand. A field whose heading is not
a `p.chakra-text` is paired with the heading before it. On Conflict the field
keyed `history` is labelled Historical Significance in the rebuilt editor, the
same words as the group heading above it, and its prompt asks what has been
written about the conflict. The reference had it as History, and now has it
under the editor's label. Literature carries no prompt.

Where no prompt has been captured, the reference's own one-line description of
the field stands in (`Field.prompt`, from the third column of a table in
`TEMPLATES.md` that has no Input column).

### Fields set aside

The editor on World Anvil can hide fields an author does not use. That setting
is not in the API. Read on 9 October 2026, the world at granularity 2 and 3
holds nothing about fields (its one near match, `activateVisibilityToggle`, is
a single world-wide boolean naming no field, and `jsonMetadata` holds only
dashboard widgets),
and a Character article at 1, 2 and 3 holds only its `display*` switches. So
it is set on the site by hand.

The app keeps its own list in `wa/fieldsets.py`, by kind of article: the
entity-type folder, so a person in either era is the same kind. A field there
stays out of the editor's list, out of the sidebar's label drop-down and off
the to-do page's count of a short article's empty fields, until it holds text. The editor's **Every
field** switch brings the whole template back. Publishing is unaffected.

### Icons

An article's icon is a class name World Anvil stores as a plain string —
`fa-building-columns`, `fa-solid fa-person-dress`, `ra ra-castle-flag` —
written by the editor's picker and settable over the API like any other field.
It is held in frontmatter as `wa_icon` and pushed the way the category is,
which keeps it in the corpus rather than only on the site.

The two sets are vendored under `web/public/icons/`: Font Awesome Free 7.3.1
and RPG Awesome 0.2.0, with their webfonts and a generated `icons.json` of
2,488 names. Nothing is fetched from a CDN at runtime, so the editor works with
only the two local processes.

World Anvil's own Icon field is a free-text box with `maxlength="50"` and a
hint pointing at Font Awesome and RPG Awesome. There is no picker on the site
and no curated set behind it: the article editor and the category editor both
take whatever class is typed. So the list here is wider than anything World
Anvil offers to choose from, and every name in it is one the site accepts.

World Anvil runs **Font Awesome Pro**, which the free set does not cover. A
Pro-only icon shows in the picker as a blank square and renders properly on the
site. Some stored values also carry no style — `fa-building-columns` rather
than `fa-solid fa-building-columns` — which Pro resolves and the free set does
not, so the preview assumes `fa-solid` where no style is named. What gets
pushed is what the file says, never the assumption.

### Images

An image is not in a canon file. It is uploaded in the editor and the article
keeps a reference to it, so it is the one part of an article this tool shows
without being able to edit. 81 articles carry a portrait and six a flag.

Three facts make displaying one cheap. The cached article names the image by
numeric id, offline. `GET /image?id=` turns that into a record carrying a url,
and the answer is kept in `schemas/_images.json` so an article opened twice
asks once. The uploads url is served **without authentication** — checked
against a portrait while this world was private — so the browser loads it directly and
nothing has to be proxied.

World Anvil gives every article a default cover with id `-1` and no file behind
it. That is not a picture and is not shown.

**A world's default cover is not an article's own.** Once the world was given
one (`globalcover` on the world, image 8037497 on 29 September), World Anvil
fills it into the `cover` of every article without a cover of its own, where it
used to put `-1`, and the app showed the same picture on every article. The
default is remembered in `schemas/_world_cover.json` whenever the world is
read, and read again at most every ten minutes as articles are opened, and a
cover with that id is not counted as the article's. The same picture chosen
for another field, a portrait say, still counts.

**A picture's file can change under the same id.** Replacing an image on the
site keeps its id and gives it a new stored file, so a cache keyed on the id
alone goes on handing out the old address. It did: on 28 September 2026, 31 of
the 56 addresses in `_images.json` named files the site had since replaced, and
articles showed old portraits while the Pictures page, which reads the library
afresh, showed the new ones. Elias I's portrait, id 4249157, was one.

The article's own reference to a picture carries the file's current `url` and
an `updateDate`, so the live reading already says what the address is now.
`resolve` checks each cached record against that, and for a picture placed in
text, which the article names only by id, against the last library reading;
one that points at a different file is read again. Files are compared by name,
since the same upload has been served from `www.worldanvil.com` and from the
CDN.

**Covers by template.** The image endpoint cannot take a file, but `PATCH
/article` accepts `cover: {id}` for a picture already uploaded, which is what
`set_article_image` sends. `covers.json` maps a template to the id of its
cover, and the publish page's covers panel gives every article that has no cover
of its own the one chosen for it, as a `covers` job. An article carrying a
different cover of its own is read from the site first and left alone; the
world's default cover counts as no cover. Status is read from the cached
copies, the apply step from the live article.

**Uploading one does not work.** `OPTIONS /image` answers `Allow: GET, PUT,
PATCH, DELETE`, and `PUT /image` does create a record: the required fields are
`world`, `filename`, `state`, `isFeatured` and `data`, each one learned from
the 422 that names it. What none of them does is carry the picture. Three
shapes were tried and all three produced a record with `size: 0`, no extension
and a CDN url serving nothing:

- `data` as raw base64
- `data` as a `data:image/png;base64,` URI
- multipart/form-data, which the endpoint does not parse at all — it answers
  "missing required field 'filename'" while the field is in the form

`PATCH /image` cannot repair one afterwards: `filename` and `size` come back as
"Tried to update forbidden fields", so the bytes have to arrive with the create
or not at all. `pywaclient`, the reference client, has a `get_binary` for
images and no upload at all, which fits.

So images are read-only here, and that is the API's doing rather than a gap in
this tool. Uploading stays a thing to do in the editor.

## 13. Closed

- **The chronology is in the editor**, parsed from the markdown that owns the
  dates. 106 entries, all live, none unpushed, and a live entry can be sent
  again rather than only created.
- **Sidebar publishing is complete.** Text and drop-down values, single links,
  multi-value links, article types, categories, and the open-ended panel all
  push and are verified on read-back. Every nation's government and rulers
  publish as fields rather than as rows naming nothing: Government System,
  Power Structure, Legislative Body, Leader, Leader Title, Head of State.
- **A push commits what it sent**, the entity's folder and the manifest row, by
  path. See section 5.
- **The publishing copy follows a field save.** The app regenerates the
  `.bbcode` when it writes canon, so `wa_bbcode check` no longer reports drift
  on an article that is already correct on the site.
- **Multi-value fields** take a list of linked objects and the write replaces
  the list. A field that is the far side of another relationship cannot be
  written at all: Included Locations follows from each child's Location Under,
  and World Anvil says so with "Tried to update association from owned side".
- **Article types are settable**, from `schemas/_types.json`, 821 of them.
  Templates do not share a list even where they share a class.
- **Drop-down values are held to the editor's list**, from
  `schemas/_choices.json`. 11 of 19 captured, covering every template in use.
- **Royal births** sit at significance 3 and the author has confirmed it.
- **The editor and the backend are held to the same shapes.** Every route is
  annotated `-> dict`, so FastAPI's own schema describes nothing and cannot be
  generated from. The agreement is instead read out of `web/src/api.ts`, which
  is where it already lives: `checks/api_contract.py` parses the exported types and
  the URL each `json<T>(…)` call site binds to a type, and `selftest.py` makes
  the local handlers answer in that shape across the corpus rather than for one
  article. Extra keys are not a failure, since the editor reads what it
  declares; a missing member or a wrong type is. A read the editor makes that
  is neither checked nor one of the three that reach World Anvil fails the run,
  so a new endpoint cannot go unchecked without somebody deciding it should.
  The first run of it found `Detail.entity` promising an `uncommitted` field
  that endpoint never sends.
- **The suite proves it has left the corpus alone.** Several checks can only be
  made by writing to a real article — the first sidebar row has to go on a file
  with no block to hold it, and the seeded stubs are the only such files. Each
  restores in a `finally`, which is not enough on its own: a run that dies
  between the write and the restore leaves a probe row in an article, and one
  did. The tree is now compared against its own state from before the run, and
  anything left changed is named.
- **The three reads that need the network are checked too**, by
  `selftest_live.py`, which is separate precisely so `selftest.py` can go on
  promising that it touches nothing. It calls only GET handlers, restores the
  manifest and the image cache that a read fills in, and throttles like any
  other loop against the site.

  It also reports how much of each type a run reached, which matters more here
  than the pass: almost every member of `PublishStatus` and `PullStatus` is
  optional, so a key renamed on the backend reads exactly like a key these
  articles happen not to carry. A member that arrives empty is one the backend
  still knows the name of; a member that never arrives is either rare or gone.
  The ones a GET cannot carry — `pushed`, `verified`, `keptCopy` and the rest,
  which only a push or a pull sends — are listed with where they do come from,
  so the report stays short enough to be read.
- **The writes are checked too**, by `selftest_writes.py`, which is the only
  file here that changes anything on the site. Dry run by default: it prints
  what it would do and what it would leave behind, and performs none of it
  without `--write`. All fifteen of the editor's write call sites are covered,
  and each answer is checked against the type its call site declares.

  Every article-level write happens on a scratch article the run creates for
  the purpose, so no real article's text is ever briefly wrong on the site and
  no real timestamp moves. The world's settings are the exception, because a
  world cannot be created to throw away: one field is written — the date in
  words, which this world does not use — and put back in the same breath, with
  a check on the way out that it went back.

  What it cannot clean up is what the hard rules
  forbid: this tool never issues DELETE, so a run leaves two articles, one
  category and one timeline entry as private drafts, named for what they are,
  for a person to delete in the web interface.

  Everything local is put back, including the chronology markdown, which has a
  test entry appended and removed because creating a timeline entry needs one
  that is not live yet. Pushing commits what it sent, so the run also commits
  the removal of its own scratch entity — the other half of the push's commit,
  and the difference between tidying up and saying so. The first run left
  exactly that behind, and the corpus check caught it.
- **A Person article carries its parents, and nothing else about its family.**
  `parentBiological1`, `parentBiological2`, `parentAdopting1`, `parentAdopting2`
  and `parentSurrogate` come back on the article as link objects, populated for
  48 of the 88 people here. They are **not** template fields and are not on the
  editor's field list, so they are not in `TEMPLATES.md` and must not be added
  to it: that file is the registry every tool reads, and a field in it is a
  field the push will try to send.

  They are set in the character relationships panel, one of the buttons along
  the bottom of the article editor. That panel also sets spouses, siblings,
  children and per-pair relationship notes, and **none of those is in the API
  response at any granularity.** Checked on an article whose sidebar shows a
  spouse: every relational field null at granularity 2 and 3, no child naming
  either partner, and all 88 Person articles on the site accounted for locally.
  Probed for a collection holding them — `world/familytrees`, `families`,
  `charts`, `relations`, `genealogies`, `trees`, and `article/relationships`,
  `relations`, `spouses`, `family` — all 404. `world/canvases` exists and is
  empty; `world/blocks` answers 403.

  Checked again since, by reading every key rather than the ones worth
  guessing. **A Person article gives back 205 distinct keys across
  granularities 0 to 3, and the only relational ones are the five parent
  slots.** There is no spouse key, no sibling key and no partner key under any
  spelling. Two articles were read, both with a spouse set in the editor:
  Adrian II, who returns his two biological parents and nothing about Malla I,
  and Malthus Galloway, who returns no parents at all and nothing about Viana
  Brackley. `relations` and `family` are the two prose fields of those names,
  both empty. `ancestry` is the article hierarchy — its `firstUp` is the
  article above — and `descendants` is that read the other way, empty on both.
  Also 404: `relationship`, `relationships`, `article/siblings`,
  `article/children`, `article/familytree`, `familytree`,
  `world/relationships`, `world/bloodlines`.

  What the editor's panel shows is three things, and the API gives back one.
  Child is that one read backwards; sibling is two people sharing a parent.
  Spouse is the only one that is neither derivable nor exposed, which is why a
  childless couple is invisible to anything reading the API.

  So the app shows parents and says it cannot edit them. Spouses it cannot show
  at all, and the reason is not something this tool can fix.

  **The editor's own internal API does hold them** (read 26 October 2026 from a
  signed-in browser; not Boromir, and not reachable with the application key).
  `GET /api/world/<world id>/relationships.json` returns `characters` and
  `relations`: every relationship in the world, 32 then, each with
  `character1`, `character2`, `type1`, `type2` ("spouse", "wife", "husband",
  "Friend" and so on), `isHidden` and `showActual`. One relationship is shared
  by both people, so a marriage is one row. `GET /api/internal/aboleth/
  relationship_character?id=<n>&granularity=2` reads one in full, its text
  fields among it (`history`, `reasoning`, `commonalities`, `sharedSecrets`,
  `sharedAcquaintance`, `nicknames`, `legalstatus`, `authorNotes`) and the
  drop-downs `honestyTowards1/2` and `importance1/2`. `PATCH` on the same path
  with `{"isHidden": true}` is the editor's "Hide Relationship Block" box, and
  changes nothing else: 23 of the 24 marriages were hidden that way on 26
  October 2026, read back field by field. Viana Brackley and Malthus Galloway
  were left showing at the author's choice.

  On 17 November 2026 the world held 249 relationships, 225 of them showing,
  since relationships added after the first pass start out visible. The rule
  the author set is that a block with no text is hidden. The text is the eight
  fields above. Two had text, Malthus Galloway with Lucilia II and Lumia Celeste
  with Malthus Galloway, and stay showing. The other 222 were hidden the same
  way, at 400 ms apart, each read back as hidden. The Viana and Malthus
  marriage has no text and was left as it was, pending the author's word.
  A relationship made later will show until it is hidden too.

  A hidden block is still shown to the world's owner, marked "(Hidden)"; a
  reader does not see it. The article's sidebar names the spouse from the
  relationship whether the block is hidden or not, but carries no date, so a
  marriage's start and end years (`startYear`, `endYear`) reach the page only
  through the prose.
- **Parents can be written.** Established on an article created for the
  question, so nothing real was written to. `PATCH /article` with
  `{"parentBiological1": {"id": "<uuid>"}}` sets a parent where there was none,
  replaces one that was there, and takes the second slot the same way. The
  field is validated: a well-formed id that matches nothing is refused with
  422 and `"No Person found for id: …"`, which is also what proves the write is
  processed rather than ignored.

  **Clearing takes `null`, and only `null`.** `{"parentBiological1": null}`
  clears it. `{"parentBiological2": {"id": null}}` is accepted with a 200 and
  changes nothing — the shape every other link field takes is the shape that
  silently does nothing here, so a "remove this parent" written the obvious way
  would report success and leave the parent in place.

  An idempotent write proves none of this: writing back the value already there
  is accepted whether the field is stored or ignored, and the article's
  timestamp moves either way. That was tried first and had to be discarded.
- **Parents are editable in the app, and are the one thing written live.**
  Everything else here is authored in a file and pushed from it. Parents are
  not in the canon file and never have been, so there is nothing local to save:
  the panel writes to World Anvil directly, one slot per request, read back
  before it is called done. `PUT /api/entities/{slug}/parents` takes a map of
  parent field to the slug of an entity here, or to null to clear.

  It is deliberately not a frontmatter property. Making it one would mean 48
  people's genealogy depended on frontmatter that does not exist, and the first
  bulk push with nothing local to send would clear all of it. Nothing but this
  endpoint ever sends these fields.

  The refusals happen before anything is sent: a field that is not a parent
  field, an entity the corpus does not have, an article as its own parent, and
  a request naming nothing at all. That last one is refused rather than
  answered because answering would mean reading the article to report what the
  caller already had, and `selftest.py` must not need credentials.
- **The lineage is read once and the rest is worked out.** `wa/lineage.py`
  reads every person's parents in one throttled pass and caches them in
  `schemas/_lineage.json`, and children and co-parents are derived from that
  cache rather than fetched — World Anvil returns neither at any granularity.
  Children are the parent links read from the other end; a co-parent pair is
  two people recorded as the parents of the same child.

  For this corpus that reading is 88 requests and yields 49 people with
  parents, 42 with children and 21 couples. The couples are the nearest thing
  to the spouse line that can be derived, and they are not the same thing: a
  married couple with no children recorded does not appear, which is exactly
  the case — Malthus Galloway and Viana Brackley — that showed the spouse data
  was unreachable in the first place. Only the two biological slots pair people
  up, or every adopted child would invent a couple.

  The cache is derived and disposable. Nothing pushes it, nothing reads it as
  canon, and no canon file depends on it. Setting a parent in the app rewrites
  that one person's row from the article it just read back, so the derived view
  cannot drift behind an edit made here.
- **The picture library is read from both sides and crossed.** An image record
  does not say what uses it and an article names only the images it holds, so
  `wa_images.read_everything` reads every image and every article — around 260
  requests for this world — and caches the pair in `schemas/_image_catalogue.json`.
  From that fall the three questions worth asking: what is attached to nothing,
  what holds no file, and which articles have no picture. For this world: 112
  images, 183 MB, 18 unused, 3 empty, 57 articles without.

  **A picture in an article's prose counts as used.** Counting only the image
  fields called three of them unused, and they were the basilisk, bramblehorn and
  zombie illustrations sitting in the article text as `[img:id]`. That is the
  one thing about this survey that was wrong before it was checked.

  **An empty record** is what World Anvil keeps after an upload that did not
  finish: size zero, and a filename ending in nothing. Three of them here.
  This tool never issues DELETE, so they are reported and left.

  **There is no thumbnail.** The image record carries no smaller copy and the
  url ignores every resize parameter tried, so a thumbnail in the app is the
  original — nearly two megabytes on average here. The page therefore draws 24
  at a time behind a "show more", and the browser fetches only what is on
  screen.
- **Pictures browse by folder, and every one is drawn.** There is no listing of
  image folders — `world/folders` answers 200 with nothing — but each image
  carries a `folderId` and `GET /folder?id=` resolves its title, so the folders
  are gathered from the ids the pictures themselves carry. Five here, plus 24
  images at the root, which are gathered under "Not in a folder" rather than
  shown as `-1`. The earlier cap of two dozen at a time is gone; `loading="lazy"`
  already keeps the browser from fetching what is off screen.
- **An image written into text is a picture the article shows.** The Species
  editor once offered no image field, so a creature's portrait was a
  `[img:id]` tag in Sidebar Top. `wa_images.shown` reads the image fields and
  then the text ones, which is what the article panel now uses; `referenced`
  stays fields-only, since the library survey counts the two apart.

  By 22 November 2026 the Species editor offered a Portrait Image. Every live
  Species article had returned a `portrait` key all along, empty, as had
  Settlement, Location, Landmark, Ethnicity, Material, Rank and Vehicle. The
  registry had it only for Person, because the other templates name their
  portrait in a sentence of `TEMPLATES.md`. `wa.templates` now reads that
  sentence and gives each of those templates the same `portrait` image field.
  Vehicle's reference did not mention one; the author confirmed its editor
  has an image selector, and the reference now says so.

  The day the field arrived, a picture check that expected Species to refuse
  a portrait sent `{"portrait": null}` to the basilisk and read it back. The
  portrait was already empty, so only the article's update time moved. That
  check now stands in for the push.
- **The chronology can be written from the app.** `chronology.blocks` splits
  `World_Chronology.md` into its entries and `render` puts it back, and
  the pair reproduce the file byte for byte when nothing changed — asserted
  against the real file, with every write performed on a copy. On top of that
  sit `set_text`, `set_date` and `add`, which keep the file in its own order:
  by year, then by where the day falls in it.

  A key is made of the date, so moving an entry renames it, and the title,
  significance and article id are carried to the new key. Without that a moved
  entry would lose the timeline article it already has and quietly offer to
  create a second one.
- **A reading of the library says how far it has got.** It is a few hundred
  requests with a pause between each — around four and a half minutes for this
  world — and a button that says "reading…" for that long is indistinguishable
  from one that has hung. `pull_images` writes its position into a module-level
  dict as it goes and `GET /api/images/progress` answers with it; the handler
  is synchronous, so uvicorn runs it in a thread of its own and the poll is
  served while the reading works. The page asks every second and a half and
  shows the phase with it, because "images 42 of 110" and "articles 42 of 148"
  are different kinds of waiting.
- **A second reading of the library costs almost nothing.** Both World Anvil
  listings say when each record last changed, and they are a handful of
  requests for the whole world, so anything whose date matches the last
  reading is taken from the cache. The first reading here is 104 images plus
  148 articles and about four and a half minutes; the next one, with nothing
  changed, is **3.7 seconds**. What it did fetch is reported as `fetched`.

  Reading every article is not optional and is why the button touches both.
  An image record does not say what uses it, so a picture can only be called
  unused once everything that could be using it has been looked at.

  The catalogue now keeps what each article holds, rather than a usage map
  built while reading. That is what lets an unchanged article be skipped: its
  row still says which pictures it holds, and `survey` inverts the rows. A
  catalogue in the older shape is read again from scratch rather than
  half-trusted.
- **A reading survives the page and can be stopped.** It runs on the backend,
  so closing the page does not end it; opening the page asks
  `GET /api/images/progress` and picks up one already in flight, then reads
  the library again when it finishes. `POST /api/images/stop` asks it to stop
  at the next record, and a stopped reading **writes nothing** — a part-read
  catalogue would be missing most of the articles and would call almost every
  picture unused, which is worse than the reading nobody took. The refusal
  comes back as 409, because the editor reads a gateway code as "the backend
  is not there" and a stop is not that.
- **Another screen opens over the article; it does not replace it.** The
  sidebar and the frontmatter hold their unsaved rows themselves, and opening
  the publish screen took the editor off the page, so the rows went with it
  and nothing said so — the navigation buttons never asked, and only picking
  another article or pressing back did. The editor now stays on the page,
  hidden, behind every other screen, so a round trip loses nothing and there
  is nothing to ask about; the back-button prompt asks only when the move
  would put a different article on screen. The other screens say when the
  article behind them has unsaved changes, since a push sends only what is
  saved.
- **A sidebar field that takes several articles is edited as several.** The
  push has resolved and sent a list for these (Included Organizations,
  Recognised/Official Languages and the rest) since they were first published,
  but the editor gave each one a single select, so picking a second article
  replaced the first and several could only be had by typing them with a
  separator nobody was told about. Each chosen article is now a chip with its
  own remove, and a list of the rest adds another. Titles are joined with
  " / ", the corpus's own form, and with "; " when a chosen title holds a
  slash itself — Druids/Druidism — and resolving now tries each separator in
  turn, where it used to split on "/" and give up.
- **A template can be changed until the article is on World Anvil.** Marlene
  was made a Settlement and meant to be a Person; `type` in the frontmatter is
  a label and moved nothing, and `wa_template` was not editable, so deleting
  her was the only way out. While the entity has no `wa_id`, a `type` naming a
  template now makes it that template on Save: `wa_template` is rewritten and
  the entity moves to the folder where that template's articles are kept.
  Before publishing the field is a drop-down of every template, with the
  entity's own selected; a list that filtered as it was typed in hid the rest
  until something was typed. A first version put a
  separate picker beside `wa_template`, in the small grey text under the
  panel, and it went unnoticed while Marlene was retyped several times to no
  effect; `type` is where a person reaches, so `type` is the control. The
  template changes before the rest of the save, so a refused change leaves the
  file as it was. A change that would strand writing — a section
  whose heading is a field of the old template and not the new one — is
  refused with the headings named. Once the article is on World Anvil `type`
  is read-only, in the panel and in `set_frontmatter`: nothing reads it where
  a file has `wa_template`, which a published one always has, so an edit there
  changed nothing, and nothing has been checked to change a template over the
  API. The panel says the template is set on World Anvil.
- **"Not committed" is measured against the last commit, never the index.**
  `.git` is in a synced folder with the rest of the repository, and the sync client put back
  a copy of the index from another computer: on 29 September `.git` held
  `index-laptop`, `-2` and `-3` beside it, and the index carried yesterday's
  staged Bethany Fennick and a manifest from the night before over a commit
  made that morning. `git status` read that as work waiting, the publish page
  offered her to commit, the push had nothing new to commit, and the next
  check offered her again. `changed_paths` compares the working tree with
  HEAD and lists untracked files, and a commit stages its paths before asking
  what differs, which also puts the index right for them.
- **Writes to the corpus retry while the sync client has the file.** The repository is
  in a synced folder, which refuses a write it is mid-way through syncing with errno
  22. On 28 September three suite runs in a row met one each, in a canon file
  and in two publishing copies, and the restore that should have undone the
  probe returned early because the canon file was already right — leaving
  Tourism missing from Rivermouth's copy and a probe line in Norland's until
  they were restored from git. Canon, chronology and publishing-copy writes
  now go through helpers that try again a few times, and the suite's restore
  regenerates the copy whether or not the canon needed rewriting. Every
  check's own restore goes through `put_back` too: a plain `write_bytes` in
  one of them left a probe row in Elias I when the sync client refused it.
- **Reads from World Anvil are asked again; writes are not.** On 29 September
  a full check stopped partway through the corpus because one read timed
  out, and the site answered the next at once. The loop had taken any
  unanswered request to mean the connection was gone. Every GET, and every
  POST that only lists a collection, now goes through `wa/reading.py`. That
  module tries twice more, after 2 and 6 seconds, on a timeout, a dropped
  connection or a 5xx, and hands back any other answer as it came.
  The bulk loops (check, pull check, pull, push) put an article that still
  went unanswered at the back of the queue for one more go, and stop only
  when three in a row go unanswered. A PUT or PATCH is never repeated, and
  neither is a creation in the bulk loops. A write that timed out may have
  landed, and a second creation would leave two articles. A push asked again
  is safe, because it reads the article first: a write that landed shows as a
  moved date whose fields already match, and is taken as read.
- **A 429 is waited out for every request, writes included.** On 15 November
  pywaclient 1.8.2 began retrying on 429 Too Many Requests, a sign that
  World Anvil enforces a request rate. A 429 turns a request away before the
  site acts on it, so it is the one failure after which a write is safe to
  send again. `wa/env.py` wraps `HTTPAdapter.send`, the layer every call
  passes through, the same one offline mode closes: the app installs it at
  startup and a script when it loads its credentials. It tries up to three
  more times, after the site's Retry-After when it gives one (capped at a
  minute) and otherwise after 2, 6 and 15 seconds, then hands back the 429.
  `wa/reading.py` no longer counts 429 among its passing statuses, so a read
  is not waited out twice. No 429 had been seen from the site when this went
  in.
- **A conflict is a change where a push writes, not a moved date.** Opening
  an article in World Anvil's editor saves it, which moves its date and nothing
  else, and adding a portrait moves it too. Only a push or a pull recorded a
  new reading, so the same articles were called changed on the site on every
  check, and asking what changed said "nothing" every time. The guard exists
  to stop a push overwriting work done on the site, which can only happen in a
  field a push writes: the template's fields other than pictures, and the
  article's properties. So a check that finds the date moved compares the
  live article with the last reading on exactly those, and when none of them
  moved takes the live one as read and lets the file's own changes go. A
  first version required the file and the site to agree both ways, which
  settled the date-only case and not the one that prompted it: Corabel
  Hollins and Maribel Ashworth were given portraits on the site while their
  categories were still waiting to be sent. What moved between two readings of
  those, besides the portrait: `updateDate`, `editor`, `wordcount` and the
  nested `world`, none of which a push writes. The page lists what it settled.
  That rule still looped on a field changed on the site to what the file
  already says: Daikol's category and type were set after its reading was
  taken, and nothing a push or a pull would do touched either. So a field
  that moved matters only when a push would send over it or a pull would
  bring it back.
- **Creating an article sends the rest of it.** The creating request carries
  the text; the category, the icon, linked rows and the composed panel are
  what a push sends. Creating stopped at the text and then recorded the whole
  file in the manifest, so every later check read the file as already sent and
  never looked at the article again. Corabel Hollins and Maribel Ashworth
  were created on 28 September with categories chosen and arrived with none. A
  push now follows the creation, through the ordinary path, and commits; if it
  fails the article is reported as created with the rest unsent, and the
  manifest is left alone so the next check reads it.
- **A property sent from the article's own page is committed, and the check
  reads uncommitted files.** Move it and the icon's send recorded the change in
  the manifest and left the file uncommitted. The check read only articles
  whose hash differed from the manifest, so it never offered those files again
  and they sat changed for good: ten person stubs refiled under Norland
  (People) on 28 September were on World Anvil and in no commit. Both sends now
  commit when they land, and the check's default scope adds tracked articles
  holding work git has not recorded. A push of one with nothing to send
  records and commits it, which the page says in so many words.

  The suite had its own version of this. A check pushed Eastmarch through the
  real `push` with nothing to send and left `commit` at its default, so every
  run since mid-September committed the author's uncommitted manifest, and
  four times Eastmarch's files, as "Publish Eastmarch". The call passes
  `commit=False` now, and `aftermath.forbid_commits` makes any commit to the
  real repository during a run refuse and fail the suite.
- **The publish page's long work runs on the backend too.** A check, the
  reading of what moved, a pull, a push and a create across many articles were
  loops in the page, a few articles per request, and leaving the page ended
  them: a full check is 149 requests and several minutes, lost to a click on an
  article in the list beside it. Keeping the finished answer in the browser
  fixed coming back to a finished check and did nothing for one in progress.

  They are jobs now, in `api/jobs.py`, the same shape as the picture reading.
  `POST /api/publish/job` starts one on a thread of its own and answers at once;
  `GET /api/publish/job` says how far it has got, which article is in hand and
  what it has found so far; `POST /api/publish/job/stop` stops it before the
  next article. The one in hand always finishes, since stopping halfway through
  a push would leave an article half sent. Each loop (`plan_all`,
  `pull_plan_all`, `pull_all`, `push_all`, `create_all`) takes a `watch` it
  calls before every article, and that is the whole of the coupling.

  One job at a time, and a second is refused with 409 naming the first. The
  finished job is kept in memory with its answer, and its id is unique across
  restarts, so a page opened after it ended takes the answer in once and only
  once. A restart loses a job in progress; what it finished is committed,
  because every article goes through the single-article path.

  Running on a thread means an article pushed from its own page can land while
  a bulk push is going, so rewriting the manifest and committing are held
  under one lock (`_WRITING`). Without it one writer's manifest row or commit
  would be lost to the other.

  `/api/health`, which every screen already asks, says what is running, so a
  strip at the top of any screen shows the job and its count with a link back,
  and says when one ended while its page was closed. It asks every two seconds
  while something runs and every thirty otherwise.
- **The `[familytree:…]` tag is not a lead.** Twenty-six person articles carry
  one, and in every case the id in the tag is the article's **own** `wa_id`. It
  is a display directive — render the tree centred on this person — not a
  pointer to a tree object. There is no `/familytree` endpoint under any name
  tried, with a real id in hand, so the tree is rendered from the same
  relationship store that holds the spouses and that store has no API surface.

  Also worth knowing before probing by id again: `/block`, `/image` and
  `/rpgsystem` answer **200 with something unrelated** when given an id they do
  not recognise. A 200 from those is not evidence that what you asked about
  exists.

  Everything tried for spouses, so it is not tried again: article granularity
  0, 1, 2 and 3 on an article whose sidebar shows a spouse; derivation from
  parent links, which fails because Malthus Galloway has no children and still
  has a wife; `article/relationships|relations|spouses|family`;
  `world/familytrees|families|charts|relations|genealogies|trees`; and the
  family tree id above. The one thing that would change the answer is an
  endpoint World Anvil has not documented — `world/calendars`, `world/boards`
  and `world/chronicles` all answer and none is in the published spec — so the
  question is closed rather than settled.
- **An image cannot be uploaded through the API, and that is World Anvil's own
  word.** `PUT /image` is documented as "Create Image (NYI)" — *"It is
  currently not possible to upload image binaries via the API"* — and `PATCH`
  says the same about replacing a file. Uploading stays on the site.

  What can be done is attaching one that is already there. Only three
  templates declare an image field — person `portrait`, organization and
  formation `flag` — and every article has a `cover` whatever its template
  says. Ten of the entity templates here declare none at all, Species among
  them, so on those a picture can only be an `[img:id]` tag in the text.

  The slots an article can hold come back with the live reading rather than
  from a route of their own. `/api/entities/{slug}/images` was collapsed into
  `/live` so that opening an article costs one request, and a check asserts
  that route stays gone; re-adding it was caught by that check.
- **An image's record can be changed, but never its file or its filename.**
  `filename`, `path`, `size`, `width`, `height` and `extension` are marked
  readOnly in World Anvil's own schema — the filename is the storage hash, not
  a name anybody reads. Writable: `title`, which is the name that shows, plus
  `description`, `alt`, and the four artist-credit fields. Naming `filename`
  in a change is refused with that reason rather than sent and ignored.
- **The picture grid sorts five ways**: unused first, which is the default
  because the page exists to find what nothing holds; by name; newest; oldest;
  and largest. Sorting happens in the page, so switching is instant, and it
  composes with the folder filter rather than replacing it.

  Ordering by age needed the upload date, which the catalogue did not keep, so
  `created` joined the image record. A row written before that is read again
  once however fresh its date looks — the skip check requires the field to be
  present, not just the date to match. A picture with no date sorts last in
  both directions rather than to the top of one and the bottom of the other.
- **A deletion is not immediately on every read either.** The reader drops a
  picture the listing no longer carries — proved against a listing that loses
  one — so a re-read after deleting should clear it. It sometimes does not,
  because `world/images` goes on returning what was deleted for a while, the
  same lag already recorded above for a category PATCH. The reading faithfully
  records what it was told, and the next one, a minute later, is right.

  `GET /api/images/current` is the answer to that. It compares the live
  listing against the cached one in two or three requests rather than the two
  hundred a reading costs, and the page asks on arrival and says what has gone
  or arrived since. It cannot catch the lag in the moment — it reads the same
  listing the reading did — but it catches it on the next visit, which is when
  somebody would otherwise be looking at pictures that are not there.

  The page also asks for the library with `cache: "no-store"`. It answers from
  a cache on disk, and a browser keeping its own copy on top of that would be
  a second layer of the same staleness.
- **An article is not the only thing that holds a picture.** A map has a base
  image, a manuscript has a cover, and so does the world. None is an article,
  so a scan that asked only articles called three of this world's pictures
  unused while two maps were drawn on them. `wa_images.holds_image` reads any
  record's image links — by `entityClass: Image` as well as by field name, and
  treating World Anvil's id of -1 as none — and the reading asks maps,
  manuscripts and the world after the articles. Seven more requests.

  What holds a picture that way carries no slug, because a map does not open
  in this editor. The grid names it instead of linking it.
- **A deletion on World Anvil does not always take.** An image reported as
  deleted was still in the world listing, still answered `success: true` when
  asked for by id, and still served its 1.5 MB file. It came back in World
  Anvil's own interface later. The app can only report what the API says
  exists, so a picture that will not go away is worth checking on the site
  before looking for it here.
- **The world's own prose is in the corpus now.** World Anvil's World Meta page
  held about fifteen hundred words — what the world is for, what it is like,
  what it came from — that were not an article and so were nowhere here: one
  copy, on the site, with no history. `wa/world.py` pulls them into three files
  under `meridia/_world/`, split the way World Anvil splits that page, because
  one file would be a wall:

      Meridia_world_foundation.md    goal, motivation, genre, tone, themes…
      Meridia_world_setting.md       cosmology, geography, rules, size…
      Meridia_world_inspiration.md   books, film and television, music

  They are markdown and are edited like any other file. The World page moves
  them and does not edit them: it says what each side holds, pulls (asking
  first when local changes would go), and pushes what differs.

  **The keys are World Anvil's, read from a live response. The labels are this
  tool's**, because the world has no template and nothing in the API names its
  fields. A label can be reworded; a key cannot. A heading in a file that names
  no field is reported rather than silently sending nothing.
- **A list item can arrive opened, written and closed on three lines.** That is
  how the World Meta page stores one, and the converter's item pattern wanted
  the whole item on a line — so the `[li]` tags passed through as text and the
  `[ol]` around them was dropped, which would have returned a numbered list as
  loose tags. `bb_to_md` now joins those before converting. Every one of the
  148 articles still regenerates byte for byte, which is what made the change
  safe to make.

- **The world's prose is edited on its own page**, not in the article editor.
  Those three files are not entities: they have no canon.md, so they never
  appear in the article list and the text search marks them as files it cannot
  open. Pointing somebody at an editor with no way in was the first version of
  this, and it was useless.

  Saving writes the file. Pushing sends it. Two presses, for the same reason an
  article has two — what is on disk and what is on the site are different
  questions — and unsaved text is not thrown away by either without asking.

- **Everything on World Anvil's five configuration pages is one object.**
  `GET /world?granularity=2` answers with 134 fields and `PATCH /world` takes
  them back; World Meta's eighteen are the prose above, and the other 116 are
  World Configuration, Subscribers & Authors, Styling and Advanced Settings.
  There is no per-page endpoint and no per-page schema, so the grouping any
  tool shows is its own.

  The published schema for that PATCH lists 121 properties and marks exactly
  two readOnly, `isEditable` and `success`. It is permissive rather than
  informative — `views`, `countArticles`, `id` and `url` are in it too. Eight
  fields come back live and are in no schema at all: `globalFooter`,
  `displayToC`, `displayMaps`, `displayTimelines`, `displayFollowers`,
  `displaySocials`, `displayDiscussionBoards` and `editor`. Reading them is
  proven; writing them is not.

  **Authors have no API surface.** Nothing in the spec's eighty paths covers a
  world's co-authors and nothing on the world object names them. Subscriber
  groups do have one — `/world/subscribergroups` lists, `/subscribergroup`
  reads, creates and updates — and this world has none.

- **A world setting has no local copy, so the guard is a per-field one.**
  `wa/settings.py` holds them. Everything else this app writes has a file
  behind it: if a push goes wrong the corpus still says what was meant. An
  era's name exists only on the site.

  So a change carries the value the page was shown, the backend reads the
  world again before writing, and a field whose live value no longer matches
  is dropped and reported rather than written over. This is the article rule
  from hard rule 4 applied one field at a time, which suits an object where a
  hundred unrelated settings share a single `updateDate` that moves whenever
  anything in the world changes.

  Its answer uses `sent`, `held`, `notKept` and `unchanged` rather than the
  `pushed`, `refused` and `failed` the prose status already uses, because both
  are merged into one response on the way to the page and the second would
  otherwise win.

- **The month is offered by name, which took reading the calendar.**
  `timeCurrentMonth` is an index, and an index means nothing without the
  calendar that numbers it. `world/calendars` — undocumented, and one of the
  endpoints that answers anyway — lists them; `GET /calendar?granularity=2`
  gives the month names, and their lengths inside the editor's own
  `systemMetadata` blob, which is parsed for them and ignored when it does not
  parse.

  This world has one calendar, Common Era, ten months of 28 days, the table
  `CLAUDE.md` records. **The world names no default calendar**, so the app
  falls back to the only one there is, says on the page that none is chosen,
  and names the one it would mean. A world with several and no default gets no
  guess and no month validation.

  `timeCurrentMonth` and `timeCurrentDay` are both empty on the site while the
  corpus fixes the date at CE 1016. The year is there; the day is not.

- **Seventy-one settings, in six groups this tool decided on.** There is no
  per-page grouping in the API, so `wa_settings.GROUPS` is an editorial
  arrangement: the era and calendar, what the world is called, what a reader is
  shown, who reaches it, where else the world is, and a read-only group. Each
  folds, the fold state is remembered, and only the era block starts open —
  sixty-odd settings above the prose would bury it.

  Six kinds cover them: a line, a box of prose, a number, a switch, a choice
  from a fixed list, a month, a calendar, and `read`. Everything crosses to the
  page as text and is compared there, which is what `_text` is for: a month is
  an integer on the site and a string in the box, and a switch is a boolean on
  the site and `"true"` in the box.

- **Six settings are shown and not offered.** `state`, `slug`, `url`,
  `accessCode`, `editor` and the counts. `state` is the switch that makes a
  private world readable by anybody and `slug` is what every link to the world
  is built from; both belong where the consequence is spelled out, which is not
  a row in a list of seventy. Asking to change one is refused by name rather
  than ignored.

- **Eight fields are sent as a declared guess.** `displayToC`, `displayMaps`,
  `displayTimelines`, `displayFollowers`, `displaySocials`,
  `displayDiscussionBoards`, `globalFooter` and `editor` come back live and
  appear in no schema, so whether `PATCH` takes them is unknown. They carry
  `loose` and the page marks them *undeclared*. Sending one is safe because
  every write here is read back: it either lands or is reported as not kept.

- **Styling is reachable and empty.** `displayCss`, `displayPanelCss`,
  `displayJs`, `prepareJs`, `theme`, `globalHeader`, `globalFooter`,
  `globalSidebarFooter`, `globalAnnouncement`, `globalArticleIntroduction`,
  `worldSidebarContent` and `homepageContent1` through `4` are all writable and
  all unset on this world, base font size 14 being the only value on that page.
  Nothing is offered for them yet. When CSS or homepage prose is written it
  belongs in files under version control, the way the World Meta prose does,
  rather than in a box on a settings page.
