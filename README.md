# GitHub Repository Hardening Bootstrap

Idempotent `gh` CLI script (`configure-gh-repo.sh`) to standardize repository features, pull request merge rules, security settings, GitHub Actions token permissions, and default-branch rulesets across new or existing repositories.

## When to Run

Run this script **right after your default branch (`main`) has its initial commit**, before starting normal development:

1. **Create the repository on GitHub** — either initialize it with a `README` / `.gitignore` in the GitHub UI, **or** create it empty and push your initial commit to `main` first.
2. **Run `configure-gh-repo.sh`** to lock down `main` and apply all repository settings.
3. **Switch to a PR workflow** for all subsequent changes.

> **Why not run it on a completely empty repo?**  
> While GitHub's API allows applying these settings to an empty repository, the default ruleset (`ADMIN_BYPASS_MODE="pull_request"`) immediately blocks direct pushes to `main`—which would block your very first `git push -u origin main`. Initializing `main` first avoids that catch-22.

Because the script is idempotent, you can also run it safely on **existing repositories** at any time to standardize their settings.

## What Gets Configured

1. **Features & Pull Request Merge Strategy (`PATCH /repos/{owner}/{repo}`):**
   * Keeps **Issues** enabled and disables **Wiki**, **Projects**, and **Discussions**.
   * Enforces **Squash merging** only (defaulting squash commit titles and bodies to the PR title and description) and disables merge commits (and rebase merges by default).
   * Enables **Pull Request auto-merge** (when supported by the org/repo plan), **Always suggest updating pull request branches**, and **Automatically delete head branches** on merge.
2. **Dependabot & Secret Protection:**
   * Enables **Dependabot vulnerability alerts** and **Dependabot automated security updates**.
   * Attempts to enable **Secret Scanning** and **Push Protection** (gracefully warning if an organization plan requires a license or locks security settings centrally).
3. **GitHub Actions Least Privilege (`PUT .../actions/permissions/workflow`):**
   * Sets the default `GITHUB_TOKEN` permission to `read`-only and blocks GitHub Actions from approving pull requests.
4. **Idempotent Default-Branch Ruleset (`POST`/`PUT .../rulesets`):**
   * Targets `~DEFAULT_BRANCH` (`main` by default), blocks force pushes (`non_fast_forward`) and branch deletion, requires pull requests with resolved review threads and stale-review dismissal, and configures a bypass rule for **Repository Admins** (`pull_request` mode by default).
   * Updates an existing ruleset matching `RULESET_NAME` in place instead of creating duplicates.

## Prerequisites

* **GitHub CLI (`gh`)** and **`jq`** installed on your local machine.
* Authenticated with `gh auth login` using an account that has **Admin** permissions on the target repository (and SAML SSO authorized if targeting an organization with SSO enforced).

## Usage

Pass a full HTTPS URL, SSH URL, or `owner/repo` slug:

```bash
# Default solo/infra repo setup (0 required approvals, PR-only admin bypass)
bash configure-gh-repo.sh https://github.com/your-org/your-repo

# Team repo setup with 1 required approval and custom bypass mode
REQUIRED_APPROVALS=1 \
ADMIN_BYPASS_MODE=always \
bash configure-gh-repo.sh git@github.com:your-org/your-repo.git
```

## Configuration Reference

All options can be passed as environment variables before `bash configure-gh-repo.sh <REPO_URL_OR_SLUG>` or edited at the top of the script:

| Variable | Default | Description |
| :--- | :--- | :--- |
| `REQUIRED_APPROVALS` | `0` | Number of approving reviews required on PRs before merging (`0` for solo repos, `1+` for team repos). |
| `ALLOW_REBASE_MERGE` | `false` | Whether rebase merging is allowed alongside squash merging. |
| `RULESET_NAME` | `"Protect default branch"` | Name of the default-branch ruleset to create or update in place. |
| `ADMIN_BYPASS_MODE` | `"pull_request"` | Bypass mode for Repository Admins (`"pull_request"`, `"always"`, or `"none"`). |