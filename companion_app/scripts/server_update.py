"""Bring the server's working copy up to a commit the desktop has pushed.

Runs on the server, inside the app's environment and as the user the backend
runs as. `deploy.py` calls it over SSH after pushing to the `deploy` branch.
It can be run by hand, but there is rarely a reason to.

    python companion_app/scripts/server_update.py <full sha>

Nothing here forces, resets or discards. A refusal leaves the working copy as
it was and says why. In order:

1. `deploy` must hold the commit the desktop says it pushed, and the checked
   out branch must be able to fast-forward to it. The app commits on every
   publish and pull, so if it committed after the desktop last fetched, it
   cannot. The answer then is to deploy again, which brings those commits back
   first.
2. No file the deploy changes may have uncommitted edits here. The app
   commits what it writes a few seconds after each save (api/records.py),
   but a deploy made in those seconds would merge over the edit, and git
   would either refuse or take it away.
3. New Python requirements are installed.
4. The suite runs against the new commit in a throwaway worktree, with this
   copy's untracked caches copied in, so a failure leaves the live files as
   they were.
5. The branch fast-forwards, after checking again that it still can: the app
   may have committed while the suite ran, and then the answer is the same as
   in step 1.
6. The frontend is rebuilt when anything under web/ changed, or when dist/
   holds no index.html.

Exit status: 0, the copy moved and the backend needs a restart; 2, it was
already at that commit; 1, refused or failed.

    python companion_app/scripts/server_update.py --suite

runs step 4 alone, against the commit the live copy is already at, and moves
nothing: exit 0 when the suite passes, 1 when it fails.
"""

from __future__ import annotations

import os
import pathlib
import shutil
import subprocess
import sys
import tempfile

HERE = pathlib.Path(__file__).resolve().parent.parent
REPO = HERE.parent
DEPLOY = "deploy"
REQUIREMENTS = "companion_app/requirements.txt"
WEB = "companion_app/web/"
# Gitignored, so a fresh worktree lacks them, and the suite reads them.
UNTRACKED_INPUTS = ("companion_app/schemas", "companion_app/state", "companion_app/.env")

MOVED, REFUSED, ALREADY = 0, 1, 2


class Refused(Exception):
    """A reason to stop, worded for the person reading the deploy's output."""


def git(*args: str, cwd: pathlib.Path = REPO) -> str:
    done = subprocess.run(("git", *args), cwd=str(cwd), capture_output=True,
                          text=True, encoding="utf-8", errors="replace")
    if done.returncode != 0:
        raise Refused(f"git {args[0]} failed: "
                      + (done.stderr or done.stdout).strip()[:400])
    return done.stdout


def paths(output: str) -> list[str]:
    return [p for p in output.split("\0") if p]


def run(args: list[str], cwd: pathlib.Path, what: str, *, quiet: bool = False) -> None:
    """Run one step. Quiet steps show their output only when they fail."""
    print(f"  {what}...", flush=True)
    # UTF-8 from the child, so the suite's dashes survive being read back.
    # MERIDIA_DEPLOY has the suite hold itself to its time budget, which is
    # set for this machine.
    done = subprocess.run(args, cwd=str(cwd), capture_output=quiet,
                          env={**os.environ, "PYTHONUTF8": "1", "MERIDIA_DEPLOY": "1"},
                          text=True, encoding="utf-8", errors="replace")
    if done.returncode == 0:
        # A passing run can still have something to say: the suite's warnings
        # are the author's to see, and they do not stop a deploy. So is how
        # long it took, the "took" line and the slowest groups under it, which
        # is how a suite growing slower is seen.
        if quiet:
            timing = False
            for line in (done.stdout or "").splitlines():
                if line.startswith("took "):
                    timing = True
                elif timing and not line.startswith("  "):
                    timing = False
                if timing or line.startswith("warning: "):
                    print(f"    {line}")
        return
    if quiet:
        lines = (done.stdout + done.stderr).splitlines()
        failing = [line for line in lines if "FAIL" in line]
        for line in failing or lines[-30:]:
            print(f"    {line}")
    raise Refused(f"{what} failed (exit {done.returncode})")


def target_of(sha: str) -> tuple[str, str]:
    """-> (HEAD, the deploy commit), once both are known to allow a fast-forward."""
    try:
        git("symbolic-ref", "--quiet", "HEAD")
    except Refused:
        raise Refused("HEAD is detached here, so there is no branch to move") from None
    head = git("rev-parse", "HEAD").strip()
    try:
        target = git("rev-parse", "--verify", f"refs/heads/{DEPLOY}^{{commit}}").strip()
    except Refused:
        raise Refused(f"there is no {DEPLOY} branch here, so the push did not arrive") from None
    if target != sha:
        raise Refused(f"{DEPLOY} holds {target[:10]}, but the desktop pushed {sha[:10]}. "
                      "Another deploy may have run in between.")
    if head == target:
        return head, target
    ahead = subprocess.run(("git", "merge-base", "--is-ancestor", head, target),
                           cwd=str(REPO))
    if ahead.returncode != 0:
        raise Refused("the app has committed here since the desktop last fetched, "
                      "so this copy cannot fast-forward. Nothing was changed. "
                      "Deploy again; it brings those commits back first.")
    return head, target


def clashes(changed: list[str]) -> list[str]:
    """Files the deploy changes that hold uncommitted work here."""
    edited = set(paths(git("diff", "--name-only", "-z", "HEAD")))
    edited |= set(paths(git("ls-files", "--others", "--exclude-standard", "-z")))
    return sorted(edited & set(changed))


def install_requirements(target: str, changed: list[str]) -> None:
    if REQUIREMENTS not in changed:
        return
    wanted = git("show", f"{target}:{REQUIREMENTS}")
    with tempfile.TemporaryDirectory(prefix="meridia-deploy-") as tmp:
        listing = pathlib.Path(tmp) / "requirements.txt"
        listing.write_text(wanted, encoding="utf-8")
        run([sys.executable, "-m", "pip", "install", "--disable-pip-version-check",
             "--quiet", "-r", str(listing)], REPO, "installing the new Python requirements")


def rehearse(target: str, what: str = "running the suite against the new commit") -> None:
    """Run the suite against a commit, beside the live copy."""
    extra = paths(git("ls-files", "--others", "--ignored", "--exclude-standard", "-z",
                      "--", *UNTRACKED_INPUTS))
    with tempfile.TemporaryDirectory(prefix="meridia-deploy-",
                                     ignore_cleanup_errors=True) as tmp:
        tree = pathlib.Path(tmp) / "tree"
        git("worktree", "add", "--detach", "--quiet", str(tree), target)
        try:
            for rel in extra:
                copy = tree / rel
                copy.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(REPO / rel, copy)
            run([sys.executable, "companion_app/selftest.py"], tree, what, quiet=True)
        finally:
            gone = subprocess.run(("git", "worktree", "remove", "--force", str(tree)),
                                  cwd=str(REPO), capture_output=True, text=True)
            if gone.returncode != 0:
                print(f"  could not remove the rehearsal worktree at {tree}; "
                      "`git worktree prune` clears it", flush=True)


def rebuild_web(changed: list[str]) -> bool:
    """Build the frontend beside the live one, then move it into place."""
    web = HERE / "web"
    dist = web / "dist"
    touched = [p for p in changed if p.startswith(WEB)]
    # A dist/ without its index is a build that never finished or a folder
    # recreated empty, and the proxy has nothing to serve from either.
    if not touched and (dist / "index.html").is_file():
        return False
    npm, npx = shutil.which("npm"), shutil.which("npx")
    if not npm or not npx:
        raise Refused("npm is not on PATH, so the frontend cannot be built")
    packages = {WEB + "package.json", WEB + "package-lock.json"}
    if packages & set(touched) or not (web / "node_modules").is_dir():
        run([npm, "ci", "--no-audit", "--no-fund"], web, "installing the frontend's packages")
    staging = web / "dist.new"
    if staging.exists():
        shutil.rmtree(staging)
    run([npx, "tsc", "-b"], web, "type-checking the frontend", quiet=True)
    run([npx, "vite", "build", "--outDir", "dist.new", "--emptyOutDir"], web,
        "building the frontend", quiet=True)
    # Emptied and refilled rather than renamed: a proxy that mounts dist/
    # itself would go on serving the old folder after a rename.
    dist.mkdir(exist_ok=True)
    for old in list(dist.iterdir()):
        if old.is_dir():
            shutil.rmtree(old)
        else:
            old.unlink()
    for new in list(staging.iterdir()):
        new.rename(dist / new.name)
    staging.rmdir()
    return True


def suite_only() -> int:
    """Run the suite against the commit the live copy is at, and nothing else.

    The same throwaway worktree a deploy rehearses in, so nothing here moves,
    commits or restarts. For seeing the suite pass, and how long it takes,
    without a commit to ship.
    """
    head = git("rev-parse", "HEAD").strip()
    print(f"Running the suite against {head[:10]}, the commit the app is on.")
    try:
        rehearse(head, "running the suite")
    except Refused as why:
        print(f"\nThe suite failed: {why}. Nothing was changed.")
        return REFUSED
    print("\nThe suite passed. Nothing was changed.")
    return MOVED


def main() -> int:
    # Line by line, so these lines and those of the steps it runs come out in
    # the order they happened. A character the console cannot show is
    # replaced; a report that dies on a dash says nothing.
    sys.stdout.reconfigure(line_buffering=True, errors="replace")
    if len(sys.argv) != 2:
        print("usage: python companion_app/scripts/server_update.py <full sha> | --suite")
        return REFUSED
    if sys.argv[1] == "--suite":
        return suite_only()
    try:
        head, target = target_of(sys.argv[1])
        if head == target:
            print(f"Already at {target[:10]}. Nothing to update.")
            return ALREADY
        changed = paths(git("diff", "--name-only", "-z", head, target))
        blocked = clashes(changed)
        if blocked:
            raise Refused("these files have uncommitted edits here, and the deploy "
                          "changes them:\n      " + "\n      ".join(blocked)
                          + "\n    The app commits them a few seconds after a save. "
                          "Deploy again then; that brings the commit back first.")
        print(f"Updating {head[:10]} -> {target[:10]}, {len(changed)} files.")
        install_requirements(target, changed)
        rehearse(target)
        # Asked again: the suite takes minutes, and the app goes on committing
        # while it runs. A settings change made on the World page during one
        # left git refusing in its own words. Merging past it would put live a
        # commit the suite never ran against, so this refuses, in these.
        moved = subprocess.run(("git", "merge-base", "--is-ancestor", "HEAD", target),
                               cwd=str(REPO))
        if moved.returncode != 0:
            raise Refused("the app committed here while the suite ran, so this copy "
                          "can no longer fast-forward. The suite passed, and nothing "
                          "was changed. Deploy again; it brings that commit back first.")
        git("merge", "--ff-only", "--quiet", DEPLOY)
        print(f"  fast-forwarded to {target[:10]}")
    except Refused as why:
        print(f"\nRefused: {why}")
        return REFUSED

    try:
        built = rebuild_web(changed)
    except Refused as why:
        print(f"\nThe working copy is at {target[:10]}, but {why}. The page still "
              "serves the previous build, and the backend was not restarted.")
        return REFUSED
    print("  frontend rebuilt" if built else "  frontend unchanged")
    return MOVED


if __name__ == "__main__":
    sys.exit(main())
