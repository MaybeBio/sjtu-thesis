"""`sjtu-thesis batch ...` — metadata harvesting and queued downloads."""

from __future__ import annotations

import typer

from ..batch import harvest
from .common import handle_errors
from .deps import make_client, open_store

batch_app = typer.Typer(no_args_is_help=True, help="批量采集元数据与排队下载。")


@batch_app.command("harvest")
def harvest_command(
    query: str = typer.Argument(..., help="检索词"),
    by: str = typer.Option("topic", "--by", help="检索字段"),
    degree: str = typer.Option("both", "--degree", help="both/phd/master"),
    sort: str = typer.Option("year", "--sort", help="year/title"),
    max_pages: int = typer.Option(1, "--max-pages", help="抓取页数（默认只抓第 1 页）"),
    all_pages: bool = typer.Option(False, "--all", help="抓取全部结果页（可能很多）"),
    no_detail: bool = typer.Option(False, "--no-detail", help="不抓详情页（更快，无摘要）"),
    dry_run: bool = typer.Option(False, "--dry-run", help="只显示将抓取的条数"),
) -> None:
    """把检索结果的元数据写入本地库。"""
    with handle_errors():
        store = open_store()
        client = make_client()

        if dry_run:
            stats = harvest(
                client,
                store,
                query,
                by=by,
                degree=degree,
                sort=sort,
                max_pages=max_pages,
                all_pages=all_pages,
                with_detail=not no_detail,
                dry_run=True,
            )
            typer.echo(
                f"将扫描 {stats['scanned']} 条（{stats['pages']} 页，"
                f"其中保密 {stats['embargoed']} 条），未写入本地库。"
            )
            return

        stats = harvest(
            client,
            store,
            query,
            by=by,
            degree=degree,
            sort=sort,
            max_pages=max_pages,
            all_pages=all_pages,
            with_detail=not no_detail,
        )
        typer.echo(
            f"扫描 {stats['scanned']} 条，写入 {stats['saved']} 条，"
            f"保密 {stats['embargoed']} 条，共 {stats['pages']} 页。"
        )
