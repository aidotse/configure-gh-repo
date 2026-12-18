"""A thin wrapper around the GitHub CLI, so the tool reuses the user's ``gh auth login``."""

from __future__ import annotations

import json
import re
import shutil
import subprocess  # noqa: S404 -- the tool's whole job is to drive `gh`
from dataclasses import dataclass
from typing import Any

_STATUS = re.compile(r"\(HTTP (\d{3})\)")


class GhError(RuntimeError):
    """A ``gh`` command failed.

    Attributes:
        status: The HTTP status GitHub returned, when ``gh`` reported one.
    """

    def __init__(self, message: str, status: int | None = None) -> None:
        """Record the error message and HTTP status."""
        super().__init__(message)
        self.status = status


def _run(args: list[str], stdin: str | None = None) -> subprocess.CompletedProcess[str]:
    return subprocess.run(args, input=stdin, capture_output=True, text=True, check=False)  # noqa: S603


@dataclass
class Gh:
    """Calls the GitHub REST API for one repository through ``gh``.

    Attributes:
        repo: The repository, as ``owner/name``.
    """

    repo: str

    def api(self, method: str, path: str, body: dict[str, Any] | None = None, *, missing_ok: bool = False) -> Any:  # noqa: ANN401 -- JSON from the API has no static shape
        """Call a REST endpoint.

        Args:
            method: The HTTP method.
            path: The endpoint, relative to the API root. ``{repo}`` is replaced by the repository.
            body: A JSON body to send.
            missing_ok: Return ``None`` on a 404 instead of raising.

        Returns:
            The parsed JSON response; ``{}`` for an empty one.

        Raises:
            GhError: If the call fails.
        """
        endpoint = path.format(repo=self.repo)
        args = ["gh", "api", "--method", method, "-H", "X-GitHub-Api-Version: 2022-11-28", endpoint]
        if body is not None:
            args += ["--input", "-"]
        proc = _run(args, json.dumps(body) if body is not None else None)
        if proc.returncode != 0:
            match = _STATUS.search(proc.stderr)
            status = int(match.group(1)) if match else None
            if missing_ok and status == 404:
                return None
            message = proc.stderr.strip().removeprefix("gh: ") or f"exit code {proc.returncode}"
            raise GhError(f"{method} {endpoint}: {message}", status)
        return json.loads(proc.stdout) if proc.stdout.strip() else {}

    def set_secret(self, name: str, value: str, *, environment: str) -> None:
        """Store an environment secret; ``gh`` encrypts it with the repository's public key.

        Raises:
            GhError: If ``gh`` fails.
        """
        args = ["gh", "secret", "set", name, "--env", environment, "--repo", self.repo]
        proc = _run(args, value)
        if proc.returncode != 0:
            raise GhError(f"gh secret set {name} --env {environment}: {proc.stderr.strip()}")


def require_gh() -> None:
    """Check that ``gh`` is installed and logged in.

    Raises:
        GhError: If it isn't.
    """
    if shutil.which("gh") is None:
        raise GhError("the GitHub CLI (gh) is required: https://cli.github.com")
    if _run(["gh", "auth", "status"]).returncode != 0:
        raise GhError("gh is not logged in: run `gh auth login` first")


_REPO_PATTERNS = (
    re.compile(
        r"^(?:https?://github\.com/|git@github\.com:|ssh://git@github\.com/)(?P<slug>[^/]+/[^/]+?)(?:\.git)?/?$"
    ),
    re.compile(r"^(?P<slug>[A-Za-z0-9._-]+/[A-Za-z0-9._-]+)$"),
)


def parse_repo(text: str) -> str:
    """Turn a repository URL or slug into ``owner/name``.

    Args:
        text: An HTTPS or SSH URL, or an ``owner/name`` slug.

    Returns:
        The ``owner/name`` slug.

    Raises:
        ValueError: If ``text`` names no repository.
    """
    for pattern in _REPO_PATTERNS:
        match = pattern.match(text.strip())
        if match:
            return match.group("slug")
    raise ValueError(f"not a GitHub repository URL or owner/name: {text!r}")


def current_repo() -> str:
    """Return the repository of the current directory, as ``gh`` resolves it (``gh repo set-default`` wins).

    Raises:
        GhError: If the current directory isn't in a GitHub repository.
    """
    proc = _run(["gh", "repo", "view", "--json", "nameWithOwner", "--jq", ".nameWithOwner"])
    if proc.returncode != 0 or not proc.stdout.strip():
        raise GhError("no repository given, and the current directory isn't a GitHub repository; pass --repo")
    return proc.stdout.strip()
