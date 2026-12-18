"""Shared types: the repository being configured, and the outcome of checking one setting."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import Any

from configure_gh_repo.gh import Gh, GhError


class Status(StrEnum):
    """How a setting compares with what the config asks for."""

    OK = "ok"
    DIFF = "diff"
    SKIP = "skip"
    MANUAL = "manual"
    WARN = "warn"


@dataclass(frozen=True)
class Result:
    """The outcome of checking one setting.

    Attributes:
        setting: A dotted name, e.g. ``actions.default_token``.
        status: How the setting compares with the config.
        actual: What the repository has.
        desired: What the config asks for.
        note: Why a setting was skipped, or what to do by hand.
    """

    setting: str
    status: Status
    actual: Any = None
    desired: Any = None
    note: str = ""


def compare(setting: str, actual: object, desired: object) -> Result:
    """Compare a setting's value with the desired one.

    Args:
        setting: The setting's dotted name.
        actual: What the repository has.
        desired: What the config asks for.

    Returns:
        An ``OK`` result when they're equal, a ``DIFF`` otherwise.
    """
    return Result(setting, Status.OK if actual == desired else Status.DIFF, actual, desired)


class NotAdminError(GhError):
    """The user isn't an admin of the repository, so most settings can be neither read nor changed."""


@dataclass(frozen=True)
class Repo:
    """The repository being configured, as GitHub reports it.

    Attributes:
        slug: ``owner/name``.
        default_branch: The default branch, e.g. ``main``.
        visibility: ``public``, ``private`` or ``internal``.
        data: The full ``GET /repos/{owner}/{repo}`` response.
    """

    slug: str
    default_branch: str
    visibility: str
    data: dict[str, Any]

    @property
    def public(self) -> bool:
        """Whether the repository is public; some settings exist only for public repositories."""
        return self.visibility == "public"


def fetch_repo(gh: Gh) -> Repo:
    """Read the repository and check that the user is an admin.

    Raises:
        NotAdminError: If the user isn't an admin.
        GhError: If the repository can't be read.
    """
    data = gh.api("GET", "repos/{repo}")
    if not data.get("permissions", {}).get("admin", False):
        raise NotAdminError(f"you need admin access to {gh.repo} to read and change its settings")
    return Repo(gh.repo, data["default_branch"], data.get("visibility", "public"), data)
