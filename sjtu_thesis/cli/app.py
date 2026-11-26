"""Typer application: wiring, shared constants, and error-to-exit-code mapping."""

from __future__ import annotations

import contextlib
from collections.abc import Iterator

import typer

from ..errors import (
    AmbiguousTitle,
    AuthRequired,
    CampusNetworkRequired,
    SjtuThesisError,
)

EXIT_OK = 0
EXIT_FAIL = 1
EXIT_AMBIGUOUS = 2
EXIT_AUTH = 3
EXIT_CAMPUS = 4

_EXIT_CODES: list[tuple[type[BaseException], int]] = [
    (AuthRequired, EXIT_AUTH),
    (CampusNetworkRequired, EXIT_CAMPUS),
    (AmbiguousTitle, EXIT_AMBIGUOUS),
]


@contextlib.contextmanager
def handle_errors() -> Iterator[None]:
    """Turn expected failures into one Chinese message and a stable exit code."""
    try:
        yield
    except SjtuThesisError as exc:
        message = str(exc)
        if isinstance(exc, AmbiguousTitle) and exc.candidates:
            lines = [f"  {c.paperid}\t{c.title_zh}\t{c.author}\t{c.year}" for c in exc.candidates]
            message = f"{message}\n候选：\n" + "\n".join(lines) + "\n请改用 `--paperid` 指定。"
        typer.echo(message, err=True)
        raise SystemExit(_exit_code(exc)) from None
    except KeyboardInterrupt:
        typer.echo("已中断。", err=True)
        raise SystemExit(130) from None


def _exit_code(exc: BaseException) -> int:
    for cls, code in _EXIT_CODES:
        if isinstance(exc, cls):
            return code
    return EXIT_FAIL


main = typer.Typer(
    no_args_is_help=True,
    add_completion=False,
    help="上海交通大学学位论文检索、下载与本地库管理。",
)


@main.callback()
def _root() -> None:
    """上海交通大学学位论文检索、下载与本地库管理。"""


def _register_commands() -> None:
    from .login import login_command

    main.command("login")(login_command)


_register_commands()
