"""Resolving repositories and calling the API through ``gh``."""

from __future__ import annotations

import subprocess

import pytest

from configure_gh_repo import gh as gh_module
from configure_gh_repo.gh import Gh, GhError, parse_repo


@pytest.mark.parametrize(
    "text",
    [
        "acme/widget",
        "https://github.com/acme/widget",
        "https://github.com/acme/widget.git",
        "https://github.com/acme/widget/",
        "git@github.com:acme/widget.git",
        "ssh://git@github.com/acme/widget.git",
    ],
)
def test_parse_repo(text: str) -> None:
    """Parse repo."""
    assert parse_repo(text) == "acme/widget"


@pytest.mark.parametrize("text", ["widget", "https://gitlab.com/acme/widget", "acme/widget/extra"])
def test_parse_repo_rejects_other_text(text: str) -> None:
    """Parse repo rejects other text."""
    with pytest.raises(ValueError, match="not a GitHub repository"):
        parse_repo(text)


def _fake_run(returncode: int, stdout: str = "", stderr: str = "") -> object:
    calls: list[tuple[list[str], str | None]] = []

    def run(args: list[str], stdin: str | None = None) -> subprocess.CompletedProcess[str]:
        calls.append((args, stdin))
        return subprocess.CompletedProcess(args, returncode, stdout, stderr)

    run.calls = calls  # type: ignore[attr-defined]
    return run


def test_api_sends_json_and_parses_the_response(monkeypatch: pytest.MonkeyPatch) -> None:
    """Api sends json and parses the response."""
    run = _fake_run(0, '{"ok": true}')
    monkeypatch.setattr(gh_module, "_run", run)
    assert Gh("acme/widget").api("PUT", "repos/{repo}/x", {"a": 1}) == {"ok": True}
    args, stdin = run.calls[0]  # type: ignore[attr-defined]
    assert args[:4] == ["gh", "api", "--method", "PUT"]
    assert "repos/acme/widget/x" in args
    assert "--input" in args
    assert stdin == '{"a": 1}'


def test_api_returns_none_for_a_tolerated_404(monkeypatch: pytest.MonkeyPatch) -> None:
    """Api returns none for a tolerated 404."""
    monkeypatch.setattr(gh_module, "_run", _fake_run(1, "{}", "gh: Not Found (HTTP 404)"))
    assert Gh("acme/widget").api("GET", "repos/{repo}/pages", missing_ok=True) is None


def test_api_raises_with_the_status(monkeypatch: pytest.MonkeyPatch) -> None:
    """Api raises with the status."""
    monkeypatch.setattr(gh_module, "_run", _fake_run(1, "{}", "gh: Resource not accessible (HTTP 403)"))
    with pytest.raises(GhError, match="Resource not accessible") as info:
        Gh("acme/widget").api("GET", "repos/{repo}/pages", missing_ok=True)
    assert info.value.status == 403


def test_empty_response_is_an_empty_dict(monkeypatch: pytest.MonkeyPatch) -> None:
    """Empty response is an empty dict."""
    monkeypatch.setattr(gh_module, "_run", _fake_run(0, ""))
    assert Gh("acme/widget").api("PUT", "repos/{repo}/vulnerability-alerts") == {}
