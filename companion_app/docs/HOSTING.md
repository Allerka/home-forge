# Hosting the Home Forge on a server

What the companion app needs in order to run on a Linux home server (homeserver),
and how changes reach it from the desktops. It describes requirements. The
container runtime, host paths, reverse proxy and ports on the server are the
host's choices, and the values in the examples are placeholders.

Everything here was read from the code as it stands. Where a fact comes from
a measurement or an estimate, it says so.

---

## 1. What the app is

- A single-user web tool. The backend is FastAPI on uvicorn (Python), and the
  frontend is React, TypeScript and Tailwind built with Vite.
- There is no database. The state is a **git working tree** of markdown,
  BBCode and JSON files. The app reads and writes those files, runs `git
  commit` itself after each publish and pull, and sends articles to World
  Anvil's API over HTTPS.
- **The app and the data are one repository.** Every module finds its files
  relative to its own source location. The repository root is the parent of
  `companion_app/`, and the corpus sits in `meridia/` and `starverse/`
  beside it. The code must therefore run from inside the working tree it
  edits. A container image can carry the runtime (Python, Node, git), but the
  repository itself is mounted as one volume, and the backend starts from it.

---

## 2. How changes reach the server

The desktops keep their own copy of the repository, where the corpus and the
code are edited and the history is kept. The server holds a second working
copy, and the app runs from it. The two are kept in step with git, driven from
a desktop by `companion_app\deploy.bat`.

The app commits on the server whenever it publishes or pulls, so a deploy is a
sync in both directions:

1. The desktop fetches the server's `master` and merges it locally. A conflict
   stops the deploy with the merge left for a person to finish.
2. The desktop pushes to a branch named **`deploy`** on the server's working
   copy. The branch the server has checked out (`master`) is never pushed to.
   When `deploy` holds commits from another desktop that the server never
   took into `master`, the push is refused, and the deploy names those commits
   and stops. They are finished from the desktop that made them, or merged
   here from `server/deploy` and shipped with this deploy.
3. Over SSH, the desktop runs `companion_app/scripts/server_update.py` on the
   server. That script refuses, with the reason and without changing anything,
   when:
   - `master` there cannot fast-forward to `deploy`, because the app committed
     after the desktop fetched. Deploying again brings those commits back.
   - a file the deploy changes has uncommitted edits on the server. The app
     commits what it writes a few seconds after each save
     (`api/records.py`), so this means a deploy made just after a save, or
     after a read wrote a cache that no save has committed yet. Deploying
     again a moment later, or after the next save, goes through.
   - the suite fails against the new commit. It runs in a throwaway `git
     worktree` with the server's untracked caches copied in, so the live copy
     is untouched.

   Otherwise it installs requirements if `requirements.txt` changed,
   fast-forwards `master`, and rebuilds the frontend if anything under
   `companion_app/web/` changed or `dist/` holds no `index.html`.
4. The desktop runs the restart command over SSH and waits until
   `/api/health` answers with `"stale": false`.

A deploy also refuses to start while the app is running a publish job, since
the restart would cut it off. Without `--go` it only reports what would move.

`deploy.bat --pull` runs step 1 alone. It merges the server's commits into the
desktop's copy and stops, touching nothing on the server. That keeps each
desktop a full copy of the history, and it is the step to take before working
offline.

A pull, and a deploy that goes through, then copy the server's gitignored
records down: `companion_app/schemas/` and the chronology state files, which
hold the World Anvil id of every timeline entry and cannot be read back from
the site. `scripts/server_caches.py` packs them on the server, and only files
the desktop's git also ignores are written. Until the server has an offsite
backup, the desktops are where these survive. Tracked files the server holds
uncommitted are listed and not copied; they arrive once something commits
them.

Nothing in this path forces, resets, rebases or discards on either side.

### Working on a desktop, offline

`start.bat` on a desktop starts the backend in **offline mode**. The
`MERIDIA_OFFLINE` environment variable is set, and `wa/env.py` does two
things with it. The credentials are never read: placeholders stand in, so the
modules that build their headers as they load still load. And every HTTP
request made through `requests` is refused before it is sent, at
`HTTPAdapter.send`, the layer all of them pass through. The editor, the
chronology and the to-do list work on the local files with no network at
all. Publishing, pulling, creating and checking against the site answer with
a refusal that says why, bulk jobs are refused before they start, and the
page shows a banner for as long as the mode lasts.

Nothing in offline mode commits by itself: the app commits only when it
publishes or pulls. The offline banner carries a **Commit changes** button
instead. It lists every file in the corpus and the app's records
(`companion_app/state/`, tracked `companion_app/schemas/`) that differs from
the last commit, ticked, with a message naming what changed, and commits the
ticked files by path (`api/changes.py`). The button exists only offline, and
the backend refuses the commit anywhere else. A deploy then carries the commit
to the server, where it is published. `deploy.bat` lists anything still
uncommitted, so it is not mistaken for shipped.

`start.bat /online` starts a desktop backend that can reach World Anvil. Use
it only while the server cannot be. Two copies publishing record timestamps
the other has not seen, and the next publish from the server is refused as a
conflict.

The server never sets `MERIDIA_OFFLINE`.

---

## 3. Runtime

| Component | Requirement |
|---|---|
| Python | 3.14 (currently 3.14.7 on the desktops). 3.12 has also run it. |
| Python packages | `companion_app/requirements.txt`. |
| Node.js | 22 LTS or newer. Vite 8 needs `^20.19 \|\| >=22.12`. Used to build the frontend only. |
| npm packages | From `companion_app/web/package-lock.json`, installed with `npm ci` by the update script. |
| git | Any current 2.x, on `PATH` for the backend and for the update script. The app calls the `git` binary itself. |

- **Build everything on Linux.** `companion_app/.venv` and
  `companion_app/web/node_modules` on the desktops are Windows builds, and
  neither travels through git.
- **The Python environment must be writable by the deploy.** The update
  script installs changed requirements with `sys.executable -m pip`, into
  whatever environment runs it. A venv owned by the app's user on a persistent
  volume survives restarts and container recreation. Packages installed into
  an image layer are lost when the container is recreated.
- **One user for everything.** The backend, the update script and git
  transport over SSH must all run as the same user, the owner of the working
  copy. Files created as root in `.git` break the app's next commit. With
  `docker exec`, pass `-u`.
- **git identity.** Set `user.name` and `user.email` in the server's working
  copy to the values the desktops use, so the app's commits carry the same
  author.
- **Line endings.** `.gitattributes` forces LF on every text file, and the
  suite fails on CRLF. Leave `core.autocrlf` unset.

---

## 4. Processes

### Backend

From the repository root, as the working copy's owner:

```
python -m uvicorn api.main:app --host 0.0.0.0 --port 8766 --app-dir companion_app
```

- **Exactly one worker.** No `--workers`, and no process manager that runs
  more than one copy. Publishing jobs run on a thread inside the process. Job
  progress, cancellation and a lock guarding the manifest and git index all
  live in that process's memory. A second worker would publish alongside the
  first and fight it over the git index lock.
- **No `--reload`.** The deploy restarts the backend with the command in
  `deploy.json`. `GET /api/health` returns `"stale": true` when the code on
  disk differs from what the process loaded, and the page shows a banner.
- Bind `0.0.0.0` inside the container, but do not publish 8766 on the LAN.
  Only the reverse proxy should reach it.
- Normal container logging is enough. Nothing written to stdout needs
  keeping.

### Frontend

The update script builds the frontend into `companion_app/web/dist/`. It
builds into `dist.new/` first, and only a build that succeeds replaces the
contents of `dist/`. The folder itself is kept, so a proxy may mount either
the repository or `dist/` directly.

Serve `dist/` behind a reverse proxy on one origin:

- `/api/*` goes to the backend on 8766, path unchanged. The frontend calls
  `/api/...` relative to its own origin and has no backend address built in.
- Every other path that is not a file in `dist/` falls back to
  `dist/index.html`. The app routes with the history API (paths such as
  `/e/<slug>`), so a reload on a deep link otherwise returns 404.
- Set the proxy read timeout to 300 s. That figure is headroom and was not
  measured: a single article publish makes several sequential World Anvil
  calls, each with a 30 s client timeout. Long batch pushes run as background
  jobs and are polled, so they do not hold a request open.

The backend does not serve the frontend itself, so the reverse proxy is
required.

---

## 5. Network and access

- **The app has no authentication.** Anyone who can load the page can edit
  the corpus, publish, and force-overwrite articles on World Anvil with the
  owner's token. Keep it on the LAN. Do not port-forward it. For access from
  outside, put it behind a VPN (WireGuard, Tailscale or similar) or a proxy
  that authenticates.
- **Inbound:** one HTTP(S) port on the LAN, at the reverse proxy. SSH from the
  desktops.
- **Outbound, from the server:** HTTPS (443) to `www.worldanvil.com`. The API
  base is `https://www.worldanvil.com/api/external/boromir/`. The npm and PyPI
  registries, during an update that changes packages.
- **Outbound, from the viewer's browser:** article images load directly from
  World Anvil's upload URLs. The server does not proxy them, so the viewing
  device needs internet access for pictures to appear.
- The CORS allowlist in `api/main.py` names only `localhost:5173`. With the
  frontend and API on one origin behind the proxy, CORS does not come into
  play and needs no change.

---

## 6. Secrets

Two values: `WA_APP_KEY` (application key) and `WA_AUTH_TOKEN` (user token).

- Supply them as environment variables to the backend **and to the update
  script**, which is preferred, or as `NAME=value` lines in
  `companion_app/.env` in the server's working copy. An environment variable
  wins over the file.
- The suite needs them present. It makes no requests to World Anvil, but two
  modules it imports read the credentials as they load. The update script
  copies `companion_app/.env` into its rehearsal worktree when the file
  exists. Environment variables need nothing extra, as long as the command in
  `deploy.json` runs where they are set. `docker exec` inherits the
  container's environment.
- Never bake them into an image layer, write them into a compose file kept in
  the repository, or let them appear in logs. The app itself never prints
  them.
- `.env` is gitignored and never travels through a deploy. If it is used, it
  is created on the server directly, readable only by the app's user.
- A token that leaks has to be rotated on World Anvil.

---

## 7. Storage

- **Mount the working copy read-write, on persistent storage.** The app
  writes to:
  - entity folders (`canon.md`, `wa-article.bbcode`) throughout
    `meridia/` and `starverse/`
  - the chronology files in `meridia/_world/` and `starverse/_world/`
  - `meridia/_working/todo.md`
  - everything under `companion_app/state/` and `companion_app/schemas/`
  - `.git/`
- **Size:** about 40 MB for `.git`, under 10 MB for the working files, and
  about 140 MB for `node_modules` once installed. Measured on the desktop,
  September 2026. Growth is slow.
- **Files that exist only on disk.** These are gitignored, so neither a clone
  nor a deploy brings them. Copy them over once during setup, and include them
  in the server's backups:

  | Path | Why it matters |
  |---|---|
  | `companion_app/schemas/` (untracked parts) | The cache of World Anvil reads. **The suite fails without it**, and so does every deploy. |
  | `companion_app/state/chronology-state.json` | Written by the original chronology import. |
  | `companion_app/state/legacy-chronology-state.json` | Written when AD timeline entries are pushed. |
  | `companion_app/schemas/pulled-over/` | Copies of `canon.md` taken before a pull overwrote an untracked file. Not recoverable from git. |

  After setup the server's copies of these are the ones that change, since
  the app runs there. Back up the server's working tree, and do not copy these
  back over it from a desktop.
- **Time zone:** set `TZ` to the owner's local zone. Backup copies are named
  with local timestamps.
- **Filesystem:** a case-sensitive Linux filesystem is fine. The corpus paths
  are lowercase and the code does not rely on case folding.

---

## 8. Resources

The app is light: one Python process, a static frontend, and a few megabytes
of files. It needs no GPU and no database. Memory and CPU were not measured.
As an estimate, a few hundred MB of RAM and one core are ample.

The suite takes about two and a half minutes on the desktop, and every deploy
that moves the server runs it once. Its time on the server was not measured.

---

## 9. Setting it up

Paths and names below are placeholders: `/srv/home-forge` for the working copy
as git sees it, `home-forge` for the container, and UID 1000 for the owner.

### On the server

1. Create an empty repository as the owner: `git init -b master /srv/home-forge`.
   Set `user.name` and `user.email` in it (section 3).
2. Make it reachable by git over SSH as that user. If git is installed on the
   host, nothing more is needed. If git exists only inside the container, the
   desktop's remote reaches it through `docker exec` (see below).

### On the desktop

3. Add the remote. With git on the host:

   ```
   git remote add server ssh://user@homeserver.local/srv/home-forge
   ```

   With git only in the container, the path is the one inside the container,
   and git runs there:

   ```
   git remote add server ssh://user@homeserver.local/srv/home-forge
   git config remote.server.uploadpack "docker exec -i -u 1000 home-forge git-upload-pack"
   git config remote.server.receivepack "docker exec -i -u 1000 home-forge git-receive-pack"
   ```

4. Push the history: `git push server master:refs/heads/deploy`.

### On the server again

5. Check it out: `git -C /srv/home-forge checkout -B master deploy`.
6. Copy the untracked files in section 7 from a desktop. From the desktop's
   repository root, this lists them:

   ```
   git ls-files --others --ignored --exclude-standard -- companion_app/schemas companion_app/state
   ```

   `companion_app/.env` is not in that list. Supply the credentials as in
   section 6.
7. Create the Python environment from `companion_app/requirements.txt`, as
   the owner, somewhere writable and persistent (section 3).
8. Build the frontend once: `npm ci` then `npm run build`, in
   `companion_app/web/`. Later builds are the update script's job.
9. Start the backend (section 4) and the reverse proxy.

### Back on the desktop

10. Copy `companion_app/deploy.example.json` to `companion_app/deploy.json`,
    which is gitignored, and fill it in:

    | Key | What it is |
    |---|---|
    | `remote` | The git remote from step 3. |
    | `ssh` | What `ssh` connects to, such as `user@homeserver.local`. Key authentication: the deploy runs ssh in batch mode and will not prompt. |
    | `run` | A command, run on the server over SSH, that starts Python in the app's environment, in the working copy's root, as its owner. `companion_app/scripts/server_update.py <sha>` is appended to it. For example `docker exec -i -u 1000 -w /srv/home-forge home-forge python`. |
    | `restart` | A command, run on the server over SSH, that restarts the backend. For example `docker restart home-forge`. |
    | `health` | The `/api/health` URL as the desktop reaches it, through the proxy. |

11. `companion_app\deploy.bat` reports what a deploy would do. `deploy.bat
    --go` does it.

---

## 10. Verification after setup

Run these in order, from the server's repository root, as the owner, inside
the backend's environment.

1. `python companion_app/selftest.py`. Makes no requests to World Anvil, but
   needs the credentials present (section 6). Must end with `all checks pass`.
2. `python companion_app/selftest_live.py`. Read-only against World Anvil
   (GET requests only). Confirms the credentials and the outbound network.
3. `GET /api/health` through the reverse proxy. It should return `"ok": true`
   and `"stale": false`.
4. Load the page from another device on the LAN, open an entity, and reload
   the page on that entity's URL. This checks the index fallback.
5. From the desktop, `deploy.bat` with no argument. It should reach the
   server, list no commits in either direction, and find the backend up.

**Do not run `selftest_writes.py --write`.** It creates two articles, a
category and a timeline entry on World Anvil, and the owner has to delete them
by hand. No part of the setup may issue an HTTP `DELETE` against World Anvil,
for any reason.

---

## 11. Not needed on the server

- `companion_app/start.bat`, `deploy.bat` and `.claude/launch.json`. These
  run on the Windows desktops.
- The retry-on-write code for sync clients (errno 22 and permission errors).
  It is harmless on Linux and stays in place.

## 12. Side effects of the move

- View settings in the page are kept in the browser's `localStorage`, per
  origin. The new address starts them from their defaults.
