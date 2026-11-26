"""`sjtu-thesis search` — query the site and optionally save results."""

from __future__ import annotations

import csv
import io
import json
import sys
from dataclasses import asdict

import typer
from rich.console import Console
from rich.table import Table

from ..errors import Embargoed  # noqa: F401  (documents the embargoed contract)
from ..search import build_url, parse_last_page, parse_results, parse_total
from .common import handle_errors
from .deps import make_client, open_store

console = Console()


def _rows_to_csv(records: list) -> str:
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(
        ["paperid", "题名", "作者", "导师", "学位", "年份", "院系", "可下载"]
    )
    for rec in records:
        writer.writerow(
            [
                rec.paperid,
                rec.title_zh,
                rec.author,
                rec.mentor,
                rec.degree,
                rec.year,
                rec.department,
                "是" if rec.has_fulltext else "否（保密）",
            ]
        )
    return buffer.getvalue()


def _print_table(records: list, total: int, last_page: int, page: int) -> None:
    table = Table(title=f"检索结果（共 {total} 条，第 {page}/{last_page} 页）")
    table.add_column("paperid", style="cyan", no_wrap=True)
    table.add_column("题名", overflow="fold")
    table.add_column("作者", no_wrap=True)
    table.add_column("导师", no_wrap=True)
    table.add_column("学位", no_wrap=True)
    table.add_column("年份", no_wrap=True)
    table.add_column("正文", no_wrap=True)
    for rec in records:
        table.add_row(
            rec.paperid,
            rec.title_zh,
            rec.author,
            rec.mentor,
            rec.degree,
            rec.year,
            "可下载" if rec.has_fulltext else "保密",
        )
    console.print(table)


def search_command(
    query: str = typer.Argument(..., help="检索词"),
    by: str = typer.Option("topic", "--by", help="topic/title/keyword/author/department/subject/mentor/year"),
    degree: str = typer.Option("both", "--degree", help="both/phd/master"),
    sort: str = typer.Option("year", "--sort", help="year/title"),
    page: int = typer.Option(1, "--page", help="起始页（每页 20 条）"),
    max_pages: int = typer.Option(1, "--max-pages", help="连续抓取的页数"),
    save: bool = typer.Option(False, "--save", help="把结果写入本地库"),
    as_json: bool = typer.Option(False, "--json", help="输出 JSON"),
    as_csv: bool = typer.Option(False, "--csv", help="输出 CSV"),
) -> None:
    """按条件检索学位论文。"""
    if as_json and as_csv:
        typer.echo("--json 与 --csv 只能选一个。", err=True)
        raise SystemExit(1)

    with handle_errors():
        client = make_client()
        records: list = []
        last_page = page
        total = 0
        for offset in range(max(1, max_pages)):
            current = page + offset
            html = client.get_html(
                build_url(query, by=by, degree=degree, sort=sort, page=current),
                expect_table=True,
            )
            batch = parse_results(html)
            if not batch:
                break
            records.extend(batch)
            total = parse_total(html)
            last_page = parse_last_page(html)
            if current >= last_page:
                break

        if save:
            store = open_store()
            for rec in records:
                store.upsert_thesis(rec)
                if not rec.has_fulltext:
                    store.set_download(rec.paperid, status="embargoed")

        if as_json:
            typer.echo(json.dumps([asdict(r) for r in records], ensure_ascii=False, indent=2))
        elif as_csv:
            typer.echo(_rows_to_csv(records))
        else:
            _print_table(records, total, last_page, page)
            if save:
                typer.echo(f"已写入本地库 {len(records)} 条。", err=True)


def main() -> None:
    search_command()


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
