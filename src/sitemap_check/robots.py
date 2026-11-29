"""A small robots.txt reader: groups, Allow/Disallow with * and $, longest match wins (RFC 9309 rules)."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from urllib.parse import unquote


@dataclass
class Group:
    agents: list[str]
    rules: list[tuple[bool, str]] = field(default_factory=list)  # (allow, pattern)


@dataclass
class Robots:
    groups: list[Group]
    sitemaps: list[str]

    def group_for(self, agent: str) -> Group | None:
        agent = agent.lower()
        best, best_len = None, -1
        for g in self.groups:
            for a in g.agents:
                a = a.lower()
                if a != "*" and a in agent and len(a) > best_len:
                    best, best_len = g, len(a)
        if best is not None:
            return best
        merged = [g for g in self.groups if "*" in g.agents]
        if not merged:
            return None
        return Group(["*"], [r for g in merged for r in g.rules])

    def allowed(self, path_and_query: str, agent: str = "*") -> tuple[bool, str]:
        """Return (allowed, matching rule text)."""
        g = self.group_for(agent)
        if g is None:
            return True, ""
        target = _norm(path_and_query)
        best = (-1, True, "")
        for allow, pattern in g.rules:
            if pattern == "":
                continue
            if _matches(_norm(pattern), target):
                length = len(pattern)
                if length > best[0] or (length == best[0] and allow and not best[1]):
                    best = (length, allow, ("Allow: " if allow else "Disallow: ") + pattern)
        return best[1], best[2]


def _norm(s: str) -> str:
    # compare percent-decoded, except keep the wildcard characters
    return unquote(s)


def _matches(pattern: str, target: str) -> bool:
    anchored = pattern.endswith("$")
    if anchored:
        pattern = pattern[:-1]
    rx = "".join(".*" if ch == "*" else re.escape(ch) for ch in pattern)
    return re.match(rx + ("$" if anchored else ""), target) is not None


def parse(text: str) -> Robots:
    groups: list[Group] = []
    sitemaps: list[str] = []
    current: Group | None = None
    collecting_agents = False
    for raw in text.splitlines():
        line = raw.split("#", 1)[0].strip()
        if not line or ":" not in line:
            continue
        key, _, value = line.partition(":")
        key, value = key.strip().lower(), value.strip()
        if key == "user-agent":
            if not collecting_agents or current is None:
                current = Group([])
                groups.append(current)
            current.agents.append(value)
            collecting_agents = True
        elif key in ("allow", "disallow"):
            collecting_agents = False
            if current is not None:
                current.rules.append((key == "allow", value))
        elif key == "sitemap":
            sitemaps.append(value)
    return Robots(groups, sitemaps)
