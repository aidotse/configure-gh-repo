# User Guide

Welcome! This guide walks through the core design principles behind this repo. It is inspired by best practices in the
software engineering community, and is intended to be general enough by making minimal assumptions on *what* you will be
coding, focusing rather on *how* to make this process efficient. Of course there are many tools out there that go
further than what is used here; this repo gathers in essence the key ones, aiming to be as much as infrastructure
agnostic as possible.

The purpose of this repo is to help you design and manage better code faster and better, not to hinder you in the
software engineering process. Keep in mind that the tools here, like anything else, have learning curves and may seem
like hindrances at first, but will undoubtedly show their value once you get an idea of what is going on and why.

## Who is this for?

This guide and repo is meant for anyone that values code quality in their work. If you have a reason to start a new
Python project and want to do this in a principled way, this is a good starting point. This guide is written at a fairly
high level, but with an implicit assumption that you have some basic coding experience already, i.e. know how to use
`git` and have an otherwise high level understanding of how Python projects are structured and work.

## Toolset summary

This is an executive summary of the collection of tools / concepts used in this repository:

- Build system: [pyproject.toml](https://packaging.python.org/en/latest/guides/writing-pyproject-toml/)
- Dependency manager: [uv](https://docs.astral.sh/uv/)
- Action runner: [poethepoet](https://github.com/nat-n/poethepoet) — run `uv run poe` to list tasks
- Linting & formatting: [ruff](https://docs.astral.sh/ruff/) (replaces black, isort, and pyupgrade)
- Static type checking: [mypy](https://mypy-lang.org/)
- Unit testing and coverage: [pytest](https://docs.pytest.org/) and
    [coverage](https://coverage.readthedocs.io/en/latest/index.html)
- Multi-version testing: [nox](https://nox.thea.codes/) across Python 3.11–3.13
- Dependency hygiene: [deptry](https://github.com/fpgmaas/deptry) (unused / missing / misplaced deps)
- Security: secret scanning with [gitleaks](https://github.com/gitleaks/gitleaks), `uv audit` for dependency
    vulnerabilities, and [zizmor](https://docs.zizmor.sh/) for GitHub Actions (see
    [Security](https://aidotse.github.io/pymaxq/security/))
- Dependency updates: [Renovate](https://docs.renovatebot.com/) (`renovate.json`)
- Documentation: [Zensical](https://zensical.org) with API docs via [mkdocstrings](https://mkdocstrings.github.io/);
    re-brand by replacing `docs/assets/logo.svg` (logo + favicon) and the colour/font tokens in
    `docs/stylesheets/site.css`
- Gated commits: [pre-commit](https://pre-commit.com/)
- Versioning: [Conventional Commits](https://www.conventionalcommits.org/) driven by
    [commitizen](https://commitizen-tools.github.io/commitizen/), applied to
    [git tags](https://git-scm.com/book/en/v2/Git-Basics-Tagging) (read at build time by hatch-vcs)
- Source code parametrization: [hydra](https://hydra.cc/)

Depending on how you generated the project, CI/CD runs via [GitHub Actions](https://docs.github.com/actions) and/or in
the [GitLab ecosystem](https://docs.gitlab.com/ee/ci/). Documentation is hosted with
[GitHub Pages](https://docs.github.com/pages) and/or [GitLab Pages](https://docs.gitlab.com/ee/user/project/pages/)
accordingly.

## Setup / installation

### 1. Install `uv`

If you don't have `uv` installed locally, install it via curl (macOS/Linux):

```bash
curl -LsSf https://astral.sh/uv/install.sh | sh
```

*(For Windows or other methods, see the [official uv docs](https://docs.astral.sh/uv/getting-started/installation/)).*

### 2. Sync the environment

```bash
uv sync
```

This creates the `.venv` and installs the project (editable) plus the `dev` group. To reset, delete `.venv` and run
`uv sync` again.

### 3. Test your installation

Run the default unit tests with `uv run poe test`, or the example Hydra script with `uv run scripts/example.py`. See all
available tasks with `uv run poe`.

### 4. Install the git hooks

```bash
uv run pre-commit install
```

This installs both the `pre-commit` hooks (see the full list in the pre-commit config) and the `commit-msg` hook that
validates your commit messages (see below).

> **First commit tip.** Run `uv run poe lint` once *before* your initial commit. Auto-fixing hooks (mdformat,
> `end-of-file-fixer`, `trailing-whitespace`, `ruff-format`) normalise the freshly rendered files on their first run and
> report `Failed - files were modified` — that is expected, not an error; just `git add -A` and continue. `poe lint`
> skips the `no-commit-to-branch` guard, so it works even before you branch off `main`. Install the hooks *after* that
> first commit: with them installed, `no-commit-to-branch` would block committing on `main`. From then on, do your work
> on a branch (`git checkout -b feat/initial-setup`) and open a PR — that guard exists to enforce exactly that flow.

### 5. Publishing (optional)

Out of the box, a merge to your default branch carrying a release-worthy commit (`feat:` / `fix:`) will version, tag,
update the changelog, cut a release, and **deploy your docs site** — but it will **not** publish your package or a
Docker image. Those two are **opt-in**, configured per repository so that a project which isn't ready to publish never
sees a red pipeline. You turn them on by adding repository/CI variables (no code changes); leave a variable unset and
its job is simply skipped (a clean, green pipeline).

| What             | Enable it with               | Destination                               | Credentials                     |
| ---------------- | ---------------------------- | ----------------------------------------- | ------------------------------- |
| **Docs site**    | *(on by default)*            | GitHub Pages / GitLab Pages               | GitLab: none. GitHub: see below |
| **Package**      | variable `PUBLISH_TARGET`    | PyPI, a private index, or GitLab registry | see below                       |
| **Docker image** | variable `BUILD_DOCKER=true` | ghcr.io / GitLab container registry       | none (uses the CI token)        |

`PUBLISH_TARGET` values:

- **GitHub** — `pypi-oidc` publishes to PyPI via OIDC Trusted Publishing (no secrets); `private-index` publishes to a
    custom index (also set `PRIVATE_INDEX_URL` + secrets `PRIVATE_INDEX_USERNAME` / `PRIVATE_INDEX_PASSWORD`). Unset →
    package publishing is skipped.
- **GitLab** — set it to any value (e.g. `gitlab-registry`) to publish to the project's built-in PyPI registry via
    `CI_JOB_TOKEN` (no extra credentials). Unset → skipped.

The exact per-platform UI steps and credentials are in [Repository settings](#repository-settings) below.

## Conventional commits & versioning

Versioning is **automatic** and driven by your commit messages, so there are no manual version bumps. Write commits in
the [Conventional Commits](https://www.conventionalcommits.org/) format:

- `fix: ...` → patch release (e.g. `0.1.0` → `0.1.1`)
- `feat: ...` → minor release (e.g. `0.1.1` → `0.2.0`)
- a `feat!: ...` or a `BREAKING CHANGE:` footer → major release

A **release-worthy commit** is any commit whose Conventional-Commit type triggers a version bump: `fix:` (patch),
`feat:` (minor), or a breaking change (`!` or a `BREAKING CHANGE:` footer, major). Other types — `docs:`, `chore:`,
`test:`, `refactor:`, `ci:`, `style:` — do **not** trigger a release on their own; a push containing only those changes
produces no new version.

### Staying pre-1.0 (and how you eventually reach 1.0)

While the project is pre-1.0, `major_version_zero` is enabled: breaking changes are treated as a **minor** bump rather
than a major one, so a `0.x` release never automatically jumps to `1.0`. In other words, `feat!:` / `BREAKING CHANGE:`
on a `0.x` project bumps `0.3.0` → `0.4.0`, not `1.0.0`. This is intentional — pre-1.0 software is expected to break,
and it avoids an accidental "stable" `1.0` signal.

Reaching `1.0` is therefore a **deliberate, manual decision**, never something that happens on its own. When you are
ready to declare the API stable, either:

- run `uv run cz bump --major` to cut the `1.0.0` release explicitly, or
- turn `major_version_zero` off in the commitizen config, after which breaking changes bump the major version normally.

Until you take one of those steps, the project stays in the `0.x` series indefinitely.

The `commit-msg` hook rejects non-conforming messages locally. On merge to the default branch, CI runs
`uv run poe bump`: commitizen computes the next version from the commits since the last tag, updates `CHANGELOG.md`,
creates the git tag, deploys the docs, and — if you've opted in (see [Publishing](#5-publishing-optional)) — publishes
the package and/or Docker image. If there are no release-worthy commits, nothing is released.

You can preview the next changelog locally with `uv run poe changelog`.

## Repository settings

> These are the one-time steps to get **your generated project** to a green first pipeline — do them in your repo's
> hosting UI after the first push.

A few settings live in the hosting platform's UI. Most importantly, **protect the default branch**: the
`no-commit-to-branch` pre-commit hook only blocks direct commits *locally* (in each contributor's clone), so pair it
with server-side protection that requires changes to land via a reviewed PR/MR. The release automation then needs a way
to push the version bump, and **how that plays out differs by platform** (details in the per-platform notes below):

- **GitHub** — the credential is *conditional on protection*. Leave the default branch unprotected and the built-in
    token pushes the release itself with no extra credential (but then `main` isn't protected, defeating the reviewed-PR
    workflow); protect it and the bump needs a way past the protection: a deploy key (recommended), a `RELEASE_TOKEN`,
    or a `github-actions[bot]` bypass where one is allowed.
- **GitLab** — the credential is *required either way*. The pipeline authenticates the push as `oauth2:$CI_REPO_ACCESS`
    (the built-in `CI_JOB_TOKEN` can't push commits back), and GitLab protects the default branch out of the box, so
    `CI_REPO_ACCESS` is not optional.

### Enable Automatic Dependency Updates

This project includes a pre-configured [renovate.json](https://docs.renovatebot.com/) to keep your dependencies,
pre-commit hooks, and CI actions up to date automatically. To activate it on GitHub:

1. Navigate to the [Mend Renovate App](https://github.com/apps/renovate) on the GitHub Marketplace.
1. Click **Install** (or **Configure** if your organization already uses it).
1. Choose **Only select repositories** and select this project's repository.
1. Click **Save**.

> **Note:** Renovate will automatically read the `renovate.json` file at the root of this project. It will bundle
> development tooling updates into a single PR while opening individual PRs for production dependency updates to isolate
> test failures.

*(If you are hosting this project on GitLab, you will need to rely on your organization's internal Renovate bot or
configure a [GitLab Renovate runner](https://docs.renovatebot.com/modules/platform/gitlab/).)*

### If On GitHub...

Do these once, as a repository admin, right after the first push to `main`. Do them in this order: once the ruleset is
active, nobody can push to `main` directly.

#### Pull requests

Under **Settings → General → Pull Requests**:

- **Allow merge commits only**: untick *Allow squash merging* and *Allow rebase merging*. Releases are computed from
    each commit's Conventional Commit message, which the `commit-msg` hook has already checked. A merge commit keeps
    those commits; a squash replaces them with the PR title, which nothing checks.
- Tick **Always suggest updating pull request branches** and **Automatically delete head branches**.

#### Actions

Under **Settings → Actions → General**:

- **Workflow permissions**: choose **Read repository contents and packages permissions**, and untick **Allow GitHub
    Actions to create and approve pull requests**. `ci.yml` grants each job the permissions it needs, so the read-only
    default works and is the safer one.
- **Actions permissions**: tick **Require actions to be pinned to a full-length commit SHA**. GitHub then refuses an
    action referenced by tag, backing up the `zizmor` check in `poe lint`.
- **Approval for running fork pull request workflows**: choose **Require approval for all external contributors**. The
    default asks only for a person's first PR; after that their PRs run CI unreviewed.

#### Protect `main` with a ruleset

Under **Settings → Rules → Rulesets → New ruleset → New branch ruleset**, create a ruleset with:

- **Enforcement status**: *Active*. **Target branches**: *Include default branch*.
- **Restrict deletions** and **Block force pushes**.
- **Require a pull request before merging**: 0 required approvals (raise it once the team is big enough to review every
    change), *Require conversation resolution before merging*, and *Allowed merge methods*: *Merge* only.
- **Require status checks to pass**, with *Require branches to be up to date before merging*, and these checks, each
    from *GitHub Actions*: `core-pipeline / quality`, `core-pipeline / test-matrix` and `core-pipeline / docs`.
- **Bypass list**: *Deploy keys* only, set up in the next step. Add nobody else.

Check names matter. A job in the shared `reusable-pipeline.yml` reports as `<calling job> / <job>`, so a ruleset that
requires the bare `quality` waits forever. A required job skipped by its own `if:` reports success without having run,
so required jobs stay unconditional on PRs; and a workflow that doesn't run at all (a path filter, `[skip ci]`) leaves
its checks pending, so the PR can't merge. If the repository also has classic branch protection (**Settings →
Branches**), delete it once the ruleset is active: both apply, and having one set of rules is easier to reason about.

#### Let the release push past the ruleset

The `bump` job pushes the version bump commit and tag to `main`, which the ruleset now protects. The recommended way to
let it through needs no token and nothing that expires:

1. Generate an SSH key pair: `ssh-keygen -t ed25519 -N "" -C release -f release-key`.
1. Add the public half (`release-key.pub`) as a deploy key with **Allow write access** (**Settings → Deploy keys**).
1. Create an environment named `release` (**Settings → Environments**), limit its *Deployment branches and tags* to
    `main`, and store the private half (`release-key`) there as the secret `RELEASE_DEPLOY_KEY`.
1. Delete the local key pair.

The `bump` job runs in the `release` environment and checks out with that key, so its push is the deploy key's, which
the ruleset lets through. Because the environment admits only `main`, no other branch's workflow can read the key. A
push with a deploy key starts workflows, unlike one with the built-in token; the bump commit's `[skip ci]` keeps it from
starting a second pipeline. To rotate the key, delete the deploy key and the secret and repeat the steps.

Alternatives:

- **A personal access token**: a fine-grained PAT with `contents: write`, stored as the `RELEASE_TOKEN` secret and added
    to the ruleset's bypass list through its owner. It expires, and it acts as its owner.
- **A GitHub App**, for an organisation with many projects: one App, added as each ruleset's bypass, with the `bump` job
    getting a short-lived token from `actions/create-github-app-token`. It needs an organisation owner to set up and a
    change to the `bump` job, which is why it isn't the default.
- **A `github-actions[bot]` bypass**: simplest, but a repository ruleset in an organisation rejects it ("Actor GitHub
    Actions integration must be part of the ruleset source or owner organization").

#### Security features

Under **Settings → Advanced Security** (*Code security* on some plans):

- Turn on **Dependabot alerts**, **Secret scanning** with **Push protection**, and **Private vulnerability reporting**.
    The shipped `SECURITY.md` asks people to report vulnerabilities through the latter.
- Leave **Dependabot security updates** and **Dependabot version updates** off: Renovate (above) opens those PRs, and
    running both opens duplicates.
- *Optional*: **CodeQL analysis → Default setup**, free for public repositories.

#### Pages and publishing

- **Pages** — **enable once, by hand, before your first release.** Set **Settings → Pages → Source: "GitHub Actions"**.
    CI cannot enable Pages for you: creating the site needs `administration: write`, a permission the default
    `GITHUB_TOKEN` never has. Until you do this the `deploy-docs` job fails; once enabled it stays enabled. Docs are
    then deployed by the official GitHub Pages Actions from the release workflow run — there is no `gh-pages` branch,
    and only the single current version is published. Also limit the `github-pages` environment's deployment branches to
    `main` (**Settings → Environments**). If you enable Pages after a release, redeploy the docs without a new one:
    **Actions → CI/CD → Run workflow** on `main`, with *Rebuild and redeploy the docs site* ticked.
- **Publishing the package** — *opt-in; unset `PUBLISH_TARGET` means no package is published*:
    - *PyPI via OIDC Trusted Publishing*: set repo **variable** `PUBLISH_TARGET=pypi-oidc` and configure a
        [trusted publisher](https://docs.pypi.org/trusted-publishers/) on PyPI for this repo (workflow file `ci.yml`,
        environment `pypi` if you use one). No secrets required.
    - *Private index instead*: set **variable** `PUBLISH_TARGET=private-index` and **variable** `PRIVATE_INDEX_URL`, plus
        secrets `PRIVATE_INDEX_USERNAME` / `PRIVATE_INDEX_PASSWORD`.
- **Publishing a Docker image** — *opt-in*: set repo **variable** `BUILD_DOCKER=true`. The image is pushed to
    `ghcr.io/<owner>/<repo>` using the built-in `GITHUB_TOKEN` (the workflow already grants `packages: write`), so no
    extra credentials are needed. Newly created packages are private by default — adjust visibility under the repo's
    **Packages** if you want it public.

#### Who can contribute

On a public repository the ruleset controls what lands on `main`, not who can open a PR. The layers:

- Only people with write access, and the deploy key, can push to the repository.
- Anyone can open a PR from a fork, unless you limit PRs to collaborators (below).
- Only people with write access can merge, and the ruleset's checks still apply.
- Workflows run for a fork's PR get no secrets and a read-only token, wait for your approval (see Actions above), and
    can't use the `release` environment, which admits only `main`.

So unwanted PRs are noise, not a risk. If you don't want outside contributions at all, **Settings → General → Features**
has a *Collaborators only* option under *Pull Requests* and a matching one under *Issues*. Leave them open if you want
outside PRs or use issues for feedback. *Moderation options → Interaction limits* do the same for at most six months,
which suits a heated moment rather than a policy. Forks of a public repository can't be prevented.

Give most collaborators the *Write* or *Maintain* role and keep admins few: an admin can edit or turn off the ruleset,
so it binds only the people who aren't admins.

#### How rulesets behave

- Rulesets stack: every ruleset that matches a branch applies, and for the same rule the strictest setting wins.
- Bypasses are listed per ruleset, and nobody is exempt by default, not even admins.
- To test a change to a ruleset, create a throwaway ruleset on `ruleset-test/**` with the same rules and bypasses. Push
    a commit to a `ruleset-test/` branch as a normal user (it must be rejected), then as the bypass actor, e.g. with the
    deploy key (it must be accepted). Delete the ruleset first, then the branch and any test key: the ruleset's own
    deletion rule blocks removing the branch.

#### After the setup

Merge PRs as a person, through the UI, and watch the first release run. The release path runs only on `main`, so no PR
can test it: the first merge with a `feat:` or `fix:` commit is what proves the deploy key, the environment and Pages.

### If On GitLab...

Configure these under **Settings** for your project:

- **General → Badges** (optional): add a `Pipeline` badge, using your GitLab instance host with the `%{project_path}`
    placeholder for the link and `%{project_path}/badges/%{default_branch}/pipeline.svg` for the image.
- **Access Tokens**: create a project access token named `CI_REPO_ACCESS` with the **`api`** scope and a `Maintainer`
    role. The `api` scope is required (not just `write_repository`): the pipeline both pushes the version-bump commit +
    tag to the protected default branch *and* creates the GitLab Release entry via the Releases API — the latter returns
    `403 insufficient_scope` under a repository-only token.
- **CI/CD → Variables**:
    - Add `CI_REPO_ACCESS` (the token value) as **masked** and **not protected**.
    - Add `GIT_SSL_CAINFO` (type **File**) with any SSL certificates required to reach GitLab.
- **Repository → Protected branches**: protect the default branch and set *Allowed to push* so changes land only via
    merge requests — but allow `CI_REPO_ACCESS` (or Maintainers) to push so the automated bump can land.
- **Merge requests → Merge checks**: enable `Pipelines must succeed` and `All threads must be resolved`.
- **Publishing** — *both are off until you set a CI/CD variable, so an unconfigured project never fails*:
    - *Package*: set variable `PUBLISH_TARGET` (any value, e.g. `gitlab-registry`) to publish to the project's built-in
        [PyPI registry](https://docs.gitlab.com/ee/user/packages/pypi_repository/) via `CI_JOB_TOKEN` — no extra
        credentials.
    - *Docker image*: set variable `BUILD_DOCKER=true` to build and push to the project's built-in
        [container registry](https://docs.gitlab.com/ee/user/packages/container_registry/) via `CI_JOB_TOKEN`.
- **Pages**: no UI toggle is needed — GitLab Pages is served by the pipeline's reserved `pages` job, which publishes the
    `public/` directory. The single current version of the docs is served once that job runs on the default branch. On a
    **private/internal** project the Pages site sits behind Pages access control, so an embedded README `<img>` from the
    Pages host (a different domain than your GitLab instance) can't authenticate and would 404. That is why the coverage
    badge uses GitLab's native, repo-hosted `.../badges/<branch>/coverage.svg` (fed by the `run-tests` job's `coverage:`
    regex) instead of a Pages-hosted SVG. To surface the Pages-hosted test/coverage reports publicly anyway, enable
    **Settings → Deploy → Pages → make the Pages site public**.

## Working with coding agents

The project ships an [`AGENTS.md`](https://agents.md): one page that tells a coding agent how to verify its work (the
`poe` tasks above), the commit and branch rules, and where things live. `AGENTS.md` is an open convention that most
coding agents read, so the project works with whichever one you choose. Setting up an agent itself is up to you.

Treat `AGENTS.md` as a starting point and adapt it:

- **Update it** when your `poe` tasks, tools or team rules change ("never edit files under `docs/exported/`").
- **Don't update it** when you add code or tests. Agents find those on their own.
- **Keep it short.** Agents load it into every session, so prefer rules that would otherwise be missed over things an
    agent would get right anyway.

How some common agents pick it up:

| Agent                                                                                                                  | Reads `AGENTS.md`                                                                        |
| ---------------------------------------------------------------------------------------------------------------------- | ---------------------------------------------------------------------------------------- |
| [Codex](https://github.com/openai/codex)                                                                               | Natively, including nested `AGENTS.md` files in subdirectories                           |
| [GitHub Copilot](https://docs.github.com/en/copilot/how-tos/configure-custom-instructions/add-repository-instructions) | Natively; the nearest `AGENTS.md` in the directory tree wins                             |
| [Claude Code](https://code.claude.com/docs/en/memory#agents-md)                                                        | Natively when there's no `CLAUDE.md`; if you add one, put `@AGENTS.md` in it             |
| [Gemini CLI](https://github.com/google-gemini/gemini-cli/blob/main/docs/cli/gemini-md.md)                              | After configuration: `{"context": {"fileName": "AGENTS.md"}}` in `.gemini/settings.json` |
| [Aider](https://aider.chat/docs/usage/conventions.html)                                                                | After configuration: `read: AGENTS.md` in `.aider.conf.yml`                              |

Many others (Zed, Jules, Windsurf, opencode, goose, Junie, …) support it too; [agents.md](https://agents.md) keeps a
list.

!!! tip "Agent-specific instruction files can hide `AGENTS.md`"

    Some agents prefer their own instructions file (`CLAUDE.md`, `GEMINI.md`, …) and ignore `AGENTS.md` when that file
    exists. If you use one, make it point at `AGENTS.md` (an import line or a symlink) or merge the two, so the shared rules
    stay in one place.

The most useful habit with any agent: ask it to run `uv run poe lint` and `uv run poe test` and act on the output before
it calls a change done.

## Updating from the template

Pull in template improvements with `copier update --trust` from a clean working tree. By default it moves to the latest
released template tag. Review the diff, then run `uv sync` so the lockfile picks up any dependency changes.

### Upgrading to 0.6 (repository hardening)

Template 0.6 builds the docs site on every PR, smoke-tests the built wheel, ships a `SECURITY.md`, and lets the release
push through a deploy key. `copier update` brings in the files; three things need your attention on GitHub:

- **Require the new docs check.** The `docs` job now runs on every PR. Add `core-pipeline / docs` to your ruleset's
    required checks (see [Protect `main` with a ruleset](#protect-main-with-a-ruleset)).
- **Consider the deploy key.** The `bump` job now runs in a `release` environment and checks out with the
    `RELEASE_DEPLOY_KEY` secret when it's set. Without the secret, it falls back to `RELEASE_TOKEN` and then the
    built-in token as before, so nothing breaks. To switch, follow
    [Let the release push past the ruleset](#let-the-release-push-past-the-ruleset), then remove the old bypass or
    token.
- **Set the default workflow token to read-only.** Earlier versions of this guide asked for *Read and write
    permissions*. That isn't needed: `ci.yml` grants each job what it needs (see [Actions](#actions)).

The new `poe check-wheel` task, which CI runs in the quality gate, builds the wheel and imports it in a clean
environment. If your package loads files at run time, extend its import line to touch them.

### Upgrading to 0.5 (agent-neutral `AGENTS.md`)

Template 0.5 replaces the agent-specific extras with an agent-neutral [`AGENTS.md`](#working-with-coding-agents).
`copier update` adds `AGENTS.md`, deletes the `.claude/statusline.sh` status-line script, removes the `agent` extra
(`headroom-ai`) and its deptry ignore from `pyproject.toml`, and drops the `.claude/` and `.serena/` entries from
`.gitignore`. Four things need your attention:

- **Point your agent's own instructions file at `AGENTS.md`.** If you already keep project instructions in an
    agent-specific file (`CLAUDE.md`, `GEMINI.md`, …), that agent may keep reading only that file and ignore the new
    `AGENTS.md`, without any warning. Merge the two, or make the old file import or link to `AGENTS.md` (see the tip in
    [Working with coding agents](#working-with-coding-agents)).
- **Re-wire the status line, if you used it.** The update deletes the script without a warning, so a `statusLine` entry
    in `.claude/settings.json` that points at it stops working. Remove the entry, or move the script to your user-level
    agent config.
- **Restore the `.gitignore` entries you still need.** If you use those tools, add `.claude/settings.local.json`,
    `.claude/plans/` or `.serena/` back to `.gitignore` (or to your global gitignore) so their local state stays out of
    git.
- **Re-lock:** run `uv sync`. If you used Headroom, install it per machine instead:
    `uv tool install "headroom-ai[proxy,code]"`.

### Upgrading to 0.4 (Zensical docs)

Template 0.4 replaces Material for MkDocs, which reaches end of life in 2027, with [Zensical](https://zensical.org).
`copier update` makes most of the switch for you: it deletes `mkdocs.yaml` and `docs/javascripts/mathjax.js`, adds
`zensical.toml`, `overrides/` and `docs/{assets,fonts,stylesheets}/`, and updates `pyproject.toml`. Four things need
your attention:

- **Port your `mkdocs.yaml` customizations by hand.** The update deletes the file without a conflict or warning, and a
    strict docs build still passes. Any nav entries, plugins or Markdown extensions you added are dropped. Recover them
    from git with `git show HEAD:mkdocs.yaml` (before committing the update, or with the pre-update commit's hash
    afterwards) and re-add them to `zensical.toml`.
- **Python 3.11 is now the minimum.** The docs toolchain (`zensical`, `mkdocstrings`, `mkdocstrings-python`) requires
    Python 3.11 or newer, and Python 3.10 reached end of life in October 2026. `requires-python`, ruff's
    `target-version` and the nox matrix move to 3.11–3.13.
- **Re-lock:** run `uv sync`, then `uv run poe docs --strict` to check that the site builds.
- **Replace the placeholder logo:** swap in your own `docs/assets/logo.svg`, which also serves as the favicon.
