"""The ruleset protecting the default branch, and moving off classic branch protection."""

from __future__ import annotations

from typing import Any

from configure_gh_repo.config import Config
from configure_gh_repo.gh import Gh
from configure_gh_repo.model import Repo, Result, Status, compare

# The GitHub Actions app: a required check pinned to it can't be satisfied by a status from anywhere else.
GITHUB_ACTIONS_APP_ID = 15368

# The repository role ``admin``, as a ruleset bypass actor.
ADMIN_ROLE_ID = 5


def ruleset_payload(config: Config) -> dict[str, Any]:
    """Build the ruleset the config describes, as the rulesets API expects it.

    Args:
        config: The settings.

    Returns:
        The request body for creating or updating the ruleset.
    """
    wanted = config.ruleset
    methods = [
        m
        for m, on in (
            ("merge", config.merge.merge_commit),
            ("squash", config.merge.squash),
            ("rebase", config.merge.rebase),
        )
        if on
    ]
    rules: list[dict[str, Any]] = [
        {"type": "deletion"},
        {"type": "non_fast_forward"},
        {
            "type": "pull_request",
            "parameters": {
                "required_approving_review_count": wanted.required_approvals,
                "dismiss_stale_reviews_on_push": wanted.dismiss_stale_reviews,
                "require_code_owner_review": wanted.require_code_owner_review,
                "require_last_push_approval": False,
                "required_review_thread_resolution": wanted.require_thread_resolution,
                "allowed_merge_methods": methods,
            },
        },
    ]
    if wanted.required_checks:
        source = {"integration_id": GITHUB_ACTIONS_APP_ID} if wanted.required_checks_source == "github-actions" else {}
        rules.append(
            {
                "type": "required_status_checks",
                "parameters": {
                    "strict_required_status_checks_policy": wanted.strict_checks,
                    "do_not_enforce_on_create": False,
                    "required_status_checks": [{"context": check, **source} for check in wanted.required_checks],
                },
            }
        )
    bypass: list[dict[str, Any]] = []
    if config.release.deploy_key:
        bypass.append({"actor_id": None, "actor_type": "DeployKey", "bypass_mode": "always"})
    if wanted.admin_bypass != "none":
        bypass.append({"actor_id": ADMIN_ROLE_ID, "actor_type": "RepositoryRole", "bypass_mode": wanted.admin_bypass})
    return {
        "name": wanted.name,
        "target": "branch",
        "enforcement": "active",
        "bypass_actors": bypass,
        "conditions": {"ref_name": {"include": ["~DEFAULT_BRANCH"], "exclude": []}},
        "rules": rules,
    }


def _bypass_set(actors: list[dict[str, Any]]) -> list[str]:
    return sorted(f"{a.get('actor_type')}:{a.get('actor_id')}:{a.get('bypass_mode')}" for a in actors)


def _checks_set(checks: list[dict[str, Any]]) -> list[str]:
    return sorted(f"{c.get('context')}@{c.get('integration_id', 'any')}" for c in checks)


def _normalise(value: object) -> object:
    return sorted(value) if isinstance(value, list) else value


def compare_ruleset(actual: dict[str, Any], desired: dict[str, Any]) -> list[Result]:
    """Compare an existing ruleset with the desired one, setting by setting.

    Parameters GitHub adds that the config doesn't manage are ignored; rules the config doesn't ask for are reported,
    since applying the config removes them.

    Args:
        actual: The ruleset, as ``GET /repos/{owner}/{repo}/rulesets/{id}`` returns it.
        desired: The ruleset built by :func:`ruleset_payload`.

    Returns:
        One result per setting.
    """
    include = actual.get("conditions", {}).get("ref_name", {}).get("include", [])
    results = [
        compare("ruleset.enforcement", actual.get("enforcement"), desired["enforcement"]),
        compare("ruleset.target", include, desired["conditions"]["ref_name"]["include"]),
    ]
    actual_rules = {rule["type"]: rule.get("parameters", {}) for rule in actual.get("rules", [])}
    for rule in desired["rules"]:
        kind = rule["type"]
        if kind not in actual_rules:
            results.append(Result(f"ruleset.{kind}", Status.DIFF, "off", "on"))
            continue
        params = rule.get("parameters")
        if not params:
            results.append(Result(f"ruleset.{kind}", Status.OK, "on", "on"))
            continue
        for key, value in params.items():
            got = actual_rules[kind].get(key)
            if key == "required_status_checks":
                results.append(compare("ruleset.required_checks", _checks_set(got or []), _checks_set(value)))
            elif key == "do_not_enforce_on_create" and got is None:
                continue
            else:
                results.append(compare(f"ruleset.{kind}.{key}", _normalise(got), _normalise(value)))
    desired_kinds = {rule["type"] for rule in desired["rules"]}
    results += [
        Result(f"ruleset.{kind}", Status.DIFF, "on", "off") for kind in actual_rules if kind not in desired_kinds
    ]
    results.append(
        compare("ruleset.bypass", _bypass_set(actual.get("bypass_actors", [])), _bypass_set(desired["bypass_actors"]))
    )
    return results


def _find_ruleset(gh: Gh, name: str) -> tuple[dict[str, Any] | None, list[str]]:
    """Return the repository's ruleset called ``name``, in full, and the names of its other branch rulesets."""
    listed = gh.api("GET", "repos/{repo}/rulesets?includes_parents=false") or []
    match = None
    others = []
    for item in listed:
        if item.get("target", "branch") != "branch":
            continue
        if item.get("name") == name and match is None:
            match = gh.api("GET", f"repos/{{repo}}/rulesets/{item['id']}")
        else:
            others.append(str(item.get("name")))
    return match, others


def _classic_protection(gh: Gh, repo: Repo) -> bool:
    return gh.api("GET", f"repos/{{repo}}/branches/{repo.default_branch}/protection", missing_ok=True) is not None


def check_ruleset(gh: Gh, repo: Repo, config: Config) -> list[Result]:
    """Compare the default branch's ruleset, and any classic protection, with the config."""
    if not config.ruleset.enabled:
        return []
    desired = ruleset_payload(config)
    actual, others = _find_ruleset(gh, config.ruleset.name)
    if actual is None:
        results = [Result("ruleset", Status.DIFF, "missing", f"ruleset {config.ruleset.name!r}")]
    else:
        results = compare_ruleset(actual, desired)
    if others:
        results.append(
            Result(
                "ruleset.others",
                Status.WARN,
                actual=others,
                note="other branch rulesets apply too (rules stack); review them in Settings > Rules",
            )
        )
    if config.ruleset.delete_classic_protection:
        classic = _classic_protection(gh, repo)
        results.append(compare("ruleset.classic_protection", "present" if classic else "none", "none"))
    return results


def apply_ruleset(gh: Gh, repo: Repo, config: Config) -> None:
    """Create or update the ruleset, then delete classic protection on the default branch, which it replaces."""
    if not config.ruleset.enabled:
        return
    desired = ruleset_payload(config)
    actual, _ = _find_ruleset(gh, config.ruleset.name)
    if actual is None:
        gh.api("POST", "repos/{repo}/rulesets", desired)
    elif any(r.status is Status.DIFF for r in compare_ruleset(actual, desired)):
        gh.api("PUT", f"repos/{{repo}}/rulesets/{actual['id']}", desired)
    if config.ruleset.delete_classic_protection and _classic_protection(gh, repo):
        gh.api("DELETE", f"repos/{{repo}}/branches/{repo.default_branch}/protection")
