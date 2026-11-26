"""Typer application: wiring and command registration."""

from __future__ import annotations

import typer

from .common import (  # noqa: F401  (re-exported for callers and tests)
    EXIT_AMBIGUOUS,
    EXIT_AUTH,
    EXIT_CAMPUS,
    EXIT_FAIL,
    EXIT_OK,
    handle_errors,
)

main = typer.Typer(
    no_args_is_help=True,
    add_completion=False,
    help="上海交通大学学位论文检索、下载与本地库管理。",
)


@main.callback()
def _root() -> None:
    """上海交通大学学位论文检索、下载与本地库管理。"""


def _register_commands() -> None:
    from .batch import batch_app
    from .doctor import doctor_command
    from .download import download_command
    from .info import info_command
    from .lib import lib_app
    from .login import login_command
    from .search import search_command

    main.command("login")(login_command)
    main.command("search")(search_command)
    main.command("info")(info_command)
    main.command("download")(download_command)
    main.add_typer(batch_app, name="batch")
    main.add_typer(lib_app, name="lib")
    main.command("doctor")(doctor_command)


_register_commands()
