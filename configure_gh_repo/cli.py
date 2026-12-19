"""Command line: ``configure-gh-repo apply|check|init``."""

from __future__ import annotations

import argparse
import sys
import textwrap
from pathlib import Path
from typing import TextIO

from configure_gh_repo.config import DEFAULT_CONFIG_PATH, Config, ConfigError, dump_config, read_config
from configure_gh_repo.gh import Gh, GhError, current_repo, parse_repo, require_gh
from configure_gh_repo.model import Result, Status
from configure_gh_repo.runner import apply_all, check_all

EXIT_OK, EXIT_DIFF, EXIT_ERROR = 0, 1, 2


def _format(value: object) -> str:
    if isinstance(value, list):
        return "[" + ", ".join(map(str, value)) + "]"
    return str(value)


def format_results(results: list[Result]) -> str:
    """Render check results as one line per setting.

    Args:
        results: The results to show.

    Returns:
        The text, ending with a one-line summary.
    """
    width = max((len(r.setting) for r in results), default=0)
    lines = []
    for r in results:
        label = f"{r.status.value:<6}  {r.setting:<{width}}"
        if r.status is Status.OK:
            lines.append(f"{label}  {_format(r.actual)}")
        elif r.status is Status.DIFF:
            lines.append(f"{label}  {_format(r.actual)} -> want {_format(r.desired)}")
        else:
            shown = f" ({_format(r.actual)})" if r.actual is not None else ""
            lines.append(f"{label}  {r.note}{shown}")
    diffs = sum(r.status is Status.DIFF for r in results)
    manual = sum(r.status is Status.MANUAL for r in results)
    summary = f"{diffs} setting(s) differ" if diffs else "all checked settings match"
    if manual:
        summary += f"; {manual} manual step(s) listed above"
    return "\n".join([*lines, "", summary])


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="configure-gh-repo",
        description="Apply and check a hardened baseline of GitHub repository settings.",
    )
    sub = parser.add_subparsers(dest="command", required=True)
    for name, help_text in (
        ("check", "compare the repository's settings with the config, changing nothing; exit 1 on any difference"),
        ("apply", "change the settings that differ, then check them all"),
    ):
        cmd = sub.add_parser(name, help=help_text, description=help_text)
        cmd.add_argument("repo", nargs="?", help="owner/name or a GitHub URL (default: the current directory's repo)")
        cmd.add_argument(
            "-c",
            "--config",
            type=Path,
            help=f"settings file (default: {DEFAULT_CONFIG_PATH} if it exists, else the built-in defaults)",
        )
        if name == "apply":
            cmd.add_argument("-y", "--yes", action="store_true", help="don't ask for confirmation")
    init = sub.add_parser("init", help="write the built-in defaults to a settings file to edit")
    init.add_argument("-o", "--output", default=str(DEFAULT_CONFIG_PATH), help="where to write it; '-' for stdout")
    init.add_argument("-f", "--force", action="store_true", help="overwrite an existing file")
    return parser


def _load(path: Path | None, out: TextIO) -> Config:
    if path is None and DEFAULT_CONFIG_PATH.is_file():
        path = DEFAULT_CONFIG_PATH
    print(f"Settings: {path}" if path else "Settings: built-in defaults", file=out)
    config, unlisted = read_config(path)
    if unlisted:
        # A default can change in a later version of the tool, which would change these settings without the file
        # changing. Say so, rather than fail: a short file is a valid choice.
        note = (
            f"Not in the file, so the tool's defaults apply: {', '.join(unlisted)}. "
            "List them to pin them; `configure-gh-repo init -o -` prints every setting."
        )
        print(textwrap.fill(note, width=100, initial_indent="Note: ", subsequent_indent="  "), file=out)
    return config


def _init(args: argparse.Namespace, out: TextIO) -> int:
    text = dump_config(Config())
    if args.output == "-":
        out.write(text)
        return EXIT_OK
    target = Path(args.output)
    if target.exists() and not args.force:
        print(f"{target} exists; pass --force to overwrite it", file=sys.stderr)
        return EXIT_ERROR
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8")
    print(
        f"Wrote {target}. Change what you need, and keep the other keys so later defaults can't change them.", file=out
    )
    return EXIT_OK


def _confirm(results: list[Result], repo: str, out: TextIO) -> bool:
    print(format_results([r for r in results if r.status is Status.DIFF]), file=out)
    if not sys.stdin.isatty():
        print("Not a terminal: pass --yes to apply without confirmation.", file=sys.stderr)
        return False
    answer = input(f"Apply these changes to {repo}? [y/N] ")
    return answer.strip().lower() in {"y", "yes"}


def run(argv: list[str] | None = None, *, gh: Gh | None = None, out: TextIO = sys.stdout) -> int:
    """Run the command line.

    Args:
        argv: The arguments, without the program name. Defaults to ``sys.argv[1:]``.
        gh: An API client to use instead of one for the resolved repository (for tests).
        out: Where to write the report.

    Returns:
        The exit code: 0 when everything matches, 1 when settings differ, 2 on an error.
    """
    args = _parser().parse_args(argv)
    if args.command == "init":
        return _init(args, out)
    try:
        config = _load(args.config, out)
        if gh is None:
            require_gh()
            gh = Gh(parse_repo(args.repo) if args.repo else current_repo())
        print(f"Repository: {gh.repo}\n", file=out)
        if args.command == "check":
            results = check_all(gh, config)
        else:
            before = check_all(gh, config)
            if not any(r.status is Status.DIFF for r in before):
                print(format_results(before), file=out)
                return EXIT_OK
            if not args.yes and not _confirm(before, gh.repo, out):
                print("Nothing changed.", file=out)
                return EXIT_ERROR
            results = apply_all(gh, config, lambda line: print(line, file=out))
            print(file=out)
    except (ConfigError, GhError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return EXIT_ERROR
    print(format_results(results), file=out)
    return EXIT_DIFF if any(r.status is Status.DIFF for r in results) else EXIT_OK


def main() -> None:
    """Entry point of the ``configure-gh-repo`` command."""
    sys.exit(run())
