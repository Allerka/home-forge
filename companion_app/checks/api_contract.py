"""What the editor expects from the backend, read out of the editor itself.

The two halves of this tool agree on shape by hand. The backend builds plain
dicts and every route is annotated `-> dict`, so FastAPI's own schema says
nothing about what comes back; the editor declares the shapes it expects in
`web/src/api.ts` and trusts them. Nothing checked that the two still matched.
Both suites can pass while a renamed key empties a panel, because the frontend
tests supply their own JSON and the backend tests only assert that a handler
does not raise.

This module reads `api.ts` and turns it into something a Python test can check
a live response against: the exported type aliases, and the URL each request
binds to a type at its call site. The call site is where the agreement actually
lives — `json<Detail>(`/api/entities/${slug}`)` says that URL answers with a
Detail — so nothing here is a second copy of the contract kept by hand.

Only the subset `api.ts` uses is understood: object literals, arrays, unions,
optional members, string literal types, index signatures, references to other
aliases, and `Record`, `Omit`, `Partial` and `Array`. Anything else raises
rather than being skipped, so a construct this cannot read fails the suite
instead of quietly going unchecked.

The check is one-sided on purpose. A response carrying more than the editor
declares is fine — the editor ignores what it does not read — so only a missing
required member or a value of the wrong type is a problem.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any, Iterator, NamedTuple

PRIMITIVES = {"string", "number", "boolean", "null", "unknown", "any", "undefined"}

# Generics used in api.ts. Anything else is a parse error rather than a guess.
GENERICS = {"Record", "Omit", "Partial", "Array"}


class Member(NamedTuple):
    """One property of an object type."""

    name: str
    node: Any
    optional: bool


class Binding(NamedTuple):
    """A URL, and the type the editor expects back from it.

    `url` is the request path with every interpolated value replaced by `{}`,
    so `/api/entities/${slug}/live` is recorded as `/api/entities/{}/live`.
    """

    url: str
    method: str
    node: Any
    line: int


class ContractError(Exception):
    """The TypeScript said something this cannot read."""


# --------------------------------------------------------------------------
# Reading the TypeScript
# --------------------------------------------------------------------------

_TOKEN = re.compile(
    r"""
    (?P<space>\s+)
  | (?P<line_comment>//[^\n]*)
  | (?P<block_comment>/\*.*?\*/)
  | (?P<string>"[^"]*"|'[^']*')
  | (?P<name>[A-Za-z_$][A-Za-z0-9_$]*)
  | (?P<punct>[{}\[\]<>();:?|&,.=]|\.\.\.)
    """,
    re.VERBOSE | re.DOTALL,
)


def _tokens(source: str) -> list[str]:
    """Every token of a type expression, comments and whitespace dropped."""
    out: list[str] = []
    at = 0
    while at < len(source):
        match = _TOKEN.match(source, at)
        if match is None:
            raise ContractError(f"cannot read {source[at:at + 30]!r}")
        at = match.end()
        kind = match.lastgroup
        if kind in ("space", "line_comment", "block_comment"):
            continue
        out.append(match.group())
    return out


class _Parser:
    """Recursive descent over the type grammar api.ts uses."""

    def __init__(self, tokens: list[str]) -> None:
        self.tokens = tokens
        self.at = 0

    def peek(self) -> str | None:
        return self.tokens[self.at] if self.at < len(self.tokens) else None

    def take(self, expected: str | None = None) -> str:
        token = self.peek()
        if token is None:
            raise ContractError(f"ran out of type, wanted {expected or 'more'}")
        if expected is not None and token != expected:
            raise ContractError(f"wanted {expected!r}, found {token!r}")
        self.at += 1
        return token

    # type := intersect ('|' intersect)*
    def parse(self) -> Any:
        parts = [self.intersect()]
        while self.peek() == "|":
            self.take("|")
            parts.append(self.intersect())
        return parts[0] if len(parts) == 1 else ("union", parts)

    def intersect(self) -> Any:
        parts = [self.postfix()]
        while self.peek() == "&":
            self.take("&")
            parts.append(self.postfix())
        return parts[0] if len(parts) == 1 else ("intersect", parts)

    def postfix(self) -> Any:
        node = self.primary()
        while self.peek() == "[":
            self.take("[")
            self.take("]")
            node = ("array", node)
        return node

    def primary(self) -> Any:
        token = self.peek()
        if token is None:
            raise ContractError("expected a type")
        if token == "{":
            return self.object()
        if token == "(":
            self.take("(")
            inner = self.parse()
            self.take(")")
            return inner
        if token[0] in "\"'":
            self.take()
            return ("literal", token[1:-1])
        if token == "|":  # a union written with a leading bar
            self.take("|")
            return self.primary()
        if re.match(r"^[A-Za-z_$]", token):
            name = self.take()
            if name in PRIMITIVES:
                return ("primitive", name)
            if self.peek() == "<":
                return self.generic(name)
            return ("ref", name)
        raise ContractError(f"expected a type, found {token!r}")

    def generic(self, name: str) -> Any:
        if name not in GENERICS:
            raise ContractError(f"unknown generic {name}")
        self.take("<")
        args = [self.parse()]
        while self.peek() == ",":
            self.take(",")
            args.append(self.parse())
        self.take(">")
        if name == "Array":
            return ("array", args[0])
        if name == "Record":
            return ("record", args[1] if len(args) > 1 else ("primitive", "unknown"))
        if name == "Partial":
            return ("partial", args[0])
        # Omit<T, "a" | "b">
        dropped = args[1] if len(args) > 1 else ("union", [])
        names = [n[1] for n in (dropped[1] if dropped[0] == "union" else [dropped])
                 if n[0] == "literal"]
        return ("omit", args[0], tuple(names))

    def object(self) -> Any:
        self.take("{")
        members: list[Member] = []
        index: Any = None
        while self.peek() != "}":
            if self.peek() == "[":
                # An index signature: [key: string]: T
                self.take("[")
                while self.peek() != "]":
                    self.take()
                self.take("]")
                self.take(":")
                index = self.parse()
            else:
                name_token = self.take()
                name = name_token[1:-1] if name_token[0] in "\"'" else name_token
                optional = False
                if self.peek() == "?":
                    self.take("?")
                    optional = True
                self.take(":")
                members.append(Member(name, self.parse(), optional))
            if self.peek() in (";", ","):
                self.take()
        self.take("}")
        return ("object", tuple(members), index)


def _parse(text: str) -> Any:
    """One whole type expression, with nothing left over.

    The leftover matters: reading `typeof window` as the type named `typeof`
    and dropping the rest is how a construct this cannot handle would slip
    through as something it can.
    """
    parser = _Parser(_tokens(text))
    node = parser.parse()
    if parser.peek() is not None:
        rest = " ".join(parser.tokens[parser.at:])
        raise ContractError(f"cannot read {rest[:40]!r} after the type")
    return node


def _balanced(source: str, start: int, opening: str, closing: str) -> int:
    """The index just past the bracket that closes the one at `start`."""
    depth = 0
    at = start
    while at < len(source):
        char = source[at]
        if char in ("\"", "'", "`"):
            quote = char
            at += 1
            while at < len(source) and source[at] != quote:
                at += 2 if source[at] == "\\" else 1
        elif char == opening:
            depth += 1
        elif char == closing:
            depth -= 1
            if depth == 0:
                return at + 1
        at += 1
    raise ContractError(f"unbalanced {opening} at {start}")


def blanked(source: str) -> str:
    """The file with its comments replaced by spaces, offsets unchanged.

    Scanning for a bracket or a semicolon has to ignore what is inside a
    comment, and an apostrophe in prose — "the editor's" — otherwise reads as
    a quote opening and swallows the rest of the file. Blanking rather than
    deleting keeps every index the same as in the text a person is reading.
    """
    out = list(source)
    at = 0
    while at < len(source):
        char = source[at]
        if char in ("\"", "'", "`"):
            quote = char
            at += 1
            while at < len(source) and source[at] != quote:
                at += 2 if source[at] == "\\" else 1
            at += 1
        elif source.startswith("//", at):
            end = source.find("\n", at)
            end = len(source) if end == -1 else end
            out[at:end] = " " * (end - at)
            at = end
        elif source.startswith("/*", at):
            end = source.find("*/", at)
            end = len(source) if end == -1 else end + 2
            for i in range(at, end):
                if out[i] != "\n":
                    out[i] = " "
            at = end
        else:
            at += 1
    return "".join(out)


def _statement_end(source: str, start: int) -> int:
    """The semicolon closing a declaration, ignoring nested ones.

    A type is written on one line as often as on twenty, so the end is found
    by depth rather than by looking for a closing brace at the margin.
    """
    depth = 0
    at = start
    while at < len(source):
        char = source[at]
        if char in ("\"", "'", "`"):
            quote = char
            at += 1
            while at < len(source) and source[at] != quote:
                at += 2 if source[at] == "\\" else 1
        elif char in "{[(":
            depth += 1
        elif char in "}])":
            depth -= 1
        elif char == ";" and depth == 0:
            return at
        at += 1
    raise ContractError(f"a type declaration with no end at {start}")


def types_in(source: str) -> dict[str, Any]:
    """Every type alias in the file, parsed, exported or not."""
    found: dict[str, Any] = {}
    plain = blanked(source)
    for match in re.finditer(r"^(?:export )?type (\w+) = ", plain, re.MULTILINE):
        end = _statement_end(plain, match.end())
        found[match.group(1)] = _parse(source[match.end():end])
    return found


def bindings_in(source: str) -> list[Binding]:
    """Every `json<T>(url, …)` call, as the URL and the type it expects."""
    out: list[Binding] = []
    for match in re.finditer(r"\bjson<", source):
        start = match.end() - 1
        close = _find_type_args_end(source, start)
        node = _parse(source[start + 1:close])

        call = source.find("(", close)
        if call == -1:
            raise ContractError("a json<T> with no call after it")
        arguments = source[call:_balanced(source, call, "(", ")")]
        url = _first_argument(arguments)
        if url is None:
            continue  # the generic declaration of json itself
        method = "GET"
        found = re.search(r"""method:\s*["'](\w+)["']""", arguments)
        if found:
            method = found.group(1).upper()
        out.append(Binding(url, method, node, source.count("\n", 0, start) + 1))
    return out


def _find_type_args_end(source: str, start: int) -> int:
    """The `>` closing the `<` at `start`, counting nesting."""
    depth = 0
    at = start
    while at < len(source):
        if source[at] == "<":
            depth += 1
        elif source[at] == ">":
            depth -= 1
            if depth == 0:
                return at
        elif source[at] == "(" and depth == 0:
            break
        at += 1
    raise ContractError(f"unbalanced < at {start}")


def _first_argument(arguments: str) -> str | None:
    """The URL a json<T>(…) call asks for, with interpolations blanked."""
    body = arguments[1:].lstrip()
    if body.startswith("`"):
        end = body.index("`", 1)
        return re.sub(r"\$\{[^}]*\}", "{}", body[1:end])
    if body[:1] in ("\"", "'"):
        quote = body[0]
        return body[1:body.index(quote, 1)]
    return None


# --------------------------------------------------------------------------
# Checking a response against one
# --------------------------------------------------------------------------

def _resolve(node: Any, types: dict[str, Any], seen: frozenset[str] = frozenset()) -> Any:
    """A type with its references and operators worked out."""
    kind = node[0]
    if kind == "ref":
        name = node[1]
        if name in seen:
            raise ContractError(f"{name} refers to itself")
        if name not in types:
            raise ContractError(f"no such type {name}")
        return _resolve(types[name], types, seen | {name})
    if kind == "omit":
        inner = _resolve(node[1], types, seen)
        if inner[0] != "object":
            raise ContractError("Omit of something that is not an object")
        kept = tuple(m for m in inner[1] if m.name not in node[2])
        return ("object", kept, inner[2])
    if kind == "partial":
        inner = _resolve(node[1], types, seen)
        if inner[0] != "object":
            raise ContractError("Partial of something that is not an object")
        return ("object", tuple(m._replace(optional=True) for m in inner[1]), inner[2])
    if kind == "intersect":
        members: list[Member] = []
        index: Any = None
        for part in node[1]:
            inner = _resolve(part, types, seen)
            if inner[0] != "object":
                raise ContractError("an intersection of something not an object")
            members.extend(inner[1])
            index = index or inner[2]
        return ("object", tuple(members), index)
    return node


def _names(node: Any) -> str:
    """A type written out, short enough to sit in a failure message."""
    kind = node[0]
    if kind == "primitive":
        return node[1]
    if kind == "literal":
        return f'"{node[1]}"'
    if kind == "array":
        return f"{_names(node[1])}[]"
    if kind == "union":
        return " | ".join(_names(n) for n in node[1])
    if kind == "object":
        return "an object"
    if kind == "record":
        return "a record"
    return node[1] if len(node) > 1 else kind


def mismatches(value: Any, node: Any, types: dict[str, Any], path: str = "") -> list[str]:
    """Where a response disagrees with the type the editor declared for it.

    Extra keys are not reported: the editor reads what it declares and ignores
    the rest, so a backend that adds a field breaks nothing.
    """
    node = _resolve(node, types)
    kind = node[0]
    where = path or "the response"

    if kind == "primitive":
        name = node[1]
        if name in ("unknown", "any"):
            return []
        if name == "null":
            return [] if value is None else [f"{where} is {_kind_of(value)}, not null"]
        if name == "string":
            ok = isinstance(value, str)
        elif name == "number":
            ok = isinstance(value, (int, float)) and not isinstance(value, bool)
        elif name == "boolean":
            ok = isinstance(value, bool)
        else:  # undefined
            ok = value is None
        return [] if ok else [f"{where} is {_kind_of(value)}, not {name}"]

    if kind == "literal":
        return [] if value == node[1] else [f'{where} is {value!r}, not "{node[1]}"']

    if kind == "union":
        for branch in node[1]:
            if not mismatches(value, branch, types, path):
                return []
        return [f"{where} is {_kind_of(value)}, not {_names(node)}"]

    if kind == "array":
        if not isinstance(value, list):
            return [f"{where} is {_kind_of(value)}, not a list"]
        out: list[str] = []
        for i, item in enumerate(value):
            out.extend(mismatches(item, node[1], types, f"{where}[{i}]"))
            if len(out) > 3:
                break
        return out

    if kind == "record":
        if not isinstance(value, dict):
            return [f"{where} is {_kind_of(value)}, not an object"]
        out = []
        for key, item in value.items():
            out.extend(mismatches(item, node[1], types, f"{where}.{key}"))
        return out

    if kind == "object":
        if not isinstance(value, dict):
            return [f"{where} is {_kind_of(value)}, not an object"]
        out = []
        for member in node[1]:
            if member.name not in value:
                if not member.optional:
                    out.append(f"{where}.{member.name} is missing")
                continue
            out.extend(
                mismatches(value[member.name], member.node, types,
                           f"{where}.{member.name}")
            )
        if node[2] is not None:
            declared = {m.name for m in node[1]}
            for key, item in value.items():
                if key not in declared:
                    out.extend(mismatches(item, node[2], types, f"{where}.{key}"))
        return out

    raise ContractError(f"cannot check against {kind}")


def _kind_of(value: Any) -> str:
    """What a value is, in the words the editor's types use."""
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "boolean"
    if isinstance(value, (int, float)):
        return "number"
    if isinstance(value, str):
        return "string"
    if isinstance(value, list):
        return "a list"
    if isinstance(value, dict):
        return "an object"
    return type(value).__name__


def read(path: Path) -> tuple[dict[str, Any], list[Binding]]:
    """The whole contract: every alias, and every URL bound to a type."""
    source = path.read_text(encoding="utf-8")
    return types_in(source), bindings_in(source)


def members(node: Any, types: dict[str, Any]) -> tuple[Member, ...]:
    """The properties of a type, or nothing if it is not an object.

    Used to say how much of a type a run actually saw. Most of what the editor
    declares is optional, so a response missing a member is not a failure — but
    a member no response ever carries is a member nothing has proved, and a key
    renamed on the backend looks exactly like one.
    """
    resolved = _resolve(node, types)
    return resolved[1] if resolved[0] == "object" else ()


def walk(node: Any, types: dict[str, Any]) -> Iterator[Any]:
    """Every node inside one, so a test can assert they all resolve."""
    yield node
    resolved = _resolve(node, types)
    if resolved[0] in ("array", "record"):
        yield from walk(resolved[1], types)
    elif resolved[0] == "union":
        for part in resolved[1]:
            yield from walk(part, types)
    elif resolved[0] == "object":
        for member in resolved[1]:
            yield from walk(member.node, types)
        if resolved[2] is not None:
            yield from walk(resolved[2], types)
