"""Loading, validating and writing the settings file."""

from __future__ import annotations

import tomllib
from pathlib import Path

import pytest

from configure_gh_repo.config import (
    Config,
    ConfigError,
    dump_config,
    load_config,
    parse_config,
    read_config,
    unlisted_keys,
)


def test_defaults_are_the_hardened_baseline() -> None:
    """Defaults are the hardened baseline."""
    config = Config()
    assert (config.merge.merge_commit, config.merge.squash, config.merge.rebase) == (True, False, False)
    assert config.actions.default_token == "read"  # noqa: S105 -- a permission level, not a password
    assert config.actions.fork_pr_approval == "all_external_contributors"
    assert config.security.dependabot_security_updates is False
    assert config.ruleset.admin_bypass == "none"
    assert config.release.deploy_key is False


def test_a_file_overrides_only_what_it_sets() -> None:
    """A file overrides only what it sets."""
    config = parse_config({"ruleset": {"required_checks": ["ci / test"], "required_approvals": 1}})
    assert config.ruleset.required_checks == ("ci / test",)
    assert config.ruleset.required_approvals == 1
    assert config.ruleset.name == Config().ruleset.name
    assert config.merge == Config().merge


def test_dump_reads_back_to_the_same_settings() -> None:
    """Dump reads back to the same settings."""
    assert parse_config(tomllib.loads(dump_config(Config()))) == Config()


def test_dump_lists_unmanaged_keys_as_comments() -> None:
    """Dump lists unmanaged keys as comments."""
    text = dump_config(Config())
    assert "# wiki = true" in text
    assert 'admin_bypass = "none"  # one of: none, pull_request, always' in text


@pytest.mark.parametrize(
    ("data", "message"),
    [
        ({"rulesets": {}}, "unknown section [rulesets]"),
        ({"merge": {"sqaush": False}}, "unknown key 'sqaush'"),
        ({"merge": {"squash": "no"}}, "expected bool"),
        ({"ruleset": {"required_approvals": True}}, "expected int"),
        ({"ruleset": {"required_checks": "ci"}}, "expected a list of strings"),
        ({"actions": {"default_token": "admin"}}, "expected one of 'read', 'write'"),
        ({"merge": {"merge_commit": False}}, "at least one of merge_commit, squash and rebase"),
        ({"ruleset": {"required_approvals": -1}}, "must be 0 or more"),
        ({"merge": True}, "must be a table"),
    ],
)
def test_invalid_settings_are_rejected(data: dict[str, object], message: str) -> None:
    """Invalid settings are rejected."""
    with pytest.raises(ConfigError, match=message.replace("[", r"\[").replace("]", r"\]")):
        parse_config(data)


def test_load_config_names_the_file_in_errors(tmp_path: Path) -> None:
    """Load config names the file in errors."""
    path = tmp_path / "settings.toml"
    path.write_text("[merge]\nsquash = 1\n")
    with pytest.raises(ConfigError, match="settings.toml"):
        load_config(path)
    path.write_text("not toml [")
    with pytest.raises(ConfigError, match="settings.toml"):
        load_config(path)


def test_load_config_without_a_file_is_the_defaults() -> None:
    """Load config without a file is the defaults."""
    assert load_config(None) == Config()


def test_unlisted_keys_lists_the_defaults_a_file_relies_on() -> None:
    """Keys a file leaves out are listed, except those that are left alone by default."""
    missing = unlisted_keys({"merge": {"squash": False}, "release": {"deploy_key": True}})
    assert "merge.squash" not in missing
    assert "release.deploy_key" not in missing
    assert "merge.merge_commit" in missing
    assert "ruleset.required_checks" in missing
    assert "merge.auto_merge" not in missing  # None: left alone either way
    assert "security.codeql" not in missing


def test_the_full_init_file_leaves_nothing_unlisted() -> None:
    """The file `init` writes sets every setting, so nothing depends on a default that could change."""
    assert unlisted_keys(tomllib.loads(dump_config(Config()))) == []


def test_read_config_without_a_file_lists_nothing() -> None:
    """Without a file, every setting is a default by choice, so there's nothing to point out."""
    assert read_config(None) == (Config(), [])
