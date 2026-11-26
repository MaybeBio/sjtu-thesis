"""`sjtu-thesis download` — one or more theses, by paperid or exact title."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import typer
from rich.console import Console
from rich.progress import Progress, TextColumn, TimeElapsedColumn
from rich.table import Table

from ..detail import enrich
from ..download import DownloadOptions, download_one
from ..models import ThesisRecord
from .common import EXIT_AMBIGUOUS, EXIT_FAIL, handle_errors
from .deps import make_client, open_store

console = Console()
DETAIL_URL = "http://thesis.lib.sjtu.edu.cn/sub2.asp?paperid={paperid}"
DEFAULT_OUT = Path("theses")


def _print_candidates(hits: list[ThesisRecord]) -> None:
    table = Table(title="题名匹配到多篇论文，请改用 --paperid")
    table.add_column("paperid", style="cyan", no_wrap=True)
    table.add_column("题名", overflow="fold")
    table.add_column("作者", no_wrap=True)
    table.add_column("年份", no_wrap=True)
    table.add_column("学位", no_wrap=True)
    for rec in hits:
        table.add_row(rec.paperid, rec.title_zh, rec.author, rec.year, rec.degree)
    console.print(table)


def _resolve_titles(store, titles: list[str]) -> list[ThesisRecord]:
    """Exact-title resolution. Ambiguity is an error, never a guess."""
    resolved: list[ThesisRecord] = []
    for title in titles:
        hits = store.by_title(title)
        if len(hits) > 1:
            _print_candidates(hits)
            typer.echo(f"题名「{title}」匹配到 {len(hits)} 篇，未下载任何内容。", err=True)
            raise SystemExit(EXIT_AMBIGUOUS)
        if not hits:
            typer.echo(
                f"本地库中未找到题名「{title}」。请先运行 "
                f"`sjtu-thesis search \"{title}\" --by title --save`，再按显示的 paperid 下载。",
                err=True,
            )
            raise SystemExit(EXIT_FAIL)
        resolved.append(hits[0])
    return resolved


def _resolve_paperids(store, client_factory, paperids: list[str]) -> list[ThesisRecord]:
    records: list[ThesisRecord] = []
    for paperid in paperids:
        rec = store.get_thesis(paperid)
        if rec is not None and rec.title_zh:
            records.append(rec)
            continue
        html = client_factory().get_html(DETAIL_URL.format(paperid=paperid), expect_table=True)
        rec = enrich(
            rec or ThesisRecord(paperid=paperid, title_zh="", author="", year="", degree=""), html
        )
        store.upsert_thesis(rec)
        records.append(rec)
    return records


def download_command(
    paperids: list[str] = typer.Argument(None, help="论文 paperid（可多个）"),
    title: list[str] = typer.Option(None, "--title", help="按题名精确匹配下载（可多个）"),
    out: Path = typer.Option(DEFAULT_OUT, "--out", help="PDF 输出目录"),
    jobs: int = typer.Option(2, "--jobs", help="同时下载的论文数"),
    page_workers: int = typer.Option(2, "--page-workers", help="每篇的并发页数"),
    page_timeout: float = typer.Option(120.0, "--page-timeout", help="等待页面生成的秒数"),
    force: bool = typer.Option(False, "--force", help="忽略已完成记录，重新下载"),
    keep_images: bool = typer.Option(False, "--keep-images", help="保留逐页图片"),
    allow_placeholders: bool = typer.Option(
        False, "--allow-placeholders", help="缺页时生成带占位页的 PDF（会明确标注缺页）"
    ),
    dry_run: bool = typer.Option(False, "--dry-run", help="只显示将要下载的内容"),
) -> None:
    """下载整篇学位论文并合成为 PDF。"""
    if not paperids and not title:
        typer.echo("请给出 paperid 或 --title。", err=True)
        raise SystemExit(EXIT_FAIL)

    with handle_errors():
        store = open_store()
        records = _resolve_titles(store, list(title or []))
        if paperids:
            records.extend(_resolve_paperids(store, make_client, list(paperids)))

        if dry_run:
            for rec in records:
                console.print(
                    f"[cyan]{rec.paperid}[/cyan] {rec.title_zh} "
                    f"（{rec.author}，{rec.year}）→ {Path(out) / (rec.paperid + '.pdf')}"
                )
            return

        opts = DownloadOptions(
            out_dir=Path(out),
            jobs=jobs,
            page_workers=page_workers,
            page_timeout=page_timeout,
            force=force,
            keep_images=keep_images,
            allow_placeholders=allow_placeholders,
        )
        client = make_client()
        with Progress(
            TextColumn("[progress.description]{task.description}"),
            TimeElapsedColumn(),
            console=console,
            transient=True,
        ) as progress:
            task = progress.add_task("下载中…", total=None)

            def on_page(paperid: str, done: int, total: int) -> None:
                progress.update(task, description=f"[cyan]{paperid}[/cyan] {done}/{total} 页")

            opts.on_page = on_page
            results = _run(records, client, store, opts)
        _report(results)

        if any(r["status"] not in ("done", "embargoed") for r in results):
            raise SystemExit(EXIT_FAIL)


def _run(records: list[ThesisRecord], client, store, opts: DownloadOptions) -> list[dict]:
    if opts.jobs <= 1 or len(records) == 1:
        return [download_one(client, store, rec, opts) for rec in records]

    results: list[dict] = []
    with ThreadPoolExecutor(max_workers=opts.jobs) as pool:
        futures = {pool.submit(download_one, client, store, rec, opts): rec for rec in records}
        for future in as_completed(futures):
            results.append(future.result())
    return results


def _report(results: list[dict]) -> None:
    table = Table(title="下载结果")
    table.add_column("paperid", style="cyan", no_wrap=True)
    table.add_column("状态")
    table.add_column("页数", justify="right")
    table.add_column("缺页", overflow="fold")
    table.add_column("文件/原因", overflow="fold")
    for res in results:
        detail = res.get("pdf_path") or res.get("error") or ""
        table.add_row(
            res["paperid"],
            res["status"],
            str(res.get("pages") or "-"),
            ", ".join(map(str, res.get("missing") or [])) or "-",
            str(detail),
        )
    console.print(table)
