"""Merge settings, features, Actions permissions, security features, and who may contribute."""

from __future__ import annotations

from typing import Any

from configure_gh_repo.config import Config
from configure_gh_repo.gh import Gh
from configure_gh_repo.model import Repo, Result, Status, compare

# Config key -> field of `PATCH /repos/{owner}/{repo}`.
_MERGE_FIELDS = {
    "merge_commit": "allow_merge_commit",
    "squash": "allow_squash_merge",
    "rebase": "allow_rebase_merge",
    "delete_branch_on_merge": "delete_branch_on_merge",
    "update_branch": "allow_update_branch",
    "auto_merge": "allow_auto_merge",
}
_FEATURE_FIELDS = {
    "issues": "has_issues",
    "wiki": "has_wiki",
    "projects": "has_projects",
    "discussions": "has_discussions",
}


def _wanted_repo_fields(config: Config) -> dict[str, tuple[str, bool]]:
    """Map each managed repository field to its setting name and desired value."""
    wanted: dict[str, tuple[str, bool]] = {}
    for section, mapping in (("merge", _MERGE_FIELDS), ("features", _FEATURE_FIELDS)):
        table = getattr(config, section)
        for key, api_field in mapping.items():
            value = getattr(table, key)
            if value is not None:
                wanted[api_field] = (f"{section}.{key}", value)
    return wanted


def check_repo(gh: Gh, repo: Repo, config: Config) -> list[Result]:
    """Compare merge settings and features with the config."""
    del gh  # everything needed is in the repository data already
    return [
        compare(name, repo.data.get(api_field), value)
        for api_field, (name, value) in _wanted_repo_fields(config).items()
    ]


def apply_repo(gh: Gh, repo: Repo, config: Config) -> None:
    """Change the merge settings and features that differ."""
    patch = {
        api_field: value
        for api_field, (_, value) in _wanted_repo_fields(config).items()
        if repo.data.get(api_field) != value
    }
    if patch:
        gh.api("PATCH", "repos/{repo}", patch)


def check_actions(gh: Gh, repo: Repo, config: Config) -> list[Result]:
    """Compare the Actions permissions with the config."""
    wanted = config.actions
    workflow = gh.api("GET", "repos/{repo}/actions/permissions/workflow")
    results = [
        compare("actions.default_token", workflow.get("default_workflow_permissions"), wanted.default_token),
        compare("actions.can_approve_prs", workflow.get("can_approve_pull_request_reviews"), wanted.can_approve_prs),
    ]
    permissions = gh.api("GET", "repos/{repo}/actions/permissions")
    if "sha_pinning_required" in permissions:
        results.append(
            compare("actions.sha_pinning_required", permissions["sha_pinning_required"], wanted.sha_pinning_required)
        )
    else:
        results.append(
            Result("actions.sha_pinning_required", Status.WARN, note="GitHub didn't report this setting for the repo")
        )
    if repo.public:
        approval = gh.api("GET", "repos/{repo}/actions/permissions/fork-pr-contributor-approval")
        results.append(compare("actions.fork_pr_approval", approval.get("approval_policy"), wanted.fork_pr_approval))
    else:
        results.append(Result("actions.fork_pr_approval", Status.SKIP, note="public repositories only"))
    return results


def apply_actions(gh: Gh, repo: Repo, config: Config) -> None:
    """Change the Actions permissions that differ."""
    wanted = config.actions
    workflow = gh.api("GET", "repos/{repo}/actions/permissions/workflow")
    if (
        workflow.get("default_workflow_permissions") != wanted.default_token
        or workflow.get("can_approve_pull_request_reviews") != wanted.can_approve_prs
    ):
        gh.api(
            "PUT",
            "repos/{repo}/actions/permissions/workflow",
            {
                "default_workflow_permissions": wanted.default_token,
                "can_approve_pull_request_reviews": wanted.can_approve_prs,
            },
        )
    permissions = gh.api("GET", "repos/{repo}/actions/permissions")
    if permissions.get("sha_pinning_required") != wanted.sha_pinning_required:
        # The endpoint requires `enabled`; pass the current values through so nothing else changes.
        body: dict[str, Any] = {"enabled": permissions.get("enabled", True)}
        if permissions.get("allowed_actions"):
            body["allowed_actions"] = permissions["allowed_actions"]
        body["sha_pinning_required"] = wanted.sha_pinning_required
        gh.api("PUT", "repos/{repo}/actions/permissions", body)
    if repo.public:
        approval = gh.api("GET", "repos/{repo}/actions/permissions/fork-pr-contributor-approval")
        if approval.get("approval_policy") != wanted.fork_pr_approval:
            gh.api(
                "PUT",
                "repos/{repo}/actions/permissions/fork-pr-contributor-approval",
                {"approval_policy": wanted.fork_pr_approval},
            )


def _security_status(repo: Repo, feature: str) -> bool | None:
    analysis = repo.data.get("security_and_analysis")
    if analysis is None:
        return None
    return bool(analysis.get(feature, {}).get("status") == "enabled")


def _security_state(gh: Gh, repo: Repo, config: Config) -> dict[str, bool | None]:
    """Read each security feature the config manages; ``None`` when GitHub doesn't report it."""
    state: dict[str, bool | None] = {
        "dependabot_alerts": gh.api("GET", "repos/{repo}/vulnerability-alerts", missing_ok=True) is not None,
        "dependabot_security_updates": bool(
            (gh.api("GET", "repos/{repo}/automated-security-fixes", missing_ok=True) or {}).get("enabled", False)
        ),
        "secret_scanning": _security_status(repo, "secret_scanning"),
        "push_protection": _security_status(repo, "secret_scanning_push_protection"),
    }
    if repo.public:
        reporting = gh.api("GET", "repos/{repo}/private-vulnerability-reporting", missing_ok=True) or {}
        state["private_vulnerability_reporting"] = bool(reporting.get("enabled", False))
    if config.security.codeql is not None:
        setup = gh.api("GET", "repos/{repo}/code-scanning/default-setup", missing_ok=True) or {}
        state["codeql"] = setup.get("state") == "configured"
    return state


def check_security(gh: Gh, repo: Repo, config: Config) -> list[Result]:
    """Compare the security features with the config."""
    state = _security_state(gh, repo, config)
    results = []
    for key in (
        "dependabot_alerts",
        "dependabot_security_updates",
        "secret_scanning",
        "push_protection",
        "private_vulnerability_reporting",
        "codeql",
    ):
        name = f"security.{key}"
        desired = getattr(config.security, key)
        if desired is None:
            continue
        if key not in state:
            results.append(Result(name, Status.SKIP, note="public repositories only"))
        elif state[key] is None:
            results.append(Result(name, Status.WARN, desired=desired, note="GitHub didn't report this setting"))
        else:
            results.append(compare(name, state[key], desired))
    return results


def apply_security(gh: Gh, repo: Repo, config: Config) -> None:
    """Turn the security features on or off to match the config.

    Security updates need alerts, so updates are turned off before alerts, and on after them.
    """
    wanted = config.security
    state = _security_state(gh, repo, config)

    def toggle(key: str, path: str) -> None:
        desired = getattr(wanted, key)
        if key in state and state[key] != desired:
            gh.api("PUT" if desired else "DELETE", path)

    if not wanted.dependabot_security_updates:
        toggle("dependabot_security_updates", "repos/{repo}/automated-security-fixes")
    toggle("dependabot_alerts", "repos/{repo}/vulnerability-alerts")
    if wanted.dependabot_security_updates:
        toggle("dependabot_security_updates", "repos/{repo}/automated-security-fixes")

    analysis = {}
    for key, feature in (
        ("secret_scanning", "secret_scanning"),
        ("push_protection", "secret_scanning_push_protection"),
    ):
        desired = getattr(wanted, key)
        if state[key] != desired:
            analysis[feature] = {"status": "enabled" if desired else "disabled"}
    if analysis:
        gh.api("PATCH", "repos/{repo}", {"security_and_analysis": analysis})

    toggle("private_vulnerability_reporting", "repos/{repo}/private-vulnerability-reporting")
    if "codeql" in state and state["codeql"] != wanted.codeql:
        gh.api(
            "PATCH",
            "repos/{repo}/code-scanning/default-setup",
            {"state": "configured" if wanted.codeql else "not-configured"},
        )


_COLLABORATORS_ONLY = {
    "pull_requests": 'Settings > General > Features > Pull Requests: choose "Collaborators only"',
    "issues": 'Settings > General > Features > Issues: choose "Collaborators only"',
}


def check_contributions(gh: Gh, repo: Repo, config: Config) -> list[Result]:
    """List the manual steps for limiting pull requests or issues to collaborators; GitHub has no API for them."""
    del gh, repo
    return [
        Result(f"contributions.{key}", Status.MANUAL, desired="collaborators", note=step)
        for key, step in _COLLABORATORS_ONLY.items()
        if getattr(config.contributions, key) == "collaborators"
    ]


def apply_contributions(gh: Gh, repo: Repo, config: Config) -> None:
    """Nothing to apply: :func:`check_contributions` prints the manual steps."""
    del gh, repo, config
