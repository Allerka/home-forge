"""Write the server's gitignored records to stdout as a tar, for a desktop to keep.

Runs on the server, inside the app's environment and as the user the backend
runs as. `deploy.py` calls it over SSH at the end of a pull or a deploy, so each
desktop holds a copy of what git never carries:

- `companion_app/schemas/`: every article as the site returned it, the
  categories and timelines read from it, and the copies taken before a pull.
- `companion_app/state/chronology-state.json` and its legacy twin: which
  World Anvil timeline entry belongs to which date. These cannot be read back
  from the site, and without them a chronology push would create every entry
  a second time.

    python companion_app/scripts/server_caches.py > caches.tar

Only ignored files under those two folders are sent. Nothing here writes to
the working copy. A summary goes to stderr, with any tracked file the server
holds uncommitted, since those reach a desktop only once something commits
them.
"""

from __future__ import annotations

import pathlib
import subprocess
import sys
import tarfile

HERE = pathlib.Path(__file__).resolve().parent.parent
REPO = HERE.parent
FOLDERS = ("companion_app/schemas", "companion_app/state")


def git(*args: str) -> str:
    return subprocess.run(("git", *args), cwd=str(REPO), capture_output=True,
                          text=True, encoding="utf-8", errors="replace",
                          check=True).stdout


def main() -> int:
    ignored = [p for p in git("ls-files", "-z", "--others", "--ignored",
                              "--exclude-standard", "--", *FOLDERS).split("\0") if p]
    with tarfile.open(fileobj=sys.stdout.buffer, mode="w|") as tar:
        for path in ignored:
            tar.add(str(REPO / path), arcname=path, recursive=False)
    size = sum((REPO / p).stat().st_size for p in ignored)
    print(f"  the server sent {len(ignored)} gitignored records "
          f"({size / 1_000_000:.1f} MB)", file=sys.stderr)
    loose = [line for line in git("status", "--porcelain", "--untracked-files=no").splitlines()
             if line.strip()]
    if loose:
        print("  uncommitted on the server, and not copied here:", file=sys.stderr)
        for line in loose[:10]:
            print(f"    {line}", file=sys.stderr)
        if len(loose) > 10:
            print(f"    ... and {len(loose) - 10} more", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
