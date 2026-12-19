"""What a repository should look like: the built-in defaults, overridden by a TOML file.

The defaults are a hardened baseline that suits most repositories. A config file only lists what differs from them, for
example the CI checks a ruleset should require. Settings whose default is ``None`` are left alone unless the file sets
them.
"""

from __future__ import annotations

import json
import tomllib
from dataclasses import MISSING, Field, dataclass, field, fields, replace
from pathlib import Path
from typing import Any

DEFAULT_CONFIG_PATH = Path(".github/repo-settings.toml")


class ConfigError(ValueError):
    """The config file is malformed: an unknown section or key, or a value of the wrong type."""


def _choice(default: str, *choices: str) -> Any:  # noqa: ANN401 -- a dataclass field, typed by its annotation
    return field(default=default, metadata={"choices": choices})


def _optional(kind: type) -> Any:  # noqa: ANN401 -- a dataclass field, typed by its annotation
    return field(default=None, metadata={"type": kind})


@dataclass(frozen=True)
class Merge:
    """How pull requests are merged (Settings > General > Pull Requests)."""

    merge_commit: bool = True
    squash: bool = False
    rebase: bool = False
    delete_branch_on_merge: bool = True
    update_branch: bool = True
    auto_merge: bool | None = _optional(bool)


@dataclass(frozen=True)
class Features:
    """Repository features (Settings > General > Features). Left alone unless set."""

    issues: bool | None = _optional(bool)
    wiki: bool | None = _optional(bool)
    projects: bool | None = _optional(bool)
    discussions: bool | None = _optional(bool)


@dataclass(frozen=True)
class Actions:
    """GitHub Actions permissions (Settings > Actions > General)."""

    default_token: str = _choice("read", "read", "write")
    can_approve_prs: bool = False
    sha_pinning_required: bool = True
    fork_pr_approval: str = _choice(
        "all_external_contributors",
        "all_external_contributors",
        "first_time_contributors",
        "first_time_contributors_new_to_github",
    )


@dataclass(frozen=True)
class Security:
    """Security features (Settings > Advanced Security)."""

    dependabot_alerts: bool = True
    dependabot_security_updates: bool = False
    secret_scanning: bool = True
    push_protection: bool = True
    private_vulnerability_reporting: bool = True
    codeql: bool | None = _optional(bool)


@dataclass(frozen=True)
class Ruleset:
    """A ruleset protecting the default branch (Settings > Rules > Rulesets)."""

    enabled: bool = True
    name: str = "Protect default branch"
    required_approvals: int = 0
    dismiss_stale_reviews: bool = True
    require_code_owner_review: bool = False
    require_thread_resolution: bool = True
    required_checks: tuple[str, ...] = ()
    required_checks_source: str = _choice("github-actions", "github-actions", "any")
    strict_checks: bool = True
    admin_bypass: str = _choice("none", "none", "pull_request", "always")
    delete_classic_protection: bool = True


@dataclass(frozen=True)
class Release:
    """A deploy key for a release job to push past the ruleset, in an environment only the default branch can use."""

    deploy_key: bool = False
    environment: str = "release"
    secret: str = "RELEASE_DEPLOY_KEY"  # noqa: S105 -- the secret's name, not its value
    key_title: str = "release (configure-gh-repo)"


@dataclass(frozen=True)
class Pages:
    """GitHub Pages, deployed by a workflow (Settings > Pages)."""

    enabled: bool = False


@dataclass(frozen=True)
class Contributions:
    """Who may open pull requests and issues. GitHub has no API for this, so "collaborators" prints a manual step."""

    pull_requests: str = _choice("everyone", "everyone", "collaborators")
    issues: str = _choice("everyone", "everyone", "collaborators")


@dataclass(frozen=True)
class Config:
    """All settings, one attribute per section of the config file."""

    merge: Merge = field(default_factory=Merge)
    features: Features = field(default_factory=Features)
    actions: Actions = field(default_factory=Actions)
    security: Security = field(default_factory=Security)
    ruleset: Ruleset = field(default_factory=Ruleset)
    release: Release = field(default_factory=Release)
    pages: Pages = field(default_factory=Pages)
    contributions: Contributions = field(default_factory=Contributions)

    def __post_init__(self) -> None:
        """Reject combinations GitHub would refuse."""
        if not (self.merge.merge_commit or self.merge.squash or self.merge.rebase):
            raise ConfigError("[merge]: at least one of merge_commit, squash and rebase must be true")
        if self.ruleset.required_approvals < 0:
            raise ConfigError("[ruleset] required_approvals: must be 0 or more")


def _expected_type(f: Field[Any]) -> type:
    if "type" in f.metadata:
        return f.metadata["type"]  # type: ignore[no-any-return]
    default = f.default if f.default is not MISSING else None
    return type(default)


def _coerce(section: str, f: Field[Any], value: object) -> object:
    where = f"[{section}] {f.name}"
    expected = _expected_type(f)
    if expected is tuple:
        if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
            raise ConfigError(f"{where}: expected a list of strings, got {value!r}")
        return tuple(value)
    # bool is a subclass of int, so compare types exactly.
    if type(value) is not expected:
        raise ConfigError(f"{where}: expected {expected.__name__}, got {value!r}")
    choices = f.metadata.get("choices")
    if choices and value not in choices:
        raise ConfigError(f"{where}: expected one of {', '.join(map(repr, choices))}, got {value!r}")
    return value


def parse_config(data: dict[str, Any]) -> Config:
    """Build a :class:`Config` from parsed TOML, applying it over the defaults.

    Args:
        data: The parsed TOML document.

    Returns:
        The defaults, with every value the document sets replaced.

    Raises:
        ConfigError: On an unknown section or key, or a value of the wrong type.
    """
    config = Config()
    sections = {f.name: f for f in fields(Config)}
    updates: dict[str, Any] = {}
    for name, table in data.items():
        if name not in sections:
            raise ConfigError(f"unknown section [{name}]; expected one of: {', '.join(sections)}")
        if not isinstance(table, dict):
            raise ConfigError(f"[{name}] must be a table")
        current = getattr(config, name)
        keys = {f.name: f for f in fields(current)}
        values: dict[str, Any] = {}
        for key, value in table.items():
            if key not in keys:
                raise ConfigError(f"[{name}]: unknown key {key!r}; expected one of: {', '.join(keys)}")
            values[key] = _coerce(name, keys[key], value)
        updates[name] = replace(current, **values)
    return replace(config, **updates)


def unlisted_keys(data: dict[str, Any]) -> list[str]:
    """List the settings a config file leaves out, so the tool's defaults apply to them.

    Keys whose default is to leave the setting alone (``None``) aren't listed: leaving them out changes nothing.

    Args:
        data: The parsed TOML document.

    Returns:
        The missing keys as ``section.key``, in the order :func:`dump_config` writes them.
    """
    defaults = Config()
    missing = []
    for section in fields(Config):
        table = data.get(section.name, {})
        for f in fields(getattr(defaults, section.name)):
            if f.name not in table and getattr(getattr(defaults, section.name), f.name) is not None:
                missing.append(f"{section.name}.{f.name}")
    return missing


def read_config(path: Path | None) -> tuple[Config, list[str]]:
    """Load a config file, and list the settings it leaves to the tool's defaults.

    Args:
        path: The file to read. ``None`` means the defaults.

    Returns:
        The resulting settings, and the keys the file doesn't set (see :func:`unlisted_keys`). Without a file, nothing
        is listed: every setting is a default by choice.

    Raises:
        ConfigError: If the file isn't valid TOML or doesn't describe valid settings.
    """
    if path is None:
        return Config(), []
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError as exc:
        raise ConfigError(f"{path}: {exc}") from exc
    try:
        return parse_config(data), unlisted_keys(data)
    except ConfigError as exc:
        raise ConfigError(f"{path}: {exc}") from exc


def load_config(path: Path | None) -> Config:
    """Load a config file, or return the defaults when there is none.

    Args:
        path: The file to read. ``None`` means the defaults.

    Returns:
        The resulting settings.

    Raises:
        ConfigError: If the file isn't valid TOML or doesn't describe valid settings.
    """
    return read_config(path)[0]


def _toml_value(value: object) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, tuple):
        return "[" + ", ".join(json.dumps(v) for v in value) + "]"
    if isinstance(value, str):
        return json.dumps(value)
    return str(value)


def dump_config(config: Config) -> str:
    """Render settings as a TOML config file, with every key listed.

    Keys left alone by default (``None``) are written as comments, so the file shows everything that can be set.

    Args:
        config: The settings to render.

    Returns:
        The TOML text, which :func:`parse_config` reads back to the same settings.
    """
    lines = [
        "# Settings for configure-gh-repo: https://github.com/aidotse/configure-gh-repo",
        "# Keep every key: a key you delete takes the tool's default, which a later version may change.",
        "# Commented keys are left alone on the repository unless you set them.",
    ]
    for section in fields(Config):
        table = getattr(config, section.name)
        doc = (type(table).__doc__ or "").strip().splitlines()[0]
        lines += ["", f"# {doc}", f"[{section.name}]"]
        for f in fields(table):
            value = getattr(table, f.name)
            choices = f.metadata.get("choices")
            hint = f"  # one of: {', '.join(choices)}" if choices else ""
            if value is None:
                lines.append(f"# {f.name} = true")
            else:
                lines.append(f"{f.name} = {_toml_value(value)}{hint}")
    return "\n".join(lines) + "\n"
