"""Trace model and parser for Dogwood trace.log files, independent of Dogwood.

A line looks like
  @<t> scope(principal: NS::Type::"id", resource: NS::Type::"id")
       [request_context(<fields>)] NS::Action::"<name>"::<kind>(<fields>)

The oracles only read the logged fields (input, output, requestId, sessionId,
callerPrincipal) and the timestamp, never Dogwood's verdicts.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path
from typing import Any

UNITS = {"s": 1, "m": 60, "h": 3600, "d": 86400}


def dur(text: str) -> int:
    """'15m' -> 900 seconds."""
    return int(text[:-1]) * UNITS[text[-1]]


@dataclass(frozen=True)
class Entity:
    ty: str
    id: str


@dataclass
class Event:
    t: int
    ns: str
    action: str
    kind: str                      # request | response | error | ...
    principal: Entity
    fields: dict[str, Any] = field(default_factory=dict)
    index: int = 0                 # position in the trace

    @property
    def rid(self) -> str | None:
        return self.fields.get("requestId")

    @property
    def session(self) -> str | None:
        return self.fields.get("sessionId")

    def inp(self, k: str, default: Any = None) -> Any:
        return self.fields.get("input", {}).get(k, default)

    def out(self, k: str, default: Any = None) -> Any:
        return self.fields.get("output", {}).get(k, default)


class _P:
    """Tiny recursive-descent parser for the field syntax."""

    def __init__(self, s: str):
        self.s, self.i = s, 0

    def ws(self) -> None:
        while self.i < len(self.s) and self.s[self.i].isspace():
            self.i += 1

    def eat(self, tok: str) -> None:
        self.ws()
        if not self.s.startswith(tok, self.i):
            raise ValueError(f"expected {tok!r} at {self.i}: {self.s[self.i:self.i + 40]!r}")
        self.i += len(tok)

    def peek(self, tok: str) -> bool:
        self.ws()
        return self.s.startswith(tok, self.i)

    def ident(self) -> str:
        self.ws()
        m = re.compile(r"[A-Za-z_][A-Za-z0-9_]*").match(self.s, self.i)
        if not m:
            raise ValueError(f"identifier expected at {self.i}")
        self.i = m.end()
        return m.group(0)

    def string(self) -> str:
        self.eat('"')
        out = []
        while self.s[self.i] != '"':
            if self.s[self.i] == "\\":
                self.i += 1
            out.append(self.s[self.i])
            self.i += 1
        self.i += 1
        return "".join(out)

    def value(self) -> Any:
        self.ws()
        c = self.s[self.i]
        if c == "{":
            return self.record()
        if c == '"':
            return self.string()
        if c == "-" or c.isdigit():
            m = re.compile(r"-?\d+").match(self.s, self.i)
            self.i = m.end()
            return int(m.group(0))
        name = self.ident()
        if name in ("true", "false"):
            return name == "true"
        if self.peek("("):                      # decimal("2.0"), datetime("...")
            self.eat("(")
            arg = self.string()
            self.eat(")")
            return Decimal(arg) if name == "decimal" else arg
        path = [name]                           # entity: A::B::"id"
        while self.peek("::"):
            self.eat("::")
            if self.peek('"'):
                return Entity("::".join(path), self.string())
            path.append(self.ident())
        raise ValueError(f"bad value {name!r}")

    def record(self) -> dict[str, Any]:
        self.eat("{")
        out: dict[str, Any] = {}
        while not self.peek("}"):
            k = self.ident()
            self.eat(":")
            out[k] = self.value()
            if self.peek(","):
                self.eat(",")
        self.eat("}")
        return out

    def args(self) -> dict[str, Any]:
        """(k: v, ...) -> dict"""
        self.eat("(")
        out: dict[str, Any] = {}
        while not self.peek(")"):
            k = self.ident()
            self.eat(":")
            out[k] = self.value()
            if self.peek(","):
                self.eat(",")
        self.eat(")")
        return out


LINE = re.compile(r"^@(\d+)\s+")


def parse_line(line: str, index: int = 0) -> Event:
    m = LINE.match(line)
    if not m:
        raise ValueError(f"no timestamp: {line[:60]!r}")
    p = _P(line)
    p.i = m.end()
    p.eat("scope")
    scope = p.args()
    if p.peek("request_context"):
        p.eat("request_context")
        p.args()                                 # request-only context: not used by oracles
    ns_path = [p.ident()]
    while True:
        p.eat("::")
        if p.peek('"'):
            action = p.string()
            break
        ns_path.append(p.ident())
    p.eat("::")
    kind = p.ident()
    fields = p.args()
    principal = fields.get("callerPrincipal") or scope["principal"]
    return Event(int(m.group(1)), ns_path[0], action, kind, principal, fields, index)


def load(path: Path) -> list[Event]:
    lines = [l for l in path.read_text(encoding="utf-8-sig").splitlines() if l.strip()]
    return [parse_line(l, i) for i, l in enumerate(lines)]
