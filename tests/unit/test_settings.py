"""Checking and applying each group of settings against a fake ``gh``."""

from __future__ import annotations

from typing import Any

import pytest

from configure_gh_repo import environments, repo_settings, ruleset
from configure_gh_repo.config import Config, parse_config
from configure_gh_repo.gh import GhError
from configure_gh_repo.model import NotAdminError, Status, fetch_repo
from configure_gh_repo.runner import apply_all, check_all

from .conftest import PYMAXQ_LIKE, REPO, FakeGh, configured_responses, env_responses


def _diffs(results: list[Any]) -> set[str]:
    return {r.setting for r in results if r.status is Status.DIFF}


def test_a_configured_repository_matches() -> None:
    """A configured repository matches."""
    results = check_all(FakeGh(configured_responses(PYMAXQ_LIKE)), PYMAXQ_LIKE)
    assert _diffs(results) == set()
    assert {r.status for r in results} == {Status.OK}
    settings = {r.setting for r in results}
    assert {"ruleset.required_checks", "ruleset.bypass", "release.deploy_key", "pages.environment"} <= settings


def test_a_fresh_repository_differs_where_github_defaults_differ() -> None:
    """A fresh repository differs where github defaults differ."""
    responses = configured_responses(PYMAXQ_LIKE)
    responses[("GET", f"repos/{REPO}")].update(allow_squash_merge=True, allow_rebase_merge=True)
    responses[("GET", f"repos/{REPO}/actions/permissions/workflow")] = {
        "default_workflow_permissions": "write",
        "can_approve_pull_request_reviews": True,
    }
    for key in [
        k for k in responses if "rulesets" in k[1] or "keys" in k[1] or "pages" in k[1] or "environments" in k[1]
    ]:
        del responses[key]
    # Lists come back empty rather than missing.
    responses[("GET", f"repos/{REPO}/rulesets?includes_parents=false")] = []
    responses[("GET", f"repos/{REPO}/keys")] = []
    results = check_all(FakeGh(responses), PYMAXQ_LIKE)
    assert _diffs(results) == {
        "merge.squash",
        "merge.rebase",
        "actions.default_token",
        "actions.can_approve_prs",
        "ruleset",
        "release.environment",
        "release.secret",
        "release.deploy_key",
        "pages.build_type",
        "pages.environment",
    }


def test_only_admins_can_run() -> None:
    """Only admins can run."""
    responses = configured_responses(Config())
    responses[("GET", f"repos/{REPO}")]["permissions"] = {"admin": False, "push": True}
    with pytest.raises(NotAdminError, match="admin access"):
        fetch_repo(FakeGh(responses))


def test_a_section_github_refuses_becomes_a_warning() -> None:
    """A section github refuses becomes a warning."""
    responses = configured_responses(Config())
    responses[("GET", f"repos/{REPO}/actions/permissions/workflow")] = GhError("forbidden", 403)
    results = check_all(FakeGh(responses), Config())
    assert [r.note for r in results if r.setting == "actions"] == ["forbidden"]
    assert any(r.setting == "security.secret_scanning" for r in results)  # later sections still ran


def test_apply_repo_patches_only_what_differs() -> None:
    """Apply repo patches only what differs."""
    responses = configured_responses(Config())
    responses[("GET", f"repos/{REPO}")].update(allow_squash_merge=True)
    gh = FakeGh(responses)
    repo = fetch_repo(gh)
    repo_settings.apply_repo(gh, repo, parse_config({"features": {"wiki": False}}))
    assert gh.writes() == [("PATCH", f"repos/{REPO}", {"allow_squash_merge": False, "has_wiki": False})]


def test_apply_actions_keeps_the_other_permissions() -> None:
    """Apply actions keeps the other permissions."""
    responses = configured_responses(Config())
    responses[("GET", f"repos/{REPO}/actions/permissions")] = {"enabled": True, "allowed_actions": "selected"}
    responses[("GET", f"repos/{REPO}/actions/permissions/fork-pr-contributor-approval")] = {
        "approval_policy": "first_time_contributors"
    }
    gh = FakeGh(responses)
    repo_settings.apply_actions(gh, fetch_repo(gh), Config())
    assert gh.writes() == [
        (
            "PUT",
            f"repos/{REPO}/actions/permissions",
            {"enabled": True, "allowed_actions": "selected", "sha_pinning_required": True},
        ),
        (
            "PUT",
            f"repos/{REPO}/actions/permissions/fork-pr-contributor-approval",
            {"approval_policy": "all_external_contributors"},
        ),
    ]


def test_private_repositories_skip_public_only_settings() -> None:
    """Private repositories skip public only settings."""
    gh = FakeGh(configured_responses(Config(), public=False))
    results = check_all(gh, Config())
    skipped = {r.setting for r in results if r.status is Status.SKIP}
    assert skipped == {"actions.fork_pr_approval", "security.private_vulnerability_reporting"}
    assert not any("fork-pr" in call[1] or "private-vulnerability" in call[1] for call in gh.calls)


def test_apply_security_turns_updates_off_before_touching_alerts() -> None:
    """Apply security turns updates off before touching alerts."""
    responses = configured_responses(Config())
    del responses[("GET", f"repos/{REPO}/vulnerability-alerts")]
    responses[("GET", f"repos/{REPO}/automated-security-fixes")] = {"enabled": True}
    responses[("GET", f"repos/{REPO}")]["security_and_analysis"] = {}
    responses[("GET", f"repos/{REPO}/private-vulnerability-reporting")] = {"enabled": False}
    gh = FakeGh(responses)
    repo_settings.apply_security(gh, fetch_repo(gh), Config())
    assert gh.writes() == [
        ("DELETE", f"repos/{REPO}/automated-security-fixes", None),
        ("PUT", f"repos/{REPO}/vulnerability-alerts", None),
        (
            "PATCH",
            f"repos/{REPO}",
            {
                "security_and_analysis": {
                    "secret_scanning": {"status": "enabled"},
                    "secret_scanning_push_protection": {"status": "enabled"},
                }
            },
        ),
        ("PUT", f"repos/{REPO}/private-vulnerability-reporting", None),
    ]


def test_codeql_is_checked_only_when_configured() -> None:
    """Codeql is checked only when configured."""
    config = parse_config({"security": {"codeql": True}})
    responses = configured_responses(config)
    responses[("GET", f"repos/{REPO}/code-scanning/default-setup")] = {"state": "not-configured"}
    gh = FakeGh(responses)
    assert "security.codeql" in _diffs(repo_settings.check_security(gh, fetch_repo(gh), config))
    repo_settings.apply_security(gh, fetch_repo(gh), config)
    assert ("PATCH", f"repos/{REPO}/code-scanning/default-setup", {"state": "configured"}) in gh.writes()
    plain = FakeGh(configured_responses(Config()))
    repo_settings.check_security(plain, fetch_repo(plain), Config())
    assert not any("code-scanning" in call[1] for call in plain.calls)


def test_collaborators_only_is_a_manual_step() -> None:
    """Collaborators only is a manual step."""
    config = parse_config({"contributions": {"pull_requests": "collaborators"}})
    results = repo_settings.check_contributions(FakeGh(), None, config)  # type: ignore[arg-type]
    assert [(r.setting, r.status) for r in results] == [("contributions.pull_requests", Status.MANUAL)]
    assert "Collaborators only" in results[0].note


# --- ruleset ------------------------------------------------------------------------------------------------------


def test_ruleset_payload_for_a_pymaxq_project() -> None:
    """Ruleset payload for a pymaxq project."""
    payload = ruleset.ruleset_payload(PYMAXQ_LIKE)
    assert payload["conditions"]["ref_name"]["include"] == ["~DEFAULT_BRANCH"]
    assert payload["bypass_actors"] == [{"actor_id": None, "actor_type": "DeployKey", "bypass_mode": "always"}]
    rules = {rule["type"]: rule.get("parameters") for rule in payload["rules"]}
    assert set(rules) == {"deletion", "non_fast_forward", "pull_request", "required_status_checks"}
    assert rules["pull_request"]["allowed_merge_methods"] == ["merge"]
    assert rules["pull_request"]["required_review_thread_resolution"] is True
    checks = rules["required_status_checks"]
    assert checks["strict_required_status_checks_policy"] is True
    assert checks["required_status_checks"][0] == {"context": "core-pipeline / quality", "integration_id": 15368}


def test_ruleset_without_checks_or_bypass() -> None:
    """Ruleset without checks or bypass."""
    config = parse_config({"ruleset": {"admin_bypass": "pull_request"}, "merge": {"squash": True}})
    payload = ruleset.ruleset_payload(config)
    assert "required_status_checks" not in {rule["type"] for rule in payload["rules"]}
    assert payload["bypass_actors"] == [{"actor_id": 5, "actor_type": "RepositoryRole", "bypass_mode": "pull_request"}]
    pull_request = next(rule for rule in payload["rules"] if rule["type"] == "pull_request")
    assert pull_request["parameters"]["allowed_merge_methods"] == ["merge", "squash"]


def test_checks_from_any_source_carry_no_integration() -> None:
    """Checks from any source carry no integration."""
    config = parse_config({"ruleset": {"required_checks": ["ci"], "required_checks_source": "any"}})
    rule = next(r for r in ruleset.ruleset_payload(config)["rules"] if r["type"] == "required_status_checks")
    assert rule["parameters"]["required_status_checks"] == [{"context": "ci"}]


def test_compare_ruleset_reports_extra_rules_and_changed_checks() -> None:
    """Compare ruleset reports extra rules and changed checks."""
    desired = ruleset.ruleset_payload(PYMAXQ_LIKE)
    actual = ruleset.ruleset_payload(parse_config({"ruleset": {"required_checks": ["quality"]}}))
    actual["rules"].append({"type": "required_signatures"})
    diffs = _diffs(ruleset.compare_ruleset(actual, desired))
    assert diffs == {"ruleset.required_checks", "ruleset.required_signatures", "ruleset.bypass"}


def test_apply_ruleset_creates_it_and_then_drops_classic_protection() -> None:
    """Apply ruleset creates it and then drops classic protection."""
    responses = configured_responses(Config())
    responses[("GET", f"repos/{REPO}/rulesets?includes_parents=false")] = []
    responses[("GET", f"repos/{REPO}/branches/main/protection")] = {"url": "..."}
    gh = FakeGh(responses)
    repo = fetch_repo(gh)
    assert _diffs(ruleset.check_ruleset(gh, repo, Config())) == {"ruleset", "ruleset.classic_protection"}
    ruleset.apply_ruleset(gh, repo, Config())
    assert [call[:2] for call in gh.writes()] == [
        ("POST", f"repos/{REPO}/rulesets"),
        ("DELETE", f"repos/{REPO}/branches/main/protection"),
    ]


def test_apply_ruleset_updates_a_differing_ruleset_in_place() -> None:
    """Apply ruleset updates a differing ruleset in place."""
    responses = configured_responses(Config())
    gh = FakeGh(responses)
    ruleset.apply_ruleset(gh, fetch_repo(gh), Config())
    assert gh.writes() == []  # already matches
    ruleset.apply_ruleset(gh, fetch_repo(gh), PYMAXQ_LIKE)
    assert [call[:2] for call in gh.writes()] == [("PUT", f"repos/{REPO}/rulesets/7")]


def test_other_rulesets_are_flagged() -> None:
    """Other rulesets are flagged."""
    responses = configured_responses(Config())
    responses[("GET", f"repos/{REPO}/rulesets?includes_parents=false")].append(
        {"id": 8, "name": "Legacy", "target": "branch"}
    )
    gh = FakeGh(responses)
    results = ruleset.check_ruleset(gh, fetch_repo(gh), Config())
    assert [r.actual for r in results if r.setting == "ruleset.others"] == [["Legacy"]]


# --- release key and environments -------------------------------------------------------------------------------


@pytest.mark.usefixtures("no_keygen")
def test_apply_release_creates_the_key_and_secret_when_missing() -> None:
    """Apply release creates the key and secret when missing."""
    responses = configured_responses(PYMAXQ_LIKE)
    responses[("GET", f"repos/{REPO}/environments/release/secrets")] = {"secrets": []}
    gh = FakeGh(responses)
    environments.apply_release(gh, fetch_repo(gh), PYMAXQ_LIKE)
    assert gh.writes() == [
        ("DELETE", f"repos/{REPO}/keys/3", None),  # its private half is gone, so the old key is useless
        (
            "POST",
            f"repos/{REPO}/keys",
            {
                "title": "release (configure-gh-repo)",
                "key": "ssh-ed25519 AAAA release (configure-gh-repo)",
                "read_only": False,
            },
        ),
    ]
    assert gh.secrets == {("release", "RELEASE_DEPLOY_KEY"): "PRIVATE KEY"}


@pytest.mark.usefixtures("no_keygen")
def test_apply_release_leaves_an_existing_pair_alone() -> None:
    """Apply release leaves an existing pair alone."""
    gh = FakeGh(configured_responses(PYMAXQ_LIKE))
    environments.apply_release(gh, fetch_repo(gh), PYMAXQ_LIKE)
    assert gh.writes() == []
    assert gh.secrets == {}


def test_limiting_an_environment_keeps_its_reviewers() -> None:
    """Limiting an environment keeps its reviewers."""
    responses = configured_responses(PYMAXQ_LIKE)
    base = f"repos/{REPO}/environments/release"
    responses[("GET", base)] = {
        "deployment_branch_policy": None,
        "protection_rules": [
            {
                "type": "required_reviewers",
                "prevent_self_review": True,
                "reviewers": [{"type": "User", "reviewer": {"id": 42}}],
            },
            {"type": "wait_timer", "wait_timer": 5},
        ],
    }
    responses[("GET", f"{base}/deployment-branch-policies")] = {
        "branch_policies": [{"id": 9, "name": "dev/*", "type": "branch"}]
    }
    gh = FakeGh(responses)
    repo = fetch_repo(gh)
    assert [
        r.actual for r in environments.check_release(gh, repo, PYMAXQ_LIKE) if r.setting == "release.environment"
    ] == ["any branch"]
    environments.apply_release(gh, repo, PYMAXQ_LIKE)
    assert gh.writes()[:3] == [
        (
            "PUT",
            base,
            {
                "prevent_self_review": True,
                "reviewers": [{"type": "User", "id": 42}],
                "wait_timer": 5,
                "deployment_branch_policy": {"protected_branches": False, "custom_branch_policies": True},
            },
        ),
        ("DELETE", f"{base}/deployment-branch-policies/9", None),
        ("POST", f"{base}/deployment-branch-policies", {"name": "main", "type": "branch"}),
    ]


def test_apply_pages_creates_the_site() -> None:
    """Apply pages creates the site."""
    responses = configured_responses(PYMAXQ_LIKE)
    del responses[("GET", f"repos/{REPO}/pages")]
    gh = FakeGh(responses)
    environments.apply_pages(gh, fetch_repo(gh), PYMAXQ_LIKE)
    assert gh.writes() == [("POST", f"repos/{REPO}/pages", {"build_type": "workflow"})]


def test_apply_pages_switches_a_branch_source_to_workflow() -> None:
    """Apply pages switches a branch source to workflow."""
    responses = configured_responses(PYMAXQ_LIKE)
    responses[("GET", f"repos/{REPO}/pages")] = {"build_type": "legacy"}
    gh = FakeGh(responses)
    environments.apply_pages(gh, fetch_repo(gh), PYMAXQ_LIKE)
    assert gh.writes() == [("PUT", f"repos/{REPO}/pages", {"build_type": "workflow"})]


def test_environment_tag_policies_are_described() -> None:
    """Environment tag policies are described."""
    responses = env_responses("release")
    responses[("GET", f"repos/{REPO}/environments/release/deployment-branch-policies")] = {
        "branch_policies": [{"id": 1, "name": "main", "type": "branch"}, {"id": 2, "name": "v*", "type": "tag"}]
    }
    assert environments._branch_policy(FakeGh(responses), "release") == "branches: main, tag v*"


# --- the whole run ------------------------------------------------------------------------------------------------


def test_apply_all_only_touches_sections_that_differ() -> None:
    """Apply all only touches sections that differ."""
    responses = configured_responses(PYMAXQ_LIKE)
    responses[("GET", f"repos/{REPO}")].update(allow_squash_merge=True)
    gh = FakeGh(responses)
    log: list[str] = []
    apply_all(gh, PYMAXQ_LIKE, log.append)
    assert log == ["updated merge and features"]
    assert [call[0] for call in gh.writes()] == ["PATCH"]


def test_apply_all_logs_a_refused_section_and_carries_on() -> None:
    """Apply all logs a refused section and carries on."""
    responses = configured_responses(PYMAXQ_LIKE)
    responses[("GET", f"repos/{REPO}")].update(allow_squash_merge=True)
    responses[("GET", f"repos/{REPO}/pages")] = {"build_type": "legacy"}
    responses[("PATCH", f"repos/{REPO}")] = GhError("locked by organisation policy", 409)
    gh = FakeGh(responses)
    log: list[str] = []
    apply_all(gh, PYMAXQ_LIKE, log.append)
    assert log == ["could not update merge and features: locked by organisation policy", "updated pages"]
