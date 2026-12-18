"""Shared test helpers: a fake ``gh`` that answers from a table of responses and records every call."""

from __future__ import annotations

from typing import Any

import pytest

from configure_gh_repo.config import Config, parse_config
from configure_gh_repo.gh import Gh, GhError
from configure_gh_repo.ruleset import ruleset_payload

REPO = "acme/widget"


class FakeGh(Gh):
    """Answers ``api`` calls from ``responses``; an unknown GET is a 404, any other unknown call returns ``{}``."""

    def __init__(self, responses: dict[tuple[str, str], Any] | None = None) -> None:
        """Start with ``responses`` and no calls."""
        super().__init__(REPO)
        self.responses = dict(responses or {})
        self.calls: list[tuple[str, str, Any]] = []
        self.secrets: dict[tuple[str, str], str] = {}

    def api(self, method: str, path: str, body: dict[str, Any] | None = None, *, missing_ok: bool = False) -> Any:  # noqa: ANN401 -- returns JSON, like the real one
        """Answer from the table, recording the call."""
        endpoint = path.format(repo=self.repo)
        self.calls.append((method, endpoint, body))
        if (method, endpoint) in self.responses:
            value = self.responses[(method, endpoint)]
            if isinstance(value, GhError):
                raise value
            return value
        if method == "GET":
            if missing_ok:
                return None
            raise GhError(f"GET {endpoint}: Not Found (HTTP 404)", 404)
        return {}

    def set_secret(self, name: str, value: str, *, environment: str) -> None:
        """Record the secret instead of storing it."""
        self.secrets[(environment, name)] = value

    def writes(self) -> list[tuple[str, str, Any]]:
        """Every call that isn't a GET."""
        return [call for call in self.calls if call[0] != "GET"]


# The settings PyMaxQ-generated projects ship.
PYMAXQ_LIKE = parse_config(
    {
        "ruleset": {
            "required_checks": ["core-pipeline / quality", "core-pipeline / test-matrix", "core-pipeline / docs"]
        },
        "release": {"deploy_key": True},
        "pages": {"enabled": True},
    }
)


def env_responses(name: str, branch: str = "main") -> dict[tuple[str, str], Any]:
    """An environment that only ``branch`` can deploy to."""
    base = f"repos/{REPO}/environments/{name}"
    return {
        ("GET", base): {
            "name": name,
            "deployment_branch_policy": {"protected_branches": False, "custom_branch_policies": True},
        },
        ("GET", f"{base}/deployment-branch-policies"): {
            "branch_policies": [{"id": 1, "name": branch, "type": "branch"}]
        },
    }


def configured_responses(config: Config, *, public: bool = True) -> dict[tuple[str, str], Any]:
    """GET responses for a repository that already matches ``config``."""
    repo_data = {
        "full_name": REPO,
        "default_branch": "main",
        "visibility": "public" if public else "private",
        "permissions": {"admin": True},
        "allow_merge_commit": config.merge.merge_commit,
        "allow_squash_merge": config.merge.squash,
        "allow_rebase_merge": config.merge.rebase,
        "delete_branch_on_merge": config.merge.delete_branch_on_merge,
        "allow_update_branch": config.merge.update_branch,
        "allow_auto_merge": False,
        "has_issues": True,
        "security_and_analysis": {
            "secret_scanning": {"status": "enabled" if config.security.secret_scanning else "disabled"},
            "secret_scanning_push_protection": {"status": "enabled" if config.security.push_protection else "disabled"},
        },
    }
    payload = ruleset_payload(config)
    # GitHub adds parameters the config doesn't manage, and returns more fields than it was sent.
    for rule in payload["rules"]:
        if rule["type"] == "pull_request":
            rule["parameters"] = {**rule["parameters"], "automatic_copilot_code_review_enabled": False}
    ruleset = {"id": 7, "source_type": "Repository", **payload}
    responses: dict[tuple[str, str], Any] = {
        ("GET", f"repos/{REPO}"): repo_data,
        ("GET", f"repos/{REPO}/actions/permissions/workflow"): {
            "default_workflow_permissions": config.actions.default_token,
            "can_approve_pull_request_reviews": config.actions.can_approve_prs,
        },
        ("GET", f"repos/{REPO}/actions/permissions"): {
            "enabled": True,
            "allowed_actions": "all",
            "sha_pinning_required": config.actions.sha_pinning_required,
        },
        ("GET", f"repos/{REPO}/actions/permissions/fork-pr-contributor-approval"): {
            "approval_policy": config.actions.fork_pr_approval
        },
        ("GET", f"repos/{REPO}/automated-security-fixes"): {"enabled": config.security.dependabot_security_updates},
        ("GET", f"repos/{REPO}/private-vulnerability-reporting"): {
            "enabled": config.security.private_vulnerability_reporting
        },
        ("GET", f"repos/{REPO}/rulesets?includes_parents=false"): [
            {"id": 7, "name": config.ruleset.name, "target": "branch"}
        ],
        ("GET", f"repos/{REPO}/rulesets/7"): ruleset,
        ("GET", f"repos/{REPO}/keys"): [{"id": 3, "title": config.release.key_title, "read_only": False}],
        ("GET", f"repos/{REPO}/environments/{config.release.environment}/secrets"): {
            "secrets": [{"name": config.release.secret}]
        },
        ("GET", f"repos/{REPO}/pages"): {"build_type": "workflow"},
    }
    if config.security.dependabot_alerts:
        responses[("GET", f"repos/{REPO}/vulnerability-alerts")] = {}
    responses.update(env_responses(config.release.environment))
    responses.update(env_responses("github-pages"))
    return responses


@pytest.fixture
def no_keygen(monkeypatch: pytest.MonkeyPatch) -> None:
    """Replace ssh-keygen with a fixed key pair."""
    monkeypatch.setattr(
        "configure_gh_repo.environments.generate_keypair",
        lambda comment: ("PRIVATE KEY", f"ssh-ed25519 AAAA {comment}"),
    )
