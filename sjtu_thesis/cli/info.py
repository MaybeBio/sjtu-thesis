"""`sjtu-thesis info` — metadata plus abstract for one thesis."""

from __future__ import annotations

import json
from dataclasses import asdict

import typer
from rich.console import Console
from rich.table import Table

from ..detail import enrich
from ..models import ThesisRecord
from .common import handle_errors
from .deps import make_client, open_store

console = Console()
DETAIL_URL = "http://thesis.lib.sjtu.edu.cn/sub2.asp?paperid={paperid}"
LABELS = {
    "paperid": "paperid",
    "title_zh": "中文题名",
    "title_en": "英文题名",
    "author": "作者",
    "mentor": "导师",
    "degree": "学位",
    "year": "年度",
    "department": "院系",
    "major": "专业",
    "keywords": "关键词",
    "link_type": "正文类型",
}


def info_command(
    paperid: str = typer.Argument(..., help="论文 paperid"),
    as_json: bool = typer.Option(False, "--json", help="输出 JSON"),
) -> None:
    """查看单篇论文的元数据与摘要。"""
    with handle_errors():
        store = open_store()
        record = store.get_thesis(paperid) or ThesisRecord(
            paperid=paperid, title_zh="", author="", year="", degree=""
        )
        if not record.abstract:
            html = make_client().get_html(DETAIL_URL.format(paperid=paperid), expect_table=True)
            record = enrich(record, html)
            if record.title_zh:
                store.upsert_thesis(record)

        if as_json:
            typer.echo(json.dumps(asdict(record), ensure_ascii=False, indent=2))
            return

        table = Table(title=f"{record.title_zh or paperid}", show_header=False)
        table.add_column("字段", style="cyan", no_wrap=True)
        table.add_column("值", overflow="fold")
        for key, label in LABELS.items():
            value = getattr(record, key, "")
            if value:
                table.add_row(label, str(value))
        if record.abstract:
            table.add_row("摘要", record.abstract)
        console.print(table)
        if not record.abstract and not record.title_zh:
            typer.echo("本地库没有这篇论文，且未能从站点取得详情。", err=True)
            raise SystemExit(1)
