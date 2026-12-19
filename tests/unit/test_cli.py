"""The command line."""

from __future__ import annotations

import io
from pathlib import Path

import pytest

from configure_gh_repo.cli import EXIT_DIFF, EXIT_ERROR, EXIT_OK, format_results, run
from configure_gh_repo.config import Config, dump_config
from configure_gh_repo.model import Result, Status

from .conftest import PYMAXQ_LIKE, REPO, FakeGh, configured_responses


def test_init_writes_the_defaults(tmp_path: Path) -> None:
    """Init writes the defaults."""
    target = tmp_path / ".github" / "repo-settings.toml"
    out = io.StringIO()
    assert run(["init", "-o", str(target)], out=out) == EXIT_OK
    assert "[ruleset]" in target.read_text()
    assert run(["init", "-o", str(target)], out=out) == EXIT_ERROR  # won't overwrite
    assert run(["init", "-o", str(target), "--force"], out=out) == EXIT_OK


def test_init_to_stdout() -> None:
    """Init to stdout."""
    out = io.StringIO()
    assert run(["init", "-o", "-"], out=out) == EXIT_OK
    assert out.getvalue().startswith("# Settings for configure-gh-repo")


def test_check_exit_codes(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Check exit codes."""
    monkeypatch.chdir(tmp_path)  # no .github/repo-settings.toml here: the defaults apply
    out = io.StringIO()
    assert run(["check"], gh=FakeGh(configured_responses(Config())), out=out) == EXIT_OK
    assert "Settings: built-in defaults" in out.getvalue()
    assert "all checked settings match" in out.getvalue()
    responses = configured_responses(Config())
    responses[("GET", f"repos/{REPO}")]["allow_squash_merge"] = True
    out = io.StringIO()
    assert run(["check"], gh=FakeGh(responses), out=out) == EXIT_DIFF
    assert "merge.squash" in out.getvalue()
    assert "True -> want False" in out.getvalue()


def test_check_reads_the_default_config_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Check reads the default config file."""
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".github").mkdir()
    (tmp_path / ".github" / "repo-settings.toml").write_text("[release]\ndeploy_key = true\n")
    out = io.StringIO()
    assert run(["check"], gh=FakeGh(configured_responses(Config())), out=out) == EXIT_DIFF
    assert "Settings: .github/repo-settings.toml" in out.getvalue()
    assert "ruleset.bypass" in out.getvalue()
    # The short file relies on defaults, which a later version could change: the report says which.
    note = " ".join(out.getvalue().split())
    assert "Not in the file, so the tool's defaults apply: merge.merge_commit," in note
    assert "release.deploy_key," not in note


def test_check_with_a_full_config_file_has_no_note(tmp_path: Path) -> None:
    """A file listing every setting relies on no defaults, so there's nothing to point out."""
    path = tmp_path / "s.toml"
    path.write_text(dump_config(Config()))
    out = io.StringIO()
    assert run(["check", "-c", str(path)], gh=FakeGh(configured_responses(Config())), out=out) == EXIT_OK
    assert "Not in the file" not in out.getvalue()


def test_a_bad_config_is_an_error(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """A bad config is an error."""
    path = tmp_path / "s.toml"
    path.write_text("[merge]\nfoo = 1\n")
    assert run(["check", "-c", str(path)], gh=FakeGh(), out=io.StringIO()) == EXIT_ERROR
    assert "unknown key 'foo'" in capsys.readouterr().err


def test_not_an_admin_is_an_error(capsys: pytest.CaptureFixture[str]) -> None:
    """Not an admin is an error."""
    responses = configured_responses(Config())
    responses[("GET", f"repos/{REPO}")]["permissions"] = {"admin": False}
    assert run(["check", "-c", "/dev/null"], gh=FakeGh(responses), out=io.StringIO()) == EXIT_ERROR
    assert "admin access" in capsys.readouterr().err


def test_apply_without_a_terminal_needs_yes(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Apply without a terminal needs yes."""
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr("sys.stdin", io.StringIO())
    responses = configured_responses(Config())
    responses[("GET", f"repos/{REPO}")]["allow_squash_merge"] = True
    gh = FakeGh(responses)
    assert run(["apply"], gh=gh, out=io.StringIO()) == EXIT_ERROR
    assert gh.writes() == []
    # The fake doesn't change state, so the final check still differs.
    assert run(["apply", "--yes"], gh=gh, out=io.StringIO()) == EXIT_DIFF
    assert [call[0] for call in gh.writes()] == ["PATCH"]


def test_apply_with_nothing_to_do(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Apply with nothing to do."""
    monkeypatch.chdir(tmp_path)
    gh = FakeGh(configured_responses(PYMAXQ_LIKE))
    (tmp_path / "s.toml").write_text(
        "[ruleset]\n"
        'required_checks = ["core-pipeline / quality", "core-pipeline / test-matrix", "core-pipeline / docs"]\n'
        "[release]\ndeploy_key = true\n[pages]\nenabled = true\n"
    )
    out = io.StringIO()
    assert run(["apply", "-c", "s.toml"], gh=gh, out=out) == EXIT_OK
    assert gh.writes() == []


def test_format_results_shows_notes_and_a_summary() -> None:
    """Format results shows notes and a summary."""
    text = format_results(
        [
            Result("a", Status.OK, actual=["x", "y"]),
            Result("bb", Status.MANUAL, note="do it by hand"),
            Result("w", Status.WARN, actual=["Legacy"], note="other rulesets"),
            Result("c", Status.DIFF, actual=1, desired=2),
        ]
    )
    assert "ok      a   [x, y]" in text
    assert "manual  bb  do it by hand" in text
    assert "warn    w   other rulesets ([Legacy])" in text
    assert text.endswith("1 setting(s) differ; 1 manual step(s) listed above")
