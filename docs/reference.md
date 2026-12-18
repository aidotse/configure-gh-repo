# API reference

The command line is the supported interface; the modules below are documented for contributors. Every module of the
`configure_gh_repo` package gets its own page under *API reference*, generated from its docstrings.

- `config`: the settings file, its defaults and validation.
- `gh`: calls the GitHub API through the `gh` command.
- `repo_settings`, `ruleset`, `environments`: check and apply one group of settings each.
- `runner`: runs every group in order; `cli`: the command line.
