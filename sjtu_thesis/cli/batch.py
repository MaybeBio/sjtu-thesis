"""`sjtu-thesis batch ...` — metadata harvesting and queued downloads."""

from __future__ import annotations

from pathlib import Path

import typer
from rich.console import Console
from rich.progress import Progress, TextColumn, TimeElapsedColumn

from ..batch import harvest, retry_failed, run_queue
from ..download import DownloadOptions
from ..models import ThesisRecord
from .common import EXIT_FAIL, handle_errors
from .deps import make_client, open_store

batch_app = typer.Typer(no_args_is_help=True, help="批量采集元数据与排队下载。")
console = Console()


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
            dry_run=dry_run,
        )
        if dry_run:
            typer.echo(
                f"将扫描 {stats['scanned']} 条（{stats['pages']} 页，"
                f"其中保密 {stats['embargoed']} 条），未写入本地库。"
            )
        else:
            typer.echo(
                f"扫描 {stats['scanned']} 条，写入 {stats['saved']} 条，"
                f"保密 {stats['embargoed']} 条，共 {stats['pages']} 页。"
            )
            if stats.get("truncated"):
                typer.echo(
                    "已达到单次抓取的页数上限，结果不完整；请缩小检索范围后分批采集。",
                    err=True,
                )


@batch_app.command("download")
def batch_download_command(
    query: str = typer.Option(None, "--query", help="先按该检索词采集元数据，再下载"),
    ids_file: typer.FileText = typer.Option(None, "--ids-file", help="每行一个 paperid 的文件"),
    status: str = typer.Option("pending", "--status", help="按状态取队列"),
    max_pages: int = typer.Option(1, "--max-pages", help="配合 --query 时的抓取页数"),
    all_pages: bool = typer.Option(False, "--all", help="配合 --query 时抓取全部结果页"),
    out: Path = typer.Option(Path("theses"), "--out", help="PDF 输出目录"),
    jobs: int = typer.Option(2, "--jobs", help="同时下载的论文数"),
    page_workers: int = typer.Option(2, "--page-workers", help="每篇的并发页数"),
    page_timeout: float = typer.Option(120.0, "--page-timeout", help="等待页面生成的秒数"),
    allow_placeholders: bool = typer.Option(False, "--allow-placeholders", help="缺页时生成占位页"),
    dry_run: bool = typer.Option(False, "--dry-run", help="只显示队列，不下载"),
) -> None:
    """按队列批量下载（来源：--ids-file > --query > --status）。"""
    with handle_errors():
        store = open_store()
        client = None
        target_status = status

        if ids_file is not None:
            for line in ids_file:
                paperid = line.strip()
                if not paperid:
                    continue
                if store.get_thesis(paperid) is None:
                    store.upsert_thesis(
                        ThesisRecord(paperid=paperid, title_zh="", author="", year="", degree="")
                    )
                if (store.get_download(paperid) or {}).get("status") != "done":
                    store.set_download(paperid, status="pending")
            target_status = "pending"
        elif query:
            client = make_client()
            stats = harvest(
                client, store, query, max_pages=max_pages, all_pages=all_pages, with_detail=False
            )
            typer.echo(f"采集 {stats['saved']} 条（保密 {stats['embargoed']} 条）。")
            target_status = "pending"

        queue = store.list_downloads(status=target_status, limit=100000)
        if dry_run:
            typer.echo(f"队列中有 {len(queue)} 篇（状态 {target_status}），未下载。")
            return
        if not queue:
            typer.echo(f"队列为空（状态 {target_status}）。")
            return

        if client is None:
            client = make_client()
        opts = DownloadOptions(
            out_dir=Path(out),
            jobs=jobs,
            page_workers=page_workers,
            page_timeout=page_timeout,
            allow_placeholders=allow_placeholders,
        )
        with Progress(
            TextColumn("[progress.description]{task.description}"),
            TimeElapsedColumn(),
            console=console,
            transient=True,
        ) as progress:
            task = progress.add_task(f"队列 {len(queue)} 篇", total=None)

            def on_page(paperid: str, done: int, total: int) -> None:
                progress.update(task, description=f"[cyan]{paperid}[/cyan] {done}/{total} 页")

            opts.on_page = on_page
            stats = run_queue(client, store, opts=opts, status=target_status)
        typer.echo(
            f"完成 {stats['done']}，失败 {stats['failed']}，"
            f"保密 {stats['embargoed']}，共 {stats['total']} 篇。"
        )
        if stats["failed"]:
            typer.echo("有失败的条目，可用 `sjtu-thesis batch retry` 重新入队。", err=True)
            raise SystemExit(EXIT_FAIL)


@batch_app.command("retry")
def retry_command(
    status: str = typer.Option("failed", "--status", help="把该状态重置为 pending"),
) -> None:
    """把失败的条目重新放回队列。"""
    with handle_errors():
        store = open_store()
        moved = retry_failed(store, status=status)
        typer.echo(f"已把 {moved} 篇 {status} 条目重置为 pending。")
