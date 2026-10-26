# Home Forge — homeserver deployment as built

Companion to `HOSTING.md`. That file states what the app requires of a host.
This one records what was actually set up on the home server on 2026-09-30,
the concrete values, and which kinds of code change need something done on
the server by hand, because a deploy does not carry them.

Read section 6 before changing anything the list there touches.

---

## 1. Summary

- The app runs on a homeserver home server, reachable at `http://homeserver:8790`
  from any device on the owner's Tailscale network.
- Two containers in one Compose project, `meridia`:
  - `home-forge`: the backend, from a custom runtime image. Runs uvicorn
    from the working copy.
  - `meridia-proxy`: nginx. Serves `companion_app/web/dist/` and forwards
    `/api/` to the backend.
- The working copy is a bind mount. The image carries only Python, Node and
  git. The code is never baked into an image.
- Deploys follow `HOSTING.md` section 2 unchanged: `deploy.bat` on a desktop
  fetches, merges, pushes to `deploy`, runs `server_update.py` over SSH,
  restarts, and waits for `/api/health`. `deploy.bat --suite` runs only the
  suite there, against the commit the app is on, and changes nothing.
- Verified at setup: `selftest.py` passes (about 2 minutes on the server),
  `selftest_live.py` passes, deep-link reload works, a publish from the
  server reached World Anvil, and `deploy.bat` reaches the server.

---

## 2. Server facts

| Item | Value |
|---|---|
| Hardware | HP ProDesk 400 G4 Mini, i5-8500T (6 cores), 16 GB RAM |
| OS | homeserver (appliance Linux; most system folders read-only, no package manager) |
| Hostname | `homeserver`, resolved by Tailscale MagicDNS |
| Access | Tailscale only. Nothing is port-forwarded. |
| Time zone | `America/New_York`, set as `TZ` in both containers. The timestamps `docker logs -t` adds are UTC whatever this says (they end in `Z`), so the app starts each of its own log lines with the local time and offset, `2026-10-01 13:23:32 -0400`; plain `docker logs` shows those |
| Persistent storage | `/DATA` (internal SSD). Everything below lives there. |

Paths on the host:

| Host path | Container path | Contents |
|---|---|---|
| `/DATA/AppData/meridia/repo` | `/srv/home-forge` (in `home-forge`) | The working copy, owned by UID 1000 |
| `/DATA/AppData/meridia/repo/companion_app/web/dist` | `/usr/share/nginx/html` (in `meridia-proxy`, read-only) | The built frontend |
| `/DATA/AppData/meridia/build/` | — | `Dockerfile`, `docker-compose.yml`, `nginx.conf` (appendix A) |
| `/DATA/AppData/meridia/secrets.env` | env of `home-forge` | `WA_APP_KEY`, `WA_AUTH_TOKEN`; mode 600, root-owned |

**The files in `build/` are not in the repository, and a deploy never
changes them.** Changing any of them is a manual step on the server
(section 7).

---

## 3. Containers

### `home-forge` (image `meridia-runtime:latest`)

- Base `python:3.14-slim`, plus `git` from apt, plus Node 22 copied from the
  `node:22-slim` image (`node`, `npm`, `npx` on `PATH`).
- **Not installed:** compilers, build-essential, or any other system
  library beyond what the slim image ships.
- User `app`, UID/GID 1000, home `/home/app`. The container always runs as
  this user.
- Working directory `/srv/home-forge`.
- Command:
  ```
  /srv/home-forge/companion_app/.venv/bin/python -m uvicorn api.main:app --host 0.0.0.0 --port 8766 --app-dir companion_app
  ```
  One worker, no `--reload`, as `HOSTING.md` section 4 requires.
- The Python environment is `companion_app/.venv` **inside the working
  copy**: a Linux venv, gitignored, owned by UID 1000. It persists across
  restarts and container recreation, and `server_update.py` pip-installs
  into it through `sys.executable`.
- Port 8766 is exposed on the Compose network only, never on the host.
- `restart: unless-stopped`.
- Anything written outside `/srv/home-forge` (for example `/tmp`, `~/.cache`,
  `~/.npm`) is lost whenever the container is recreated.

### `meridia-proxy` (image `nginx:alpine`)

- Publishes host port **8790** → container port 80.
- `/api/` → `http://app:8766`, path unchanged. Read and send timeouts 300 s.
  The backend name is resolved per request through Docker's DNS, so
  `docker restart home-forge` does not leave the proxy on a stale IP.
- `/assets/` → files from `dist/assets/`, cached for a year as immutable.
  This relies on Vite's content-hashed filenames.
- `/index.html` → sent with `Cache-Control: no-cache`, so a reload picks up
  a new build.
- Every other path → the file if it exists in `dist/`, otherwise
  `index.html` (history-API routing).
- nginx defaults apply to everything not listed: **request bodies are
  limited to 1 MB**, and **WebSocket upgrades are not forwarded**.

---

## 4. Git and deploy wiring

### On the server

- The working copy has `master` checked out. The desktop pushes only to
  `deploy`, and `server_update.py` fast-forwards `master` to it.
- `user.name` and `user.email` in the server's repository config match the
  desktops.
- Every git operation on the server runs inside `home-forge` as UID 1000.
  Nothing touches the repository as root.

### On each desktop

Remote `server`:

```
url         = ssh://user@homeserver/srv/home-forge
uploadpack  = docker exec -i -u 1000 home-forge git-upload-pack
receivepack = docker exec -i -u 1000 home-forge git-receive-pack
```

SSH connects to the host as root. The host has git (2.53), but it is **not
used**: the two overrides above run git inside the container as UID 1000,
because host git would write root-owned files into `.git`. The path
`/srv/home-forge` is therefore the container's path, not the host's.

`companion_app/deploy.json` (gitignored):

```json
{
  "remote": "server",
  "ssh": "user@homeserver",
  "run": "docker exec -i -u 1000 -w /srv/home-forge home-forge /srv/home-forge/companion_app/.venv/bin/python",
  "restart": "docker restart home-forge",
  "health": "http://homeserver:8790/api/health"
}
```

`run` points at the venv's Python explicitly, so `sys.executable` in
`server_update.py` is the venv and pip installs land there.
`companion_app/scripts/server_update.py <sha>` is appended by the deploy.

---

## 5. SSH access (host)

homeserver has no ordinary user accounts, so the deploy connects as root with a
key. Two workarounds were needed, and both live in `/etc/ssh/sshd_config`:

```
PermitRootLogin prohibit-password
AuthorizedKeysFile .ssh/authorized_keys /DATA/.ssh/authorized_keys
```

- homeserver ships `PermitRootLogin no`. The change allows root with a key only.
  Password login for root stays refused.
- Root's home according to the system is `/root`, which is read-only. The
  key lives in `/DATA/.ssh/authorized_keys` instead, which persists.
- Both settings survived a reboot. **A homeserver update, or toggling SSH
  Access in the homeserver settings, may restore the original file.** The
  symptom is a deploy failing with `Permission denied (publickey,password)`.
  The fix is to re-apply the two lines and run `systemctl restart sshd`. The
  key itself survives.
- Desktops use `%USERPROFILE%\.ssh\config` with `Host homeserver`, `User root`,
  `IdentityFile ~/.ssh/id_ed25519` and `IdentitiesOnly yes`. The deploy runs
  ssh in batch mode, and this entry is what lets it authenticate.

---

## 6. Which code changes need work on the server

A deploy carries tracked files, installs `requirements.txt` when it
changes, and rebuilds the frontend when `companion_app/web/` changes.
Everything below falls outside that and needs a manual step. **When a change
touches one of these, say so in the commit or the hand-off, and list the
server step.**

| Change in the app | What breaks or is missed | Server step |
|---|---|---|
| A Python package that needs compiling or a system library (no wheel for Linux x86-64, Python 3.14) | pip install fails in the rehearsal, and the deploy refuses | Add the apt packages to the `Dockerfile`, rebuild the image, recreate (section 7) |
| Requiring a newer Python than 3.14 | The venv is 3.14 | Change the base image, rebuild, recreate, then delete and recreate `companion_app/.venv` |
| Requiring a Node version beyond 22 | `npm ci` or the build fails | Change the `node:` stage, rebuild, recreate |
| The backend calls a new system binary (like it calls `git`) | Not on `PATH` in the image | Add it to the `Dockerfile`, rebuild, recreate |
| A new environment variable or secret | Not present in the container, the rehearsal, or `docker exec` | Add it to `secrets.env`, then `docker compose up -d`. **`docker restart` does not re-read `env_file`**; the container has to be recreated. |
| A new gitignored file the app or the suite needs | Never travels through git; the rehearsal or the app fails | Copy it to the server once, as UID 1000 (`tar … \| ssh user@homeserver "docker exec -i -u 1000 -w /srv/home-forge home-forge tar -xf -"`), and add it to the backup list |
| The backend listens on a port other than 8766 | Proxy gets no answer | Change `nginx.conf` and `docker-compose.yml`, `docker compose up -d` |
| A backend route outside `/api/` (for example `/ws`, `/static`, `/files`) | nginx answers with `index.html` instead | Add a `location` to `nginx.conf`, restart the proxy |
| WebSockets or server-sent events | No upgrade headers forwarded; SSE may be buffered | Add `Upgrade`/`Connection` headers or `proxy_buffering off` for that route |
| An `/api/` request body over 1 MB (image or file upload) | nginx returns 413 | Add `client_max_body_size` to `nginx.conf`, restart the proxy |
| A synchronous request that can take over 300 s | Proxy times out | Make it a background job (the pattern batch pushes already use), or raise the timeouts |
| Vite `build.outDir` other than `dist`, or `assetsDir` other than `assets` | Proxy serves the old or no build; unhashed files under `assets/` get cached for a year | Keep the defaults, or change `nginx.conf` and the proxy's mount to match |
| Writing app state outside the working copy (home folder, `/tmp`, an absolute path) | Lost when the container is recreated | Keep state inside the repository, or add a volume in `docker-compose.yml` |
| More than one worker, or `--reload` | Violates `HOSTING.md` section 4 | Don't. The `CMD` in the `Dockerfile` fixes both. |
| Changing the `/api/health` contract (`ok`, `stale`) | `deploy.bat` waits for `"stale": false` and would never see it | Keep the contract, or change `deploy.bat` with it |

Nothing in this list applies to ordinary changes: Python and frontend code,
new pure-Python requirements, new npm packages, corpus edits and schema
changes all go through `deploy.bat --go` with no server step.

---

## 7. Server operations reference

All from the homeserver terminal (or `ssh user@homeserver`), as root.

| Task | Command |
|---|---|
| Backend logs | `docker logs --tail 100 home-forge` |
| Proxy logs | `docker logs --tail 100 meridia-proxy` |
| Shell in the app's environment | `docker exec -it -u 1000 -w /srv/home-forge home-forge bash` |
| Run the offline suite | `docker exec -u 1000 -w /srv/home-forge home-forge companion_app/.venv/bin/python companion_app/selftest.py` |
| Restart the backend | `docker restart home-forge` |
| Rebuild the image and recreate both containers (after changing `build/`) | `docker build -t meridia-runtime /DATA/AppData/meridia/build && cd /DATA/AppData/meridia/build && docker compose up -d` |
| Apply a `secrets.env` or compose change | `cd /DATA/AppData/meridia/build && docker compose up -d` |
| Edit the secrets | `nano /DATA/AppData/meridia/secrets.env`, then the line above |
| Stop the app | `cd /DATA/AppData/meridia/build && docker compose down` |

Recreating the containers keeps the working copy, the venv, `dist/` and all
untracked files, since they live in the bind mount.

**Any manual command that writes to the repository must run through
`docker exec -u 1000`.** A file created in `.git` as root breaks the app's
next commit.

**Never delete `companion_app/web/dist/` itself.** The proxy bind-mounts
that folder. If it is missing when the proxy starts, Docker creates it owned
by root, and the next frontend rebuild fails because the deploy runs as
UID 1000. `server_update.py` empties and refills the folder and never
removes it. If it has gone, recreate it as UID 1000
(`docker exec -u 1000 home-forge mkdir companion_app/web/dist`) before
restarting the proxy. The next deploy that moves the server rebuilds it,
since `server_update.py` builds whenever `dist/` holds no `index.html`.

---

## 8. Rules that still hold

From `HOSTING.md`, restated because they bind the server as well:

- Never force, reset, rebase or discard on either side, and never push to
  the server's `master`. The deploy pushes to `deploy` only.
- Never run `selftest_writes.py --write`. Nothing may send an HTTP `DELETE`
  to World Anvil.
- Never copy untracked files from a desktop over the server's copies. After
  setup, the server's copies are the live ones.
- Secrets never go into an image, a file in the repository, or a log.

---

## 9. Open items on the owner's side

- **Tailscale ACLs.** The app has no authentication, and any device on the
  tailnet can reach port 8790. ACLs restricting guest devices to Nextcloud
  must be in place before any friend or family device joins.
- **Backups.** `/DATA/AppData/meridia/` (repo, `secrets.env`, `build/`) is
  to be included in the planned Restic job. Until then it has no offsite
  copy.
- **Working practice.** The app publishes only from the server. Running it
  online on a desktop as well would make both copies commit and record World
  Anvil timestamps the other has not seen. `start.bat` on a desktop therefore
  starts the backend in offline mode (`HOSTING.md` section 2): files can be
  edited there without any network, and every call to World Anvil is refused.
  `start.bat /online` lifts that, for when the server cannot be used.

---

## Appendix A — files in `/DATA/AppData/meridia/build/`

### `Dockerfile`

```dockerfile
FROM node:22-slim AS node

FROM python:3.14-slim

RUN apt-get update \
 && apt-get install -y --no-install-recommends git \
 && rm -rf /var/lib/apt/lists/*

COPY --from=node /usr/local/bin/node /usr/local/bin/node
COPY --from=node /usr/local/lib/node_modules /usr/local/lib/node_modules
RUN ln -s ../lib/node_modules/npm/bin/npm-cli.js /usr/local/bin/npm \
 && ln -s ../lib/node_modules/npm/bin/npx-cli.js /usr/local/bin/npx \
 && node --version && npm --version && git --version

RUN groupadd -g 1000 app && useradd -u 1000 -g 1000 -m -s /bin/bash app

ENV PYTHONUNBUFFERED=1

USER app
WORKDIR /srv/home-forge
EXPOSE 8766

CMD ["/srv/home-forge/companion_app/.venv/bin/python", "-m", "uvicorn", "api.main:app", \
     "--host", "0.0.0.0", "--port", "8766", "--app-dir", "companion_app"]
```

### `docker-compose.yml`

```yaml
name: meridia

services:
  app:
    image: meridia-runtime:latest
    container_name: home-forge
    user: "1000:1000"
    working_dir: /srv/home-forge
    env_file:
      - /DATA/AppData/meridia/secrets.env
    environment:
      TZ: America/New_York
    volumes:
      - /DATA/AppData/meridia/repo:/srv/home-forge
    expose:
      - "8766"
    restart: unless-stopped

  proxy:
    image: nginx:alpine
    container_name: meridia-proxy
    depends_on:
      - app
    environment:
      TZ: America/New_York
    ports:
      - "8790:80"
    volumes:
      - /DATA/AppData/meridia/repo/companion_app/web/dist:/usr/share/nginx/html:ro
      - /DATA/AppData/meridia/build/nginx.conf:/etc/nginx/conf.d/default.conf:ro
    restart: unless-stopped
```

### `nginx.conf`

```nginx
server {
    listen 80;
    root /usr/share/nginx/html;

    resolver 127.0.0.11 valid=10s;
    set $backend http://app:8766;

    location /api/ {
        proxy_pass $backend;
        proxy_http_version 1.1;
        proxy_set_header Host $host;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_read_timeout 300s;
        proxy_send_timeout 300s;
    }

    location /assets/ {
        try_files $uri =404;
        expires 1y;
        add_header Cache-Control "public, immutable";
    }

    location = /index.html {
        add_header Cache-Control "no-cache";
    }

    location / {
        try_files $uri $uri/ /index.html;
    }
}
```
