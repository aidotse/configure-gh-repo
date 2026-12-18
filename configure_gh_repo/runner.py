"""Check or apply every group of settings, in an order that keeps the repository usable throughout."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from configure_gh_repo import environments, repo_settings, ruleset
from configure_gh_repo.config import Config
from configure_gh_repo.gh import Gh, GhError
from configure_gh_repo.model import Repo, Result, Status, fetch_repo

CheckFn = Callable[[Gh, Repo, Config], list[Result]]
ApplyFn = Callable[[Gh, Repo, Config], None]


@dataclass(frozen=True)
class Section:
    """A group of settings that is checked and applied together.

    Attributes:
        name: Shown in the output.
        check: Compares the repository with the config.
        apply: Changes what differs.
    """

    name: str
    check: CheckFn
    apply: ApplyFn


SECTIONS = (
    Section("merge and features", repo_settings.check_repo, repo_settings.apply_repo),
    Section("actions", repo_settings.check_actions, repo_settings.apply_actions),
    Section("security", repo_settings.check_security, repo_settings.apply_security),
    # The release key before the ruleset, so the release path works as soon as the ruleset is enforced.
    Section("release", environments.check_release, environments.apply_release),
    Section("ruleset", ruleset.check_ruleset, ruleset.apply_ruleset),
    Section("pages", environments.check_pages, environments.apply_pages),
    Section("contributions", repo_settings.check_contributions, repo_settings.apply_contributions),
)


def check_all(gh: Gh, config: Config) -> list[Result]:
    """Compare every setting with the config, without changing anything.

    A section GitHub refuses to report (e.g. a feature the plan doesn't include) becomes a warning, and the other
    sections are still checked.

    Raises:
        NotAdminError: If the user isn't an admin of the repository.
    """
    repo = fetch_repo(gh)
    results: list[Result] = []
    for section in SECTIONS:
        try:
            results += section.check(gh, repo, config)
        except GhError as exc:
            results.append(Result(section.name, Status.WARN, note=str(exc)))
    return results


def apply_all(gh: Gh, config: Config, log: Callable[[str], None]) -> list[Result]:
    """Change every setting that differs from the config, then check them all again.

    A section GitHub refuses to change (e.g. one an organisation policy locks) is logged, and the others still run.

    Args:
        gh: The repository's API client.
        config: The settings to apply.
        log: Receives one line per section.

    Returns:
        The final check, after applying.

    Raises:
        NotAdminError: If the user isn't an admin of the repository.
    """
    repo = fetch_repo(gh)
    for section in SECTIONS:
        try:
            before = section.check(gh, repo, config)
            if not any(r.status is Status.DIFF for r in before):
                continue
            section.apply(gh, repo, config)
            log(f"updated {section.name}")
            repo = fetch_repo(gh)  # later sections read repository data the change may have touched
        except GhError as exc:
            log(f"could not update {section.name}: {exc}")
    return check_all(gh, config)
