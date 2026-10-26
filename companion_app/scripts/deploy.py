"""Ship the desktop's commits to the server, and bring the server's back.

    companion_app\\deploy.bat          what a deploy would do; changes nothing
    companion_app\\deploy.bat --pull   bring the server's commits here; send nothing
    companion_app\\deploy.bat --go     do it
    companion_app\\deploy.bat --suite  run the suite on the server; change nothing

--suite runs the suite on the server against the commit the app is on, in the
throwaway worktree a deploy rehearses in, and prints its result and timing.
Nothing is fetched, merged, pushed or restarted, and nothing is committed. It
works once a deploy has put a server_update.py that knows it on the server.

--pull is the half that keeps a desktop current. It merges the server's
commits here and stops: nothing is pushed, and the server is not touched. Run
it to keep this copy as a backup of what the server holds, and before working
in offline mode, so the edits start from what the server last committed.

A pull, and a deploy that goes through, also copy the server's gitignored
records here: the schema caches and the chronology state, which git never
carries (server_caches.py says which). The server's copies are the live
ones, so they replace this copy's. Only files this copy's git also ignores are
written, and none is deleted. A saved article the server no longer holds is
moved to schemas/deleted/ here as well, unless a corpus file claims it.

The app runs from the server's working copy and commits there on every publish
and pull. That makes a deploy a sync in both directions: the server's commits
are merged here first, and only then is anything sent. Nothing is copied over
the server's files, and nothing is forced.

With --go, in order:

1. Refuse if the app is running a publish job. A restart would cut it off.
2. Fetch the server's branch and merge it here. A conflict stops the deploy
   and leaves the merge for a person to finish.
3. Push to the server's `deploy` branch. The branch the server has checked out
   is never pushed to.
4. Over SSH, run server_update.py. It runs the suite against the pushed commit
   in a throwaway worktree, fast-forwards only if that passes, and rebuilds the
   frontend when needed.
5. Restart the backend and wait until /api/health reports the new code.

The suite runs on the server alone. It takes a couple of minutes, and the
server's run is the stronger check of the two: it tests the exact commit, in
the environment it will run in, before the live copy moves.

Only commits travel. Uncommitted work on either side stays where it is, and is
listed so it is not mistaken for shipped.

Settings live in companion_app/deploy.json, which is gitignored. Copy
deploy.example.json and fill it in:

    remote   the git remote naming the server's working copy
    ssh      what `ssh` connects to, such as user@host
    run      the command, on the server, that runs Python inside the app's
             environment and working copy, as the backend's own user
    restart  the command, on the server, that restarts the backend
    health   the /api/health URL as this desktop reaches it
"""

from __future__ import annotations

import io
import json
import pathlib
import subprocess
import sys
import tarfile
import time
import urllib.error
import urllib.request

HERE = pathlib.Path(__file__).resolve().parent.parent
REPO = HERE.parent
SETTINGS = HERE / "deploy.json"
KEYS = ("remote", "ssh", "run", "restart", "health")
BRANCH = "master"
DEPLOY = "deploy"
HEALTH_WAIT = 90.0
CACHES = ("companion_app/schemas/", "companion_app/state/")


class Refused(Exception):
    """A reason to stop, worded for the person at the terminal."""


def settings() -> dict[str, str]:
    if not SETTINGS.is_file():
        raise Refused(f"no settings at {SETTINGS}. Copy deploy.example.json "
                      "beside it and fill it in.")
    held = json.loads(SETTINGS.read_text(encoding="utf-8"))
    missing = [key for key in KEYS if not str(held.get(key) or "").strip()]
    if missing:
        raise Refused(f"{SETTINGS.name} has no value for: {', '.join(missing)}")
    return {key: str(held[key]).strip() for key in KEYS}


def git(*args: str, check: bool = True, stdin: str | None = None) -> subprocess.CompletedProcess:
    done = subprocess.run(("git", *args), cwd=str(REPO), capture_output=True, input=stdin,
                          text=True, encoding="utf-8", errors="replace")
    if check and done.returncode != 0:
        raise Refused(f"git {args[0]} failed: "
                      + (done.stderr or done.stdout).strip()[:400])
    return done


def lines(output: str) -> list[str]:
    return [line for line in output.splitlines() if line.strip()]


def health(url: str) -> dict | None:
    """What the backend says about itself, or None when it does not answer."""
    try:
        with urllib.request.urlopen(url, timeout=5) as answer:
            return json.loads(answer.read().decode("utf-8"))
    except (urllib.error.URLError, OSError, ValueError):
        return None


def ssh(cfg: dict[str, str], command: str) -> int:
    """Run a command on the server with its output shown as it comes."""
    return subprocess.run(["ssh", "-o", "BatchMode=yes", cfg["ssh"], command]).returncode


def show(title: str, entries: list[str], limit: int = 15) -> None:
    print(f"\n{title}")
    for entry in entries[:limit]:
        print(f"  {entry}")
    if len(entries) > limit:
        print(f"  ... and {len(entries) - limit} more")


def kinds(files: list[str]) -> list[str]:
    """What a set of changed files means for the server."""
    said = []
    if any(f == "companion_app/requirements.txt" for f in files):
        said.append("new Python requirements")
    if any(f.startswith("companion_app/web/") for f in files):
        said.append("frontend rebuilt")
    if any(f.endswith(".py") for f in files):
        said.append("Python code")
    app = [f for f in files if f.startswith(("companion_app/", "tools/"))
           and not f.endswith(".py") and not f.startswith("companion_app/web/")
           and f != "companion_app/requirements.txt"]
    if app:
        said.append(f"{len(app)} other app files")
    corpus = [f for f in files
              if "/" in f and not f.startswith(("companion_app/", "tools/"))]
    if corpus:
        said.append(f"{len(corpus)} corpus files")
    loose = [f for f in files if "/" not in f]
    if loose:
        said.append(f"{len(loose)} files at the repository root")
    return said


def survey(cfg: dict[str, str]) -> tuple[list[str], list[str]]:
    """Fetch the server's branch. -> (commits coming here, commits going there)."""
    if git("remote", "get-url", cfg["remote"], check=False).returncode != 0:
        raise Refused(f"there is no git remote named {cfg['remote']!r}. "
                      "docs/HOSTING.md says how to add it.")
    current = git("symbolic-ref", "--quiet", "--short", "HEAD", check=False).stdout.strip()
    if current != BRANCH:
        raise Refused(f"this copy is on {current or 'a detached HEAD'}; deploys go from {BRANCH}")
    git("fetch", "--quiet", cfg["remote"], BRANCH)
    theirs = f"refs/remotes/{cfg['remote']}/{BRANCH}"
    incoming = lines(git("log", "--format=%h %s", f"HEAD..{theirs}").stdout)
    outgoing = lines(git("log", "--format=%h %s", f"{theirs}..HEAD").stdout)
    return incoming, outgoing


def report(cfg: dict[str, str], incoming: list[str], outgoing: list[str]) -> dict | None:
    theirs = f"refs/remotes/{cfg['remote']}/{BRANCH}"
    if incoming:
        show(f"From the server, to merge here ({len(incoming)}):", incoming)
    if outgoing:
        show(f"To the server ({len(outgoing)}):", outgoing)
        files = lines(git("diff", "--name-only", f"{theirs}...HEAD").stdout)
        print(f"  changes: {', '.join(kinds(files)) or 'none'}")
    if not incoming and not outgoing:
        print("\nThe server and this copy hold the same commits.")
    loose = lines(git("status", "--porcelain").stdout)
    if loose:
        show("Uncommitted here, and not part of the deploy:", loose, limit=10)

    state = health(cfg["health"])
    if state is None:
        print("\nThe backend is not answering at the health address.")
    else:
        busy = state.get("working") or []
        stale = " It is running code older than its files." if state.get("stale") else ""
        print(f"\nThe backend is up{', and busy' if busy else ''}.{stale}")
    return state


def merge_theirs(cfg: dict[str, str]) -> None:
    done = git("merge", "-m", "Merge the server's commits",
               f"refs/remotes/{cfg['remote']}/{BRANCH}", check=False)
    if done.returncode == 0:
        print("  merged the server's commits")
        return
    conflicted = lines(git("diff", "--name-only", "--diff-filter=U", check=False).stdout)
    if conflicted:
        raise Refused("the merge stopped on a conflict in:\n      "
                      + "\n      ".join(conflicted)
                      + "\n    Resolve and commit it, then deploy again. "
                      "`git merge --abort` puts things back as they were.")
    raise Refused("git would not merge the server's commits:\n    "
                  + (done.stderr or done.stdout).strip()[:600])


def wait_for(cfg: dict[str, str]) -> None:
    print("  waiting for the backend...", flush=True)
    deadline = time.monotonic() + HEALTH_WAIT
    state = None
    while time.monotonic() < deadline:
        state = health(cfg["health"])
        if state and state.get("ok") and not state.get("stale"):
            print("  the backend is up on the new code")
            return
        time.sleep(2)
    said = "is not answering" if state is None else "is answering, but reports stale code"
    raise Refused(f"after {HEALTH_WAIT:.0f} s the backend {said}. The files on the "
                  "server are updated; check the backend's logs.")


def deploy(cfg: dict[str, str], incoming: list[str], state: dict | None) -> None:
    busy = (state or {}).get("working") or []
    if busy:
        job = busy[0]
        raise Refused(f"the app is running a {job.get('what')} job "
                      f"({job.get('done')}/{job.get('total')}). Deploy after it finishes.")
    if state is None:
        print("\nThe backend is not answering, so no job can be checked. Going ahead.")

    print("\nDeploying")
    if incoming:
        merge_theirs(cfg)
    theirs = f"refs/remotes/{cfg['remote']}/{BRANCH}"
    if not lines(git("log", "--format=%h", f"{theirs}..HEAD").stdout):
        if state and state.get("stale"):
            print("  nothing new to send, but the backend is stale; restarting it")
            restart(cfg)
        else:
            print("  nothing to send; this copy now holds everything the server has")
        return

    sha = git("rev-parse", "HEAD").stdout.strip()
    pushed = git("push", "--quiet", cfg["remote"], f"HEAD:refs/heads/{DEPLOY}", check=False)
    if pushed.returncode != 0:
        stranded = unfinished(cfg)
        if stranded:
            raise Refused(
                f"the server's {DEPLOY} branch holds commits that are neither here nor in "
                f"its {BRANCH}:\n      " + "\n      ".join(stranded[:10])
                + ("\n      ..." if len(stranded) > 10 else "")
                + "\n    That is another copy's deploy that never finished, usually "
                "because the server refused it. Finish it from the machine that made "
                "those commits: fix what the server reported and deploy again there. "
                f"To ship them from here instead, `git merge {cfg['remote']}/{DEPLOY}` "
                "and deploy again. Nothing was sent.")
        raise Refused("the push was refused:\n    "
                      + (pushed.stderr or pushed.stdout).strip()[:600])
    print(f"  pushed {sha[:10]} to the server's {DEPLOY} branch")

    code = ssh(cfg, f"{cfg['run']} companion_app/scripts/server_update.py {sha}")
    if code == 2 and not (state and state.get("stale")):
        print("  the server was already at this commit")
        return
    if code not in (0, 2):
        raise Refused("the server refused the update (above). Its files are as they were "
                      "unless it says otherwise.")
    restart(cfg)
    git("fetch", "--quiet", cfg["remote"], BRANCH)
    if git("rev-parse", f"refs/remotes/{cfg['remote']}/{BRANCH}").stdout.strip() != sha:
        raise Refused(f"the server's {BRANCH} is not at {sha[:10]} after the update")
    print(f"\nDeployed {sha[:10]}.")


def unfinished(cfg: dict[str, str]) -> list[str]:
    """Commits on the server's deploy branch that this copy does not hold.

    The push to `deploy` is refused only when it would not fast-forward, and
    after the merge of the server's master that leaves one cause: another copy
    pushed there and the server never took it into master."""
    if git("fetch", "--quiet", cfg["remote"], DEPLOY, check=False).returncode != 0:
        return []
    return lines(git("log", "--format=%h %s",
                     f"HEAD..refs/remotes/{cfg['remote']}/{DEPLOY}", check=False).stdout)


def bring_back(cfg: dict[str, str], incoming: list[str]) -> None:
    """Merge the server's commits here, and nothing else."""
    print("\nPulling")
    if incoming:
        merge_theirs(cfg)
    print("  this copy now holds everything the server has committed. "
          "Nothing was sent.")


def keep_caches(cfg: dict[str, str]) -> None:
    """Copy the server's gitignored records here. A failure is reported, not raised:
    the merge or deploy before it has already happened."""
    print("\nCopying the server's gitignored records", flush=True)
    done = subprocess.run(["ssh", "-o", "BatchMode=yes", cfg["ssh"],
                           f"{cfg['run']} companion_app/scripts/server_caches.py"],
                          stdout=subprocess.PIPE)
    if done.returncode != 0:
        print("  not copied: the server's script failed (above). A server that has "
              "not been deployed to since it was added does not have it yet.")
        return
    try:
        with tarfile.open(fileobj=io.BytesIO(done.stdout), mode="r:") as tar:
            members = [m for m in tar.getmembers() if m.isfile()
                       and m.name.startswith(CACHES) and ".." not in m.name.split("/")]
            # Never write over a file this copy tracks, whatever the server sent.
            ignored = set(git("check-ignore", "-z", "--stdin", check=False,
                              stdin="\0".join(m.name for m in members)).stdout.split("\0"))
            kept = [m for m in members if m.name in ignored]
            for member in kept:
                tar.extract(member, path=str(REPO), filter="data")
    except (tarfile.TarError, OSError) as why:
        print(f"  not copied: {why}")
        return
    skipped = len(members) - len(kept)
    print(f"  kept {len(kept)} here"
          + (f"; {skipped} skipped, since git tracks them here" if skipped else ""))
    retire_what_the_server_dropped(kept)


ARTICLES = "companion_app/schemas/articles/"


def retire_what_the_server_dropped(kept: list[tarfile.TarInfo]) -> None:
    """Move aside this copy's saved articles the server no longer holds.

    Copying the server's records here only ever added files. A saved article
    the server had moved aside, because World Anvil no longer has it, stayed
    here, and the six deleted on 19 September 2026 lived on that way. Moved to
    schemas/deleted/, never deleted, and never one a corpus file here claims.
    """
    sys.path.insert(0, str(HERE))
    from wa import retire

    sent = {pathlib.PurePosixPath(m.name).stem for m in kept
            if m.name.startswith(ARTICLES) and m.name.endswith(".json")}
    if not sent:
        # Nothing to measure against, so nothing is moved.
        return
    claimed = set()
    for canon in REPO.glob("*/*/*/canon.md"):
        for line in canon.read_text(encoding="utf-8").split("\n"):
            if line.startswith("wa_id:"):
                claimed.add(line.split(":", 1)[1].strip())
                break
    found = retire.retire_unlisted(sent, claimed)
    if found["moved"]:
        print(f"  moved aside {len(found['moved'])} saved article(s) the server no "
              f"longer holds: {', '.join(found['moved'])}")
    if found["held"]:
        print(f"  {found['held']}")


def restart(cfg: dict[str, str]) -> None:
    print("  restarting the backend...", flush=True)
    if ssh(cfg, cfg["restart"]) != 0:
        raise Refused("the restart command failed (above)")
    wait_for(cfg)


def main() -> int:
    # Line by line, so these lines and the server's, which ssh writes
    # straight to the console, come out in the order they happened.
    sys.stdout.reconfigure(line_buffering=True, errors="replace")
    args = sys.argv[1:]
    go, pull, suite = "--go" in args, "--pull" in args, "--suite" in args
    if [a for a in args if a not in ("--go", "--pull", "--suite")] or go + pull + suite > 1:
        print(__doc__)
        return 1
    try:
        cfg = settings()
        if suite:
            # Nothing is fetched, merged or pushed: the server runs the suite
            # against the commit it is on, in a throwaway worktree.
            code = ssh(cfg, f"{cfg['run']} companion_app/scripts/server_update.py --suite")
            return 0 if code == 0 else 1
        incoming, outgoing = survey(cfg)
        state = report(cfg, incoming, outgoing)
        if pull:
            bring_back(cfg, incoming)
            keep_caches(cfg)
            return 0
        if not go:
            print("\nNothing was changed. Run again with --go to deploy, "
                  "or with --pull to bring the server's commits here only.")
            return 0
        deploy(cfg, incoming, state)
        keep_caches(cfg)
    except Refused as why:
        print(f"\nStopped: {why}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
