"""The gateway's configuration, `ops/tooly.toml`: upstream servers, teams and what each team may call.

Every mistake is a ConfigError naming the TOML key, so a typo stops the gateway at start-up
instead of quietly granting or hiding tools.
"""

from __future__ import annotations

import re
import tomllib
from dataclasses import dataclass
from pathlib import Path


class ConfigError(ValueError):
    pass


@dataclass(frozen=True)
class Upstream:
    name: str
    url: str | None
    command: tuple[str, ...] | None
    trust: str                      # "internal" or "third-party" (chapter 13)
    env: dict[str, str]


@dataclass(frozen=True)
class Limits:
    calls_per_minute: int | None    # per team, all tools together (chapter 12)
    per_tool: dict[str, int]        # per team and tool


@dataclass(frozen=True)
class Team:
    name: str
    users: frozenset[str]
    tools: tuple[str, ...]
    limits: Limits


@dataclass(frozen=True)
class GatewayConfig:
    upstreams: dict[str, Upstream]
    teams: dict[str, Team]
    resource: str
    max_result_chars: int


def _text(value, key: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ConfigError(f"{key}: must be a non-empty string")
    return value


def _upstream(name: str, raw: dict) -> Upstream:
    key = f"upstreams.{name}"
    if ("url" in raw) == ("command" in raw):
        raise ConfigError(f"{key}: give exactly one of url or command")
    url = _text(raw["url"], f"{key}.url") if "url" in raw else None
    command = None
    if "command" in raw:
        if not isinstance(raw["command"], list) or not raw["command"]:
            raise ConfigError(f"{key}.command: must be a non-empty list")
        command = tuple(_text(part, f"{key}.command") for part in raw["command"])
    if command and not _pinned(command):
        raise ConfigError(f"{key}.command: pin an exact package version (pkg==1.2.3 for uvx, pkg@1.2.3 for npx)")
    trust = raw.get("trust", "internal")
    if trust not in ("internal", "third-party"):
        raise ConfigError(f"{key}.trust: must be internal or third-party")
    env = raw.get("env", {})
    if not isinstance(env, dict) or not all(isinstance(v, str) for v in env.values()):
        raise ConfigError(f"{key}.env: must be a table of strings")
    for variable in env:
        if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", variable):
            raise ConfigError(f"{key}.env: {variable!r} is not a variable name")
    return Upstream(name, url, command, trust, dict(env))


_EXACT = {"uvx": re.compile(r"^[A-Za-z0-9_.\-]+(\[[A-Za-z0-9_,\-]+\])?==[0-9][A-Za-z0-9.+\-]*$"),
          "npx": re.compile(r"^(@[A-Za-z0-9_.\-]+/)?[A-Za-z0-9_.\-]+@[0-9]+\.[0-9]+\.[0-9]+[A-Za-z0-9.+\-]*$")}


def _pinned(command: tuple[str, ...]) -> bool:
    """A package runner (uvx, npx) downloads whatever is newest unless told an exact version."""
    runner = Path(command[0]).name
    if runner not in _EXACT:
        return True
    args = list(command[1:])
    if "--from" in args and args.index("--from") + 1 < len(args):
        package = args[args.index("--from") + 1]
    else:
        package = next((a for a in args if not a.startswith("-")), "")
    return bool(_EXACT[runner].match(package))


def _per_minute(value, key: str) -> int:
    # 0, negatives, text and fractions are mistakes, never "unlimited": leave the key out for that.
    if not isinstance(value, int) or isinstance(value, bool) or value <= 0:
        raise ConfigError(f"{key}: must be a positive whole number of calls per minute")
    return value


def _limits(raw: dict, key: str) -> Limits:
    calls = raw.get("calls_per_minute")
    per_tool = raw.get("per_tool", {})
    if not isinstance(per_tool, dict):
        raise ConfigError(f"{key}.per_tool: must be a table of tool = calls per minute")
    return Limits(None if calls is None else _per_minute(calls, f"{key}.calls_per_minute"),
                  {tool: _per_minute(n, f"{key}.per_tool.{tool}") for tool, n in per_tool.items()})


def _team(name: str, raw: dict, upstreams: dict[str, Upstream]) -> Team:
    key = f"teams.{name}"
    users = raw.get("users")
    if not isinstance(users, list) or not users:
        raise ConfigError(f"{key}.users: must be a non-empty list")
    tools = raw.get("tools")
    if not isinstance(tools, list) or not tools:
        raise ConfigError(f"{key}.tools: must be a non-empty list")
    for pattern in tools:
        upstream, _, rest = _text(pattern, f"{key}.tools").partition(".")
        if upstream not in upstreams or not rest:
            raise ConfigError(f"{key}.tools: {pattern!r} must be '<upstream>.<tool>' or '<upstream>.*' "
                              f"with a configured upstream")
    team = Team(name, frozenset(_text(u, f"{key}.users") for u in users), tuple(tools),
                _limits(raw.get("limits", {}), f"{key}.limits"))
    for tool in team.limits.per_tool:
        if not allowed(team, tool):
            raise ConfigError(f"{key}.limits.per_tool: {tool} is not a tool this team may call")
    return team


def load_config(path: Path) -> GatewayConfig:
    raw = tomllib.loads(Path(path).read_text())
    upstreams = {name: _upstream(name, value) for name, value in raw.get("upstreams", {}).items()}
    if not upstreams:
        raise ConfigError("upstreams: configure at least one")
    teams = {name: _team(name, value, upstreams) for name, value in raw.get("teams", {}).items()}
    seen: dict[str, str] = {}
    for team in teams.values():
        for user in team.users:
            if user in seen:
                raise ConfigError(f"teams.{team.name}.users: {user} is already in team {seen[user]}")
            seen[user] = team.name
    max_chars = raw.get("max_result_chars", 4000)
    if not isinstance(max_chars, int) or isinstance(max_chars, bool) or max_chars <= 0:
        raise ConfigError("max_result_chars: must be a positive whole number")
    return GatewayConfig(upstreams, teams, _text(raw.get("resource"), "resource"), max_chars)


def team_of(config: GatewayConfig, subject: str) -> Team | None:
    """The one team this user belongs to, or None."""
    return next((t for t in config.teams.values() if subject in t.users), None)


def allowed(team: Team, tool: str) -> bool:
    """Exact names only, or '<upstream>.*' for every tool of one upstream. Case matters."""
    for pattern in team.tools:
        if pattern.endswith(".*"):
            prefix = pattern[:-1]                      # "orders."
            if tool.startswith(prefix) and len(tool) > len(prefix):
                return True
        elif tool == pattern:
            return True
    return False
