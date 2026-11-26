"""`sjtu-thesis login` — one-time QR login that persists the session."""

from __future__ import annotations

import sys

import typer

from ..auth import AuthStore, qr_ascii  # noqa: F401  (qr_ascii re-exported for callers)
from ..auth import login as do_login
from ..paths import session_path


def login_command(
    force: bool = typer.Option(False, "--force", help="忽略现有会话，强制重新登录"),
    timeout: float = typer.Option(300.0, "--timeout", help="等待扫码的秒数"),
) -> None:
    """用手机上的「交我办」或微信扫码登录 JAccount。"""
    from .common import handle_errors

    store = AuthStore(session_path())
    with handle_errors():
        if not force:
            existing = store.load()
            if existing is not None:
                typer.echo(f"已有会话（保存于 {existing.saved_at}）。如需更换账号，请加 --force。")
                return

        typer.echo("请用手机扫描下方二维码（交我办 / 微信），并在手机上确认：")

        def show(art: str) -> None:
            typer.echo(art)
            typer.echo("二维码每分钟刷新一次，请以最新一张为准。")

        state = do_login(timeout=timeout, on_qr=show)
        store.save(state)
        typer.echo(f"登录成功，会话已保存到 {store.path}（权限 0600）。", err=False)
        sys.stdout.flush()
