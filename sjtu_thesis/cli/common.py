"""Shared CLI plumbing: exit codes and error-to-message mapping.

Kept apart from ``app`` so command modules can import it without creating a
cycle (``app`` imports the command modules to register them).
"""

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


def _exit_code(exc: BaseException) -> int:
    for cls, code in _EXIT_CODES:
        if isinstance(exc, cls):
            return code
    return EXIT_FAIL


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
