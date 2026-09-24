"""The World Anvil side of the tool: everything that is not HTTP and not a check.

Plain modules with no web framework in them, so the editor, the command-line
scripts and the suite all import the same code.

**Nothing is imported here.** Two of these read credentials as they load and
exit without them — `push` and `create` — and the editor has to keep working
for somebody who has not set any. So a module is imported when it is wanted,
which is also why `api/publish.py` reaches for `push` inside a function rather
than at the top of the file.
"""
