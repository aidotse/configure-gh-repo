# configure-gh-repo

[![CI](https://github.com/aidotse/configure-gh-repo/actions/workflows/ci.yml/badge.svg)](https://github.com/aidotse/configure-gh-repo/actions/workflows/ci.yml)
[![Python](https://img.shields.io/badge/python-3.11%20%7C%203.12%20%7C%203.13-blue)](https://www.python.org/downloads/)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/license/mit)

Apply and check a hardened baseline of GitHub repository settings: how PRs merge, what Actions may do, security
features, a ruleset protecting the default branch, a deploy key for releases, and Pages. It works on any repository. A
settings file in the repository lists the settings you want, and `check` tells you whenever the repository drifts from
it.

It isn't published to PyPI: run it straight from this repository's `main` branch with [uv](https://docs.astral.sh/uv/),
which needs no install.

```bash
alias configure-gh-repo='uvx --from git+https://github.com/aidotse/configure-gh-repo configure-gh-repo'

configure-gh-repo check owner/repo     # compare, change nothing; exit 1 on any difference
configure-gh-repo apply owner/repo     # show the differences, confirm, change them, check again
configure-gh-repo init                 # write every setting to .github/repo-settings.toml to edit
```

Pin a release by appending its tag (`...configure-gh-repo@v0.1.0`).

Without a repository argument it uses the current directory's. Without `--config` it reads `.github/repo-settings.toml`
if there is one, and the built-in defaults otherwise.

## Requirements

- The [GitHub CLI](https://cli.github.com) (`gh`), logged in (`gh auth login`) as an **admin** of the repository. The
    tool calls the API through `gh`, so it uses the same login, including SSO-authorised tokens.
- `ssh-keygen`, only to create the release deploy key.
- [uv](https://docs.astral.sh/uv/), which fetches Python 3.11 or newer if needed.

## When to run it

**After the first push to the default branch.** The ruleset requires a pull request for every change, so applied to an
empty repository it would block that first push. If the ruleset requires CI checks, push the workflows first too, so the
checks exist when the first PR opens.

Run `apply` again whenever you change the settings file. Run `check` any time to see whether someone changed a setting
by hand.

## What it sets

The defaults, and the settings file keys that change them:

- **`[merge]`**: merge commits only (`merge_commit`, `squash`, `rebase`); delete head branches after merge; suggest
    updating PR branches. `auto_merge` is left alone unless set.
- **`[features]`**: left alone unless set: `issues`, `wiki`, `projects`, `discussions`.
- **`[actions]`**: a read-only default token (`default_token`); Actions can't approve PRs; actions must be pinned to a
    full commit SHA; every outside contributor's PR needs approval before CI runs (public repositories).
- **`[security]`**: Dependabot alerts on and its security-update PRs off; secret scanning with push protection; private
    vulnerability reporting (public repositories). `codeql = true` turns on CodeQL's default setup.
- **`[ruleset]`**: a ruleset on the default branch: no deletion or force-push, PRs required (0 approvals, conversations
    resolved, the merge methods above), the `required_checks` if any are listed, and no bypass.
- **`[release]`**: off. `deploy_key = true` creates a write-access deploy key, stores its private half as the
    `RELEASE_DEPLOY_KEY` secret of a `release` environment limited to the default branch, and lets deploy keys bypass
    the ruleset.
- **`[pages]`**: off. `enabled = true` turns on Pages with a workflow as its source, and limits the `github-pages`
    environment to the default branch.
- **`[contributions]`**: everyone may open PRs and issues. `"collaborators"` prints the manual step, since GitHub has no
    API for it.

### Keep the settings file complete

Start from `configure-gh-repo init`, which writes every setting with its default, and change what you need. For a
project whose CI job is called `core-pipeline` and that releases through a deploy key, that's:

```toml
[ruleset]
required_checks = ["core-pipeline / quality", "core-pipeline / test-matrix", "core-pipeline / docs"]

[release]
deploy_key = true

[pages]
enabled = true
```

A key left out of the file takes the tool's default, and since you run the tool's latest version, a later default can
change that setting without your file changing. So keep every key in the file. `check` and `apply` list the keys a file
leaves out. Keys that `init` writes as comments (`auto_merge`, the `[features]` toggles, `codeql`) are left alone on the
repository unless you set them, so leaving them out changes nothing.

A setting added to the tool after you wrote the file is one of those left-out keys: the report lists it, and you add it
to the file to pin it.

### Why these defaults

- **Merge commits only.** Tools like commitizen compute releases from each commit's Conventional Commit message, which a
    `commit-msg` hook checks. A squash replaces those commits with the PR title, which nothing checks. If your project
    squashes, set `squash = true` and `merge_commit = false`.
- **No bypass, except the release key.** An admin can still edit or turn off the ruleset, so it only binds people who
    aren't admins; keep admins few. `admin_bypass = "pull_request"` lets admins merge without the checks, `"always"`
    also lets them push directly.
- **A deploy key for releases**, rather than a personal access token or a `github-actions[bot]` bypass: nothing expires,
    no person's account is involved, and a repository ruleset in an organisation rejects GitHub Actions as a bypass
    actor. The `release` environment admits only the default branch, so no other branch's workflow can read the key. A
    release job uses it through `actions/checkout`'s `ssh-key` input.
- **Dependabot alerts without its PRs**, assuming Renovate or similar opens update PRs; running both opens duplicates.
    Set `dependabot_security_updates = true` if Dependabot is your update bot.
- **Required checks pinned to GitHub Actions** (`required_checks_source = "github-actions"`), so a status posted by
    anything else can't satisfy them. A job in a called workflow reports as `<calling job> / <job>`; a ruleset that
    requires the bare job name waits forever.

## Good to know

- **Idempotent.** `apply` changes only what differs; running it twice changes nothing the second time.
- **The release key isn't rotated on every run.** If both the deploy key and the secret exist, they are left alone. To
    rotate, delete the deploy key (Settings > Deploy keys) and run `apply`. If either half is missing, both are
    replaced.
- **Adopting a repository set up by hand**: the tool finds its ruleset by `ruleset.name` and its deploy key by
    `release.key_title`. Set both to the existing names, or `apply` adds a second ruleset next to the old one, and a new
    deploy key and secret in place of the old ones. Run `check` first: it lists the other rulesets it finds.
- **Classic branch protection** on the default branch is deleted once the ruleset is in place, since both would apply
    (`delete_classic_protection = false` keeps it). Other rulesets are reported, not changed: rules stack, so review
    them.
- **What GitHub refuses becomes a warning.** Organisation policies can lock settings, and some features depend on the
    plan (secret scanning on a private repository needs GitHub Secret Protection). The rest still runs. Set such
    features to `false` in the settings file if your plan lacks them, so `check` stays clean.
- **Updating an environment keeps its reviewers and wait timer.** Other environment protection rules may be reset.

## Exit codes

`0` everything matches, `1` some settings differ, `2` an error: a bad settings file, `gh` missing or logged out, not an
admin, or `apply` declined.

## Development

This project was generated from [PyMaxQ](https://github.com/aidotse/pymaxq); see
[`AGENTS.md`](https://github.com/aidotse/configure-gh-repo/blob/main/AGENTS.md) and `docs/user-guide.md` for the
tooling. In short: `uv sync`, then `uv run poe lint` and `uv run poe test`.

## Authors

[AI Sweden](https://www.ai.se)
