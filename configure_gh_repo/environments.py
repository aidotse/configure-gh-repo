"""The release deploy key and its environment, and GitHub Pages with its environment.

Both environments are limited to the default branch, so a workflow run for any other branch can't read the release
key or deploy the site.
"""

from __future__ import annotations

import subprocess  # noqa: S404 -- ssh-keygen generates the deploy key
import tempfile
from pathlib import Path
from typing import Any
from urllib.parse import quote

from configure_gh_repo.config import Config
from configure_gh_repo.gh import Gh, GhError
from configure_gh_repo.model import Repo, Result, compare

PAGES_ENVIRONMENT = "github-pages"


def _env_path(name: str) -> str:
    return f"repos/{{repo}}/environments/{quote(name, safe='')}"


def _branch_policy(gh: Gh, name: str) -> str | None:
    """Describe which branches may deploy to an environment, or ``None`` if it doesn't exist."""
    env = gh.api("GET", _env_path(name), missing_ok=True)
    if env is None:
        return None
    policy = env.get("deployment_branch_policy") or {}
    if policy.get("custom_branch_policies"):
        listed = gh.api("GET", f"{_env_path(name)}/deployment-branch-policies").get("branch_policies", [])
        branches = sorted(p["name"] if p.get("type", "branch") == "branch" else f"tag {p['name']}" for p in listed)
        return "branches: " + ", ".join(branches)
    if policy.get("protected_branches"):
        return "protected branches"
    return "any branch"


def _check_environment(gh: Gh, repo: Repo, name: str, setting: str) -> Result:
    actual = _branch_policy(gh, name)
    return compare(setting, actual or "missing", f"branches: {repo.default_branch}")


def _keep_protection_rules(env: dict[str, Any] | None) -> dict[str, Any]:
    """Carry an environment's reviewers and wait timer over, which updating the environment would otherwise drop."""
    body: dict[str, Any] = {}
    for rule in (env or {}).get("protection_rules", []):
        if rule.get("type") == "wait_timer":
            body["wait_timer"] = rule.get("wait_timer", 0)
        elif rule.get("type") == "required_reviewers":
            body["prevent_self_review"] = rule.get("prevent_self_review", False)
            body["reviewers"] = [{"type": r["type"], "id": r["reviewer"]["id"]} for r in rule.get("reviewers", [])]
    return body


def _limit_environment(gh: Gh, repo: Repo, name: str) -> None:
    """Create the environment if needed, and let only the default branch deploy to it."""
    if _branch_policy(gh, name) == f"branches: {repo.default_branch}":
        return
    env = gh.api("GET", _env_path(name), missing_ok=True)
    body = _keep_protection_rules(env)
    body["deployment_branch_policy"] = {"protected_branches": False, "custom_branch_policies": True}
    gh.api("PUT", _env_path(name), body)
    listed = gh.api("GET", f"{_env_path(name)}/deployment-branch-policies").get("branch_policies", [])
    found = False
    for policy in listed:
        if policy["name"] == repo.default_branch and policy.get("type", "branch") == "branch":
            found = True
        else:
            gh.api("DELETE", f"{_env_path(name)}/deployment-branch-policies/{policy['id']}")
    if not found:
        gh.api("POST", f"{_env_path(name)}/deployment-branch-policies", {"name": repo.default_branch, "type": "branch"})


def generate_keypair(comment: str) -> tuple[str, str]:
    """Generate an ed25519 key pair in a temporary directory, which is deleted afterwards.

    Args:
        comment: The public key's comment.

    Returns:
        The private key and the public key, as text.

    Raises:
        GhError: If ``ssh-keygen`` fails.
    """
    with tempfile.TemporaryDirectory() as tmp:
        key = Path(tmp) / "key"
        proc = subprocess.run(  # noqa: S603
            ["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-C", comment, "-f", str(key)],  # noqa: S607
            capture_output=True,
            text=True,
            check=False,
        )
        if proc.returncode != 0:
            raise GhError(f"ssh-keygen failed: {proc.stderr.strip()}")
        return key.read_text(encoding="utf-8"), key.with_suffix(".pub").read_text(encoding="utf-8").strip()


def _release_state(gh: Gh, config: Config) -> tuple[bool, list[dict[str, Any]]]:
    """Return whether the environment holds the secret, and the deploy keys with the configured title."""
    wanted = config.release
    secrets = gh.api("GET", f"{_env_path(wanted.environment)}/secrets", missing_ok=True) or {}
    has_secret = any(s.get("name") == wanted.secret for s in secrets.get("secrets", []))
    keys = [k for k in gh.api("GET", "repos/{repo}/keys") or [] if k.get("title") == wanted.key_title]
    return has_secret, keys


def check_release(gh: Gh, repo: Repo, config: Config) -> list[Result]:
    """Check the release environment, its secret and the matching deploy key."""
    wanted = config.release
    if not wanted.deploy_key:
        return []
    has_secret, keys = _release_state(gh, config)
    key_state = "missing" if not keys else ("write" if any(not k.get("read_only", True) for k in keys) else "read-only")
    return [
        _check_environment(gh, repo, wanted.environment, "release.environment"),
        compare("release.secret", wanted.secret if has_secret else "missing", wanted.secret),
        compare("release.deploy_key", key_state, "write"),
    ]


def apply_release(gh: Gh, repo: Repo, config: Config) -> None:
    """Limit the release environment to the default branch, and create the deploy key and secret if either is missing.

    A key without its secret, or a secret without its key, is useless, so both are replaced together. An existing pair
    is left alone; to rotate it, delete the deploy key and run again.
    """
    wanted = config.release
    if not wanted.deploy_key:
        return
    _limit_environment(gh, repo, wanted.environment)
    has_secret, keys = _release_state(gh, config)
    if has_secret and len(keys) == 1 and not keys[0].get("read_only", True):
        return
    for key in keys:
        gh.api("DELETE", f"repos/{{repo}}/keys/{key['id']}")
    private, public = generate_keypair(wanted.key_title)
    gh.api("POST", "repos/{repo}/keys", {"title": wanted.key_title, "key": public, "read_only": False})
    gh.set_secret(wanted.secret, private, environment=wanted.environment)


def check_pages(gh: Gh, repo: Repo, config: Config) -> list[Result]:
    """Check that Pages deploys from a workflow, and that only the default branch can deploy."""
    if not config.pages.enabled:
        return []
    site = gh.api("GET", "repos/{repo}/pages", missing_ok=True)
    return [
        compare("pages.build_type", site.get("build_type") if site else "disabled", "workflow"),
        _check_environment(gh, repo, PAGES_ENVIRONMENT, "pages.environment"),
    ]


def apply_pages(gh: Gh, repo: Repo, config: Config) -> None:
    """Turn Pages on with a workflow as its source, and limit its environment to the default branch."""
    if not config.pages.enabled:
        return
    site = gh.api("GET", "repos/{repo}/pages", missing_ok=True)
    if site is None:
        gh.api("POST", "repos/{repo}/pages", {"build_type": "workflow"})
    elif site.get("build_type") != "workflow":
        gh.api("PUT", "repos/{repo}/pages", {"build_type": "workflow"})
    _limit_environment(gh, repo, PAGES_ENVIRONMENT)
